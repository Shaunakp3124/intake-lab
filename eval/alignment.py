"""One-to-one record alignment using only fixture-local source observations."""

from collections import Counter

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


def _weights(labels: list[RecordLabel], predictions: list[SourceRecord]) -> list[list[int]]:
    labelled_types = Counter(record.record_type for record in labels)
    predicted_types = Counter(record.record_type for record in predictions)
    weights = []
    for label in labels:
        row = []
        for prediction in predictions:
            if label.record_type != prediction.record_type:
                row.append(0)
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
            if matches & identity or len(matches) >= 2 or (unique_type and not conflicting_pages):
                row.append(1 + 2 * len(matches) + same_page)
            else:
                row.append(0)
        weights.append(row)
    return weights


def _min_cost_columns(costs: list[list[int]]) -> list[int]:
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
    return assignment


def align_records(
    labels: tuple[RecordLabel, ...], predictions: list[SourceRecord]
) -> dict[str, SourceRecord]:
    if not labels or not predictions:
        return {}
    ordered_labels = sorted(labels, key=lambda record: record.record_id)
    ordered_predictions = sorted(predictions, key=lambda record: record.record_id)
    weights = _weights(ordered_labels, ordered_predictions)
    # One additional valid pair outweighs any change to the sum of anchor weights.
    pair_bonus = len(labels) * max(max(row) for row in weights) + 1
    costs = [[-(pair_bonus + w) if w else 1 for w in row] + [0] * len(labels) for row in weights]
    return {
        ordered_labels[row].record_id: ordered_predictions[col]
        for row, col in enumerate(_min_cost_columns(costs))
        if col < len(predictions) and weights[row][col]
    }
