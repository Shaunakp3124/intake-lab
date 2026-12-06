"""Export a review state as canonical JSON or a review worksheet CSV.

The CSV is for a human reviewer. It is not an accounting import format. There
is one row per worksheet entry; links are annotations in their own columns.
Blank means unresolved or not applicable, never zero. Sources that produced no
records have no worksheet entry and appear only in the JSON export.

Until a human confirms a link, both of its records keep their own row, so a
consumer who sums rows may count one payment twice. Such rows carry the flag
``POSSIBLE_DOUBLE_COUNT``, and ``link_warnings`` names each unconfirmed link with
its date and attribution warnings.
"""

import csv
import io
from collections.abc import Sequence

from intake_engine.reconcile import (
    UNRESOLVED,
    RecordView,
    Value,
    build_views,
    entry_date_of,
    project_cells,
)
from intake_engine.schema import MatchLink, ReviewEntry, ReviewState, canonical_json

CSV_COLUMNS = (
    "entry_id",
    "source_files",
    "record_ids",
    "record_types",
    "entry_date",
    "date_type",
    "entry_date_origin",
    "document_date",
    "document_date_origin",
    "posting_date",
    "posting_date_origin",
    "counterparty",
    "counterparty_origin",
    "description",
    "amount",
    "amount_origin",
    "document_amount",
    "document_amount_origin",
    "document_amount_field",
    "bank_amount",
    "bank_amount_origin",
    "currency",
    "currency_origin",
    "transaction_kind",
    "payment_state",
    "route",
    "review_state",
    "posting_eligible",
    "flags",
    "proposed_links",
    "ambiguous_links",
    "confirmed_links",
    "link_warnings",
)

# Written only from parsed decimals and dates, so they need no formula guard and
# a leading minus sign survives.
_TYPED_COLUMNS = frozenset(
    ("entry_date", "document_date", "posting_date", "amount", "document_amount", "bank_amount")
)
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def export_json(review_state: ReviewState) -> str:
    """The full state with its lineage, as canonical JSON."""
    return canonical_json(review_state).decode("utf-8")


def _safe_text(text: str) -> str:
    """Stop a spreadsheet from reading a text cell as a formula."""
    return f"'{text}" if text.startswith(_FORMULA_PREFIXES) else text


def _pair(value: Value) -> tuple[str, str]:
    """A cell and its origin. An unresolved value leaves both blank."""
    if value.value is None:
        return "", ""
    return value.value, value.origin


def _stated_amount(members: Sequence[RecordView], bank: bool) -> tuple[Value, str]:
    """The amount one record states for itself, and the field it comes from.

    A bank line's amount; a sale's total, or its amount due when no total is
    stated (an invoice may print only the balance). Never a cash movement.
    """
    found = [m for m in members if m.is_bank == bank]
    if len(found) != 1:
        return UNRESOLVED, ""
    for name in ("amount",) if bank else ("total", "amount_due"):
        if found[0].amount(name) is not None:
            return found[0].get(name), name
    return UNRESOLVED, ""


def _annotations(links: Sequence[MatchLink], status: str) -> str:
    return "; ".join(
        f"{link.link_id} {link.relation} {link.a.key} <> {link.b.key}"
        + ("" if link.score is None else f" score={format(link.score, 'f')}")
        for link in links
        if link.status == status
    )


def _link_warnings(links: Sequence[MatchLink]) -> str:
    """Each proposed or ambiguous link with what a reviewer should know before summing rows."""
    parts = []
    for link in links:
        if link.status not in ("proposed", "ambiguous"):
            continue
        codes = ["POSSIBLE_DOUBLE_COUNT", *link.features.get("warnings", "").split()]
        details = []
        role = link.features.get("document_role")
        if role:
            details.append(f"document_role={role}")
        if "days_apart_candidates" in link.features:
            details.append(f"days_apart_candidates={link.features['days_apart_candidates']}")
        elif link.features.get("days_apart", "unavailable") != "unavailable":
            details.append(f"days_apart={link.features['days_apart']}")
        text = f"{link.link_id} {link.status}: {' '.join(codes)}"
        parts.append(f"{text} ({', '.join(details)})" if details else text)
    return "; ".join(parts)


def _row(
    entry: ReviewEntry, members: Sequence[RecordView], links: Sequence[MatchLink]
) -> dict[str, str]:
    cells = project_cells(members)
    when, date_type = entry_date_of(cells)
    row = {
        "entry_id": entry.entry_id,
        "source_files": "; ".join(
            f"{m.ref.source_id} sha256:{m.document.extraction.content_sha256}" for m in members
        ),
        "record_ids": "; ".join(m.ref.key for m in members),
        "record_types": "; ".join(m.record.record_type for m in members),
        "date_type": date_type,
        "description": cells.description or "",
        "transaction_kind": cells.transaction_kind,
        "payment_state": cells.payment_state,
        "route": entry.route,
        "review_state": entry.review_state,
        "posting_eligible": "true" if entry.posting_eligible else "false",
        "flags": "; ".join(entry.flags),
        "proposed_links": _annotations(links, "proposed"),
        "ambiguous_links": _annotations(links, "ambiguous"),
        "confirmed_links": _annotations(links, "confirmed"),
        "link_warnings": _link_warnings(links),
    }
    document_amount, row["document_amount_field"] = _stated_amount(members, bank=False)
    for column, value in (
        ("entry_date", when),
        ("document_date", cells.document_date),
        ("posting_date", cells.posting_date),
        ("counterparty", cells.counterparty),
        ("amount", cells.amount),
        ("document_amount", document_amount),
        ("bank_amount", _stated_amount(members, bank=True)[0]),
        ("currency", cells.currency),
    ):
        row[column], row[f"{column}_origin"] = _pair(value)
    return {
        column: row[column] if column in _TYPED_COLUMNS else _safe_text(row[column])
        for column in CSV_COLUMNS
    }


def export_csv(review_state: ReviewState) -> str:
    """The review worksheet: one row per entry, in the state's order."""
    views = {v.ref.key: v for v in build_views(review_state.documents, review_state.applied_events)}
    links = {link.link_id: link for link in review_state.reconciliation.links}
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS)
    writer.writeheader()
    for entry in review_state.reconciliation.entries:
        members = [views[ref.key] for ref in entry.source_records]
        writer.writerow(_row(entry, members, [links[i] for i in entry.link_ids]))
    return buffer.getvalue()
