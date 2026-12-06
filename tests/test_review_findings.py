"""Independent financial-path regressions from synthetic documents and extractions."""

from datetime import date
from decimal import Decimal

from intake_engine import pipeline
from intake_engine import schema as s
from intake_engine.backends import model_schema
from intake_engine.backends.mapping import MappingContext, map_output
from intake_engine.export import export_json
from intake_engine.verify import BatchPolicy, verify
from tests import contract_examples as ex
from tests.test_backends import f, output, sales
from tests.test_export import rows
from tests.test_reconcile import bank, bank_record, document, sale, sale_record
from tests.test_review import correction, decision, start, step
from tests.test_verify import (
    BANK_RUN,
    bank_case,
    bundle_for,
    check,
    clean_receipt,
    read,
    routes,
    span,
)


def test_finding_01_reconfirm_cross_currency_link_blanks_cash():
    """Keep both cash movements when a currency correction rules out the old link.

    The old link can be confirmed again and replaces the two movements with one
    blank cash amount, hiding both transactions from worksheet totals and CSV.
    """
    state = start(
        sale(merchant="Quartz Orchard", total="24.70"),
        bank(bank_record(text="POS QUARTZ ORCHARD", amount="-24.70")),
    )
    [link] = state.reconciliation.links
    state = step(state, decision(state, link, "confirm-original", "confirm"))
    assert [row["amount"] for row in rows(state)] == ["-24.70"]
    state = step(state, correction(state, "src-sale", "currency", "USD", "CAD", "fix-currency"))
    expected = {("USD", "-24.70"), ("CAD", "-24.70")}
    assert {(row["currency"], row["amount"]) for row in rows(state)} == expected

    reconfirmed = state
    for old_link in state.reconciliation.links:
        if old_link.link_id == link.link_id:
            reconfirmed = step(state, decision(state, old_link, "confirm-again", "confirm"))

    assert {(row["currency"], row["amount"]) for row in rows(reconfirmed)} == expected


def test_finding_02_bank_balance_masks_debit_sign_conflict():
    """Flag a model credit whose cited amount is printed in the debit column.

    A matching running balance makes BANK_DIRECTION pass and both policies route
    clean even though the source contradicts the positive cash movement.
    """
    ext, evidence = bank_case(
        rows=[("b1", date(2026, 3, 19), "RIVET SUPPLY", "17.25", "517.25")],
        with_balances=True,
        closing="517.25",
        lines_complete="complete",
        amount_header="Debit",
    )
    items = [
        span(BANK_RUN, "s1", "Opening balance 500.00   Closing balance 517.25", line=1)
        if item.evidence_id == f"{BANK_RUN}:s1"
        else item
        for item in evidence.items
    ]
    verified = verify(ext, [bundle_for(ext, BANK_RUN, items)])

    assert (check(verified, "BANK_DIRECTION", "b1").status, routes(verified, "b1")) == (
        "fail",
        ("exception", "exception"),
    )


def test_finding_03_amount_due_exported_as_payment():
    """Keep a positive invoice balance out of cash totals without payment evidence.

    A paid marker with a conflicting positive amount due and no paid amount
    makes the worksheet use the outstanding balance as a cash outflow.
    """
    record = sale_record(
        kind="invoice",
        merchant=read(s.TextObservation, "Granite Binding", ["ink:heading"]),
        day=read(s.DateObservation, "2026-05-04", ["ink:heading"]),
        currency=read(s.CurrencyObservation, "USD", ["ink:due"]),
        total=None,
        due=read(s.AmountObservation, "72.83", ["ink:due"]),
        state=read(s.PaymentStateObservation, "paid", ["ink:status"]),
    )
    ext = document("src-invoice", [record]).extraction.model_copy(
        update={"document_type": "invoice"}
    )
    evidence = bundle_for(
        ext,
        "ink",
        [
            span("ink", "heading", "Granite Binding invoice date: 2026-05-04"),
            span("ink", "due", "Amount still due: USD 72.83"),
            span("ink", "status", "Status: PAID"),
        ],
    )
    [row] = rows(start(verify(ext, [evidence])))

    assert row["amount"] == ""


def test_finding_04_corrected_total_keeps_stale_passing_check():
    """Recompute or invalidate a passing TOTAL check after correcting its operand.

    JSON still reports TOTAL as passed for the old amount while the worksheet
    exports the new one, so a bookkeeper can mistake stale arithmetic for a check.
    """
    ext, evidence = clean_receipt()
    verified = verify(ext, [evidence])
    assert check(verified, "TOTAL").status == "pass"
    state = start(verified)
    state = step(state, correction(state, ext.source_id, "total", "35.87", "53.87", "fix-total"))
    assert state.documents[0].extraction.records[0].total.value == Decimal("35.87")
    [row] = rows(state)
    assert (row["document_amount"], row["document_amount_origin"]) == ("53.87", "human_corrected")

    exported = s.ReviewState.model_validate_json(export_json(state))
    assert not any(
        c.check_id == "TOTAL" and c.status == "pass" for c in exported.documents[0].checks
    )


def test_finding_05_rejected_header_currency_exported_as_observed():
    """Leave line currency unresolved when the verifier rejects header inheritance.

    A EUR declaration conflicts with the USD header, but CSV exports USD as
    observed on the line, inviting the reviewer to sum it as resolved USD.
    """
    ext, evidence = bank_case(
        rows=[("b1", date(2026, 3, 19), "LIME PAPER", "-23.60", "476.40")],
        header_currency="USD",
    )
    verified = verify(ext, [evidence], batch_policy=BatchPolicy("declared", currency="EUR"))
    assert check(verified, "CURRENCY", "b1").status == "fail"
    assert not verified.assumptions
    [row] = rows(start(verified))

    assert (row["currency"], row["currency_origin"]) == ("", "")


def test_finding_06_reference_punctuation_hides_supported_pair():
    """Surface a same-amount, uniquely supported invoice payment within the outer limit.

    The bank narrative writes ORB4172 without the invoice's hyphen. The reference
    is missed and the 21-day gap hides the pair, leaving two unrelated-looking rows.
    """
    invoice = sale(
        kind="invoice",
        merchant="Orbital Repairs",
        ref="ORB-4172",
        state="unpaid",
        total="64.90",
        due="64.90",
        day=date(2026, 5, 4),
    )
    debits = bank(bank_record(text="WIRE ORB4172", amount="-64.90", day=date(2026, 5, 25)))
    state = start(invoice, debits)

    assert [
        (link.features["reference"], link.features["date_check"])
        for link in state.reconciliation.links
    ] == [("match", "gap_exceeds_window")]


def test_finding_07_reordering_uploads_changes_record_identity(monkeypatch):
    """Keep file-to-record identity and worksheet IDs stable for the same upload batch.

    Reversing two files assigns each transaction the other source ID and changes
    its worksheet and link IDs, so exported references depend on selection order.
    """
    receipt = sale(merchant="Fern Fasteners", total="38.15")
    statement = bank(bank_record(text="POS FERN FASTENERS", amount="-38.15"))
    documents = {b"synthetic receipt": receipt, b"synthetic statement": statement}

    def synthetic_document(data, *, filename, source_id, run_id, **_):
        verified = documents[data]
        extraction = verified.extraction.model_copy(
            update={
                "source_id": source_id,
                "run": verified.extraction.run.model_copy(update={"run_id": run_id}),
            }
        )
        verified = verified.model_copy(update={"extraction": extraction})
        return pipeline.ProcessedDocument(
            source_id, filename, "R", None, [], extraction, verified, {}
        )

    monkeypatch.setattr(pipeline, "process_bytes", synthetic_document)
    files = [("receipt.txt", b"synthetic receipt"), ("bank.txt", b"synthetic statement")]
    arguments = dict(
        batch_id="order-test",
        now=ex.T1,
        store=None,
        client=None,
        config=pipeline.PipelineConfig("R", "synthetic"),
        routing_policy_id="strict_anchor",
    )
    forward = pipeline.process_batch(files, **arguments)
    backward = pipeline.process_batch(files[::-1], **arguments)
    assert (
        len(forward.review.reconciliation.links) == len(backward.review.reconciliation.links) == 1
    )

    assert (forward.review.reconciliation.entries, forward.review.reconciliation.links) == (
        backward.review.reconciliation.entries,
        backward.review.reconciliation.links,
    )


def test_finding_08_conflicting_printed_amount_maps_as_read():
    """Reject a normalized total that contradicts its own unambiguous printed amount.

    The mapper accepts 72.50 as read while preserving 27.50 as the printed text,
    introducing an observation that overstates the purchase by 45.00.
    """
    data = output([sales("receipt", total=f(value="72.50", raw="27.50"))])
    assert not model_schema.validate(data)
    ctx = MappingContext(
        "map-review", 1, frozenset(), False, s.Producer(kind="vlm", name="fixture")
    )
    [record] = map_output(data, ctx).records

    assert record.total.value is None


def test_finding_09_card_only_tender_passes_cash_check():
    """Treat cash change as inapplicable when the receipt explicitly says card only.

    Generic POS tender and change fields make CASH_CHANGE pass and count as
    arithmetic coverage even though the document records no cash tender.
    """
    record = sale_record(
        merchant=read(s.TextObservation, "Amber Quilts", ["ink:heading"]),
        day=read(s.DateObservation, "2026-05-04", ["ink:heading"]),
        currency=read(s.CurrencyObservation, "USD", ["ink:total"]),
        total=read(s.AmountObservation, "19.65", ["ink:total"]),
        method=read(s.PaymentMethodObservation, "card", ["ink:method"]),
        tendered=read(s.AmountObservation, "19.65", ["ink:tendered"]),
        change=read(s.AmountObservation, "0.00", ["ink:change"]),
    )
    ext = document("src-card-receipt", [record]).extraction
    evidence = bundle_for(
        ext,
        "ink",
        [
            span("ink", "heading", "Amber Quilts 2026-05-04"),
            span("ink", "total", "Total USD 19.65"),
            span("ink", "method", "Tender type: Credit card only"),
            span("ink", "tendered", "Tendered: 19.65"),
            span("ink", "change", "Change: 0.00"),
        ],
    )

    verified = verify(ext, [evidence])
    assert (check(verified, "CASH_CHANGE").status, routes(verified)) == (
        "not_applicable",
        ("review", "review"),
    )
