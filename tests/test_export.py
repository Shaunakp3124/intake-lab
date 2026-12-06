"""Export tests."""

import csv
import io
from datetime import date

import pytest

from intake_engine import schema as s
from intake_engine.export import CSV_COLUMNS, export_csv, export_json
from intake_engine.verify import verify
from tests import contract_examples as ex
from tests.test_reconcile import bank, bank_record, contract_batch, sale
from tests.test_review import approval, correction, decision, row, start, step
from tests.test_verify import ambiguous_date_receipt, itemless_receipt


def rows(state):
    return list(csv.DictReader(io.StringIO(export_csv(state), newline="")))


def by_source(state, source_id):
    return next(r for r in rows(state) if r["source_files"].startswith(source_id))


@pytest.mark.parametrize("state", [start(*contract_batch()), ex.review_state()])
def test_one_row_per_entry(state):
    found = rows(state)
    assert [r["entry_id"] for r in found] == [e.entry_id for e in state.reconciliation.entries]
    assert tuple(found[0]) == CSV_COLUMNS


def test_proposed_link_annotates_and_confirmed_link_merges():
    state = start(sale(), bank())
    [link] = state.reconciliation.links
    found = rows(state)
    assert len(found) == 2
    for item in found:
        assert item["proposed_links"].startswith(link.link_id)
        assert item["confirmed_links"] == ""
    [merged] = rows(step(state, decision(state, link, "ev-1", "confirm")))
    assert merged["confirmed_links"].startswith(link.link_id)
    assert merged["proposed_links"] == ""
    assert merged["record_types"] == "receipt; bank_line"
    assert (merged["amount"], merged["document_amount"], merged["bank_amount"]) == (
        "-12.40",
        "12.40",
        "-12.40",
    )


def test_unconfirmed_link_warnings_and_double_count_are_visible():
    state = start(sale(), bank(bank_record(day=date(2026, 5, 20))))
    [link] = state.reconciliation.links
    found = rows(state)
    assert len(found) == 2
    for item in found:
        assert "POSSIBLE_DOUBLE_COUNT" in item["flags"]
        assert "DATE_GAP_EXCEEDS_WINDOW" in item["flags"]
        assert item["link_warnings"] == (
            f"{link.link_id} proposed: POSSIBLE_DOUBLE_COUNT DATE_GAP_EXCEEDS_WINDOW "
            "ATTRIBUTION_UNRESOLVED (document_role=payment_record, days_apart=16)"
        )
    [merged] = rows(step(state, decision(state, link, "ev-1", "confirm")))
    assert merged["link_warnings"] == ""
    assert "POSSIBLE_DOUBLE_COUNT" not in merged["flags"]
    assert merged["amount"] == "-12.40"


def test_ambiguous_invoice_date_shows_every_reading():
    state = start(*contract_batch())
    invoice = by_source(state, ex.INVOICE_SOURCE_ID)
    assert "DATE_AMBIGUOUS_FOR_LINK" in invoice["link_warnings"]
    assert "document_role=obligation" in invoice["link_warnings"]
    assert "days_apart_candidates=2026-03-04:14 2026-04-03:-16" in invoice["link_warnings"]
    assert invoice["amount"] == ""  # an obligation is not a cash movement


def test_origins_of_derived_assumed_and_corrected_values():
    state = start(*contract_batch())
    receipt = by_source(state, ex.RECEIPT_SOURCE_ID)
    assert (receipt["amount"], receipt["amount_origin"]) == ("-35.87", "derived")
    assert receipt["counterparty_origin"] == "observed"
    assert by_source(state, ex.BANK_SOURCE_ID)["currency_origin"] == "assumed"
    state = step(
        state,
        correction(state, ex.INVOICE_SOURCE_ID, "document_date", None, "2026-03-04", "ev-1"),
    )
    invoice = by_source(state, ex.INVOICE_SOURCE_ID)
    assert (invoice["document_date"], invoice["document_date_origin"]) == (
        "2026-03-04",
        "human_corrected",
    )


def test_unresolved_amount_is_blank_not_zero():
    state = start(sale(total=None))
    [item] = rows(state)
    for column in ("amount", "amount_origin", "document_amount", "bank_amount"):
        assert item[column] == ""
    assert "AMOUNT_UNRESOLVED" in item["flags"]


@pytest.mark.parametrize("prefix", ["=", "+", "-", "@", "\t", "\r"])
def test_formula_prefixes_are_neutralised(prefix):
    hostile = f'{prefix}HYPERLINK("http://example.invalid","x"), y'
    state = start(sale(merchant=hostile), bank(bank_record(text=hostile)))
    sales = by_source(state, "src-sale")
    assert sales["counterparty"] == "'" + hostile
    assert sales["description"] == "'" + hostile
    line = by_source(state, "src-bank")
    assert line["counterparty"] == "'" + hostile
    assert line["amount"] == line["bank_amount"] == "-12.40"
    assert len(rows(state)) == 2


def test_cell_beginning_with_equals_never_starts_a_cell():
    state = start(sale(merchant="=1+1"))
    cells = next(iter(list(csv.reader(io.StringIO(export_csv(state), newline="")))[1:]))
    assert not any(cell.startswith("=") for cell in cells)


def test_json_export_is_canonical_and_round_trips():
    forward = start(*contract_batch())
    backward = start(*contract_batch()[::-1])
    text = export_json(forward)
    assert text == export_json(backward)
    assert s.ReviewState.model_validate_json(text) == forward
    assert export_csv(forward) == export_csv(backward)


def test_corrected_ambiguous_date_exports_as_a_posting_eligible_row():
    ext, bundle = ambiguous_date_receipt()
    state = start(verify(ext, [bundle]))
    [before] = rows(state)
    assert (before["route"], before["document_date"]) == ("exception", "")
    state = step(
        state, correction(state, ext.source_id, "document_date", None, "2026-03-04", "ev-1")
    )
    state = step(state, approval(state, row(state, ext.source_id), "ev-2"))
    [item] = rows(state)
    assert (item["document_date"], item["document_date_origin"]) == (
        "2026-03-04",
        "human_corrected",
    )
    assert (item["entry_date"], item["entry_date_origin"]) == ("2026-03-04", "human_corrected")
    assert (item["route"], item["review_state"], item["posting_eligible"]) == (
        "clean",
        "approved",
        "true",
    )
    assert "HUMAN_CORRECTED" in item["flags"]
    assert (item["amount"], item["amount_origin"]) == ("-35.87", "observed")


def test_recomputed_derived_total_exports_as_derived():
    state = start(itemless_receipt())
    source = state.documents[0].extraction.source_id
    state = step(state, correction(state, source, "subtotal", "33.25", "34.25", "ev-1"))
    [item] = rows(state)
    assert (item["amount"], item["amount_origin"]) == ("-36.87", "derived")
    assert (item["document_amount"], item["document_amount_origin"]) == ("36.87", "derived")
    assert item["posting_eligible"] == "false"


def test_pending_link_rows_are_never_posting_eligible_in_the_csv():
    state = start(sale(), bank())
    for item in rows(state):
        assert (item["route"], item["posting_eligible"]) == ("review", "false")
        assert item["proposed_links"]


def test_invoice_stated_only_as_amount_due_shows_that_amount_as_an_obligation():
    """Found in the end-to-end run: such an invoice exported no amount at all."""
    invoice = sale(kind="invoice", merchant="Lumen Glass", state="unpaid", total=None, due="88.10")
    [row] = rows(start(invoice))
    assert (row["document_amount"], row["document_amount_field"]) == ("88.10", "amount_due")
    assert (row["amount"], row["transaction_kind"]) == ("", "obligation")
    [row] = rows(start(sale(merchant="Lumen Glass", total="88.10")))
    assert (row["document_amount"], row["document_amount_field"]) == ("88.10", "total")
