"""One-to-one record alignment using only fixture-local source observations."""

from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass

from intake_engine.schema import SourceRecord

from .labels import RECORD_FIELDS, RecordLabel, RecordType, ValueKind, canonical_value

ANCHORS: dict[RecordType, tuple[str, ...]] = {
    "receipt": ("merchant", "document_ref", "document_date", "total"),
    "invoice": ("merchant", "document_ref", "document_date", "total", "amount_due"),
    "bank_line": ("description", "reference", "posting_date", "amount"),
}


def value_matches(label_value: str, actual: str, kind: ValueKind) -> bool:
    try:
        return canonical_value(kind, label_value) == canonical_value(kind, actual)
    except ValueError:
        return False


def agrees(label: RecordLabel, prediction: SourceRecord, name: str) -> bool:
    expected = label.fields.get(name)
    actual = getattr(prediction, name)
    if expected is None or expected.value is None or actual is None or actual.value is None:
        return False
    return value_matches(
        expected.value,
        str(actual.model_dump(mode="json")["value"]),
        RECORD_FIELDS[label.record_type][name],
    )


@dataclass(frozen=True)
class Pair:
    weight: int
    matching_anchors: int
    weak_singleton: bool


@dataclass(frozen=True)
class Alignment:
    prediction: SourceRecord
    matching_anchors: int
    weak_singleton: bool
    tied_alternatives: bool


def _pairs(labels: list[RecordLabel], predictions: list[SourceRecord]) -> list[list[Pair]]:
    labelled_types = Counter(record.record_type for record in labels)
    predicted_types = Counter(record.record_type for record in predictions)
    rows = []
    for label in labels:
        row = []
        for prediction in predictions:
            if label.record_type != prediction.record_type:
                row.append(Pair(0, 0, False))
                continue
            same_page = bool(set(label.pages).intersection(prediction.pages))
            conflicting_pages = bool(label.pages and prediction.pages and not same_page)
            unique_type = (
                labelled_types[label.record_type] == predicted_types[label.record_type] == 1
            )
            matches = {
                name for name in ANCHORS[label.record_type] if agrees(label, prediction, name)
            }
            identity = {"description", "reference", "merchant", "document_ref"}
            strong = bool(matches & identity) or len(matches) >= 2
            weak = not strong and unique_type and not conflicting_pages
            weight = 1 + 2 * len(matches) + same_page if strong or weak else 0
            row.append(Pair(weight, len(matches), weak))
        rows.append(row)
    return rows


def _min_cost_columns(costs: list[list[int]]) -> tuple[list[int], list[int], list[int]]:
    """Rectangular Hungarian assignment, scanning tied rows/columns in sorted order."""
    rows, cols = len(costs), len(costs[0])
    row_potential, col_potential = [0] * (rows + 1), [0] * (cols + 1)
    owner, predecessor = [0] * (cols + 1), [0] * (cols + 1)
    for row in range(1, rows + 1):
        col = 0
        owner[col] = row
        distance = [float("inf")] * (cols + 1)
        visited = [False] * (cols + 1)
        while True:
            visited[col] = True
            current = owner[col]
            delta, next_col = float("inf"), 0
            for candidate in range(1, cols + 1):
                if visited[candidate]:
                    continue
                reduced = (
                    costs[current - 1][candidate - 1]
                    - row_potential[current]
                    - col_potential[candidate]
                )
                if reduced < distance[candidate]:
                    distance[candidate], predecessor[candidate] = reduced, col
                if distance[candidate] < delta:
                    delta, next_col = distance[candidate], candidate
            for candidate in range(cols + 1):
                if visited[candidate]:
                    row_potential[owner[candidate]] += delta
                    col_potential[candidate] -= delta
                else:
                    distance[candidate] -= delta
            col = next_col
            if owner[col] == 0:
                break
        while col:
            previous = predecessor[col]
            owner[col] = owner[previous]
            col = previous
    assignment = [-1] * rows
    for col in range(1, cols + 1):
        if owner[col]:
            assignment[owner[col] - 1] = col - 1
    return assignment, row_potential[1:], col_potential[1:]


def _optimal_columns(costs: list[list[int]]) -> list[set[int]]:
    """Find all columns each row can occupy in a primary-optimal assignment."""
    assignment, row_duals, col_duals = _min_cost_columns(costs)
    predecessors = [set() for _ in col_duals]
    tight = []
    for chosen, row, row_dual in zip(assignment, costs, row_duals, strict=True):
        columns = {col for col, cost in enumerate(row) if cost == row_dual + col_duals[col]}
        tight.append(columns)
        for col in columns:
            predecessors[col].add(chosen)

    # Conceptually pad to a square problem with zero-cost rows. Each virtual row
    # owns a free column and can move to any column with zero dual cost. An
    # alternative tight edge is feasible exactly when it closes a cycle.
    free = set(range(len(col_duals))) - set(assignment)
    for col, potential in enumerate(col_duals):
        if potential == 0:
            predecessors[col].update(free)

    alternatives = []
    for chosen, columns in zip(assignment, tight, strict=True):
        reachable = {chosen}
        pending = [chosen]
        while pending:
            new = predecessors[pending.pop()] - reachable
            reachable.update(new)
            pending.extend(new)
        alternatives.append(columns & reachable)
    return alternatives


def align_records(
    labels: tuple[RecordLabel, ...],
    predictions: list[SourceRecord],
    order_key: Callable[[SourceRecord], str],
    safety_cost: Callable[[RecordLabel, SourceRecord], int],
) -> tuple[dict[str, Alignment], dict[str, set[str]]]:
    if not labels or not predictions:
        return {}, {}
    ordered_labels = sorted(labels, key=lambda record: record.record_id)
    ordered_predictions = sorted(predictions, key=lambda r: (order_key(r), r.record_id))
    pairs = _pairs(ordered_labels, ordered_predictions)
    # One valid pair outweighs any change to the sum of anchor weights.
    pair_bonus = len(labels) * max(pair.weight for row in pairs for pair in row) + 1
    costs = [
        [-(pair_bonus + pair.weight) if pair.weight else 1 for pair in row] + [0] * len(labels)
        for row in pairs
    ]
    optimal = _optimal_columns(costs)
    prediction_count = len(predictions)
    ambiguous_predictions: dict[str, set[str]] = defaultdict(set)
    tied = []
    # The safety cost encodes two policy counts with a strict-first priority.
    # Multiplying the primary cost by this bound keeps both ahead of safety.
    safety_bound = len(labels) * (len(labels) + 2) + 1
    for row, choices in enumerate(optimal):
        real = {col for col in choices if col < prediction_count}
        is_tied = len(real) + bool(choices - real) > 1
        tied.append(is_tied)
        if is_tied:
            for col in real:
                ambiguous_predictions[ordered_predictions[col].record_id].add(
                    ordered_labels[row].record_id
                )
        costs[row] = [cost * safety_bound for cost in costs[row]]
        if is_tied:
            for col in real:
                costs[row][col] += safety_cost(ordered_labels[row], ordered_predictions[col])

    assignment, _, _ = _min_cost_columns(costs)
    aligned = {
        ordered_labels[row].record_id: Alignment(
            ordered_predictions[col],
            pairs[row][col].matching_anchors,
            pairs[row][col].weak_singleton,
            tied[row],
        )
        for row, col in enumerate(assignment)
        if col < prediction_count and pairs[row][col].weight
    }
    return aligned, ambiguous_predictions
