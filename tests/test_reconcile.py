"""Reconciliation tests on synthetic batches. Every merchant and amount is invented."""

from datetime import date

import pytest

from intake_engine import schema as s
from intake_engine.reconcile import ReconcileConfig, reconcile
from tests import contract_examples as ex

POLICIES = {"policy_id": "one_to_one_conservative", "routing_policy_id": "strict_anchor"}
BAKERY = "Maple Street Bakery"
BAKERY_LINE = "POS MAPLE STREET BAKERY"
DAY = date(2026, 5, 4)


def read(cls, value):
    if value is None:
        return cls(value=None, status="absent")
    return cls(value=value, status="read")


def sale_record(record_id="r1", kind="receipt", **given):
    fields = {
        "merchant": BAKERY,
        "day": DAY,
        "total": "12.40",
        "paid": None,
        "state": "paid",
        "method": "card",
        "currency": "USD",
        "ref": None,
        "last4": None,
        "party": None,
        "due": None,
        "subtotal": None,
    } | given
    common = {
        "record_id": record_id,
        "currency": read(s.CurrencyObservation, fields["currency"]),
        "merchant": read(s.TextObservation, fields["merchant"]),
        "document_date": read(s.DateObservation, fields["day"]),
        "document_ref": read(s.TextObservation, fields["ref"]),
        "items_complete": "unknown",
        "subtotal": read(s.AmountObservation, fields["subtotal"]),
        "adjustments_complete": "unknown",
        "total": read(s.AmountObservation, fields["total"]),
        "amount_paid": read(s.AmountObservation, fields["paid"]),
        "payment_state": read(s.PaymentStateObservation, fields["state"]),
        "payment_method": read(s.PaymentMethodObservation, fields["method"]),
        "card_last4": read(s.CardLast4Observation, fields["last4"]),
    }
    if kind == "receipt":
        return s.ReceiptRecord(
            **common,
            tendered=read(s.AmountObservation, None),
            change=read(s.AmountObservation, None),
            payer=read(s.TextObservation, fields["party"]),
        )
    return s.InvoiceRecord(
        **common,
        due_date=read(s.DateObservation, None),
        terms=read(s.TextObservation, None),
        amount_due=read(s.AmountObservation, fields["due"]),
        bill_to=read(s.TextObservation, fields["party"]),
    )


def bank_record(record_id="b1", day=date(2026, 5, 5), text=BAKERY_LINE, amount="-12.40", **given):
    return s.BankLineRecord(
        record_id=record_id,
        currency=read(s.CurrencyObservation, given.get("currency", "USD")),
        posting_date=read(s.DateObservation, day),
        transaction_date=read(s.DateObservation, None),
        description=read(s.TextObservation, text),
        amount=read(s.AmountObservation, amount),
        balance_after=read(s.AmountObservation, None),
        reference=read(s.TextObservation, given.get("reference")),
        card_last4=read(s.CardLast4Observation, given.get("last4")),
    )


def document(source_id, records, route="clean", owner=None, scope=None, **extra):
    statement = None
    if any(r.record_type == "bank_line" for r in records):
        statement = s.StatementContext(
            account_id=read(s.MaskedAccountObservation, "****1200"),
            account_owner=read(s.TextObservation, owner),
            currency=read(s.CurrencyObservation, None),
            period_start=read(s.DateObservation, None),
            period_end=read(s.DateObservation, None),
            opening_balance=read(s.AmountObservation, None),
            closing_balance=read(s.AmountObservation, None),
            lines_complete="unknown",
        )
    extraction = s.ExtractionResult(
        source_id=source_id,
        content_sha256=ex._sha(extra.pop("content", source_id)),
        run=s.RunMeta(
            run_id=f"run-{source_id}",
            extractor_id="test.fake",
            extractor_version="0",
            mode="live",
            started_at=ex.T1,
        ),
        document_type="bank_statement" if statement else "receipt",
        records=records,
        records_complete="complete",
        statement=statement,
    )
    assumptions = []
    if scope:
        assumptions.append(
            s.AppliedAssumption(
                kind="account_scope",
                value=scope,
                authority="owner_instruction",
                policy_id="scope",
                explanation="Declared by the batch owner.",
            )
        )
    routings = [
        s.RoutingDecision(
            record_id=r.record_id, policy_id="strict_anchor", policy_version="0", route=route
        )
        for r in records
    ]
    return s.VerifiedDocument(
        extraction=extraction,
        rules_version="rules-test",
        routings=routings,
        assumptions=assumptions,
        **extra,
    )


def sale(source_id="src-sale", route="clean", scope=None, content=None, **fields):
    extra = {"content": content} if content else {}
    return document(source_id, [sale_record(**fields)], route=route, scope=scope, **extra)


def bank(*lines, source_id="src-bank", **extra):
    return document(source_id, list(lines) or [bank_record()], **extra)


def contract_batch():
    return [
        ex.receipt_verified(),
        ex.invoice_verified(),
        ex.bank_verified(),
        ex.failed_extraction_verified(),
    ]


def run(*documents, **config):
    result = reconcile(
        list(documents), config=ReconcileConfig(**config) if config else None, **POLICIES
    )
    assert_valid(result)
    assert_worksheet(result, documents)
    return result


def assert_valid(model):
    type(model).model_validate_json(s.canonical_json(model))


def assert_worksheet(result, documents):
    """Every record in exactly one row, and nothing confirmed by the system."""
    expected = sorted(
        f"{d.extraction.source_id}/{d.extraction.run.run_id}/{r.record_id}"
        for d in documents
        for r in d.extraction.records
    )
    placed = sorted(ref.key for e in result.entries for ref in e.source_records)
    assert placed == expected == sorted(ref.key for ref in result.inputs)
    assert all(len(e.source_records) == 1 for e in result.entries)
    assert all(link.status in ("proposed", "ambiguous") for link in result.links)
    assert all(e.review_state == "unreviewed" and not e.posting_eligible for e in result.entries)


def entry_for(result, source_id, record_id=None):
    return next(
        e
        for e in result.entries
        if any(
            r.source_id == source_id and record_id in (None, r.record_id) for r in e.source_records
        )
    )


def statuses(result):
    return [(link.a.record_id, link.b.record_id, link.status) for link in result.links]


def test_true_pair_is_proposed_with_features_and_both_rows_kept():
    result = run(sale(), bank())
    [link] = result.links
    assert link.status == "proposed"
    assert (link.a.source_id, link.b.source_id) == ("src-sale", "src-bank")
    assert link.features["amount"] == "exact"
    assert link.features["days_apart"] == "1"
    assert link.features["merchant_token_overlap"] == "1.00"
    assert link.score > 0
    assert len(result.entries) == 2
    for entry in result.entries:
        assert entry.link_ids == [link.link_id]
        assert "PROPOSED_LINK" in entry.flags
        assert entry.route == "clean"
    assert [f.code for f in result.flags] == ["POSSIBLE_DOUBLE_ENTRY"]


def test_contract_batch():
    result = run(*contract_batch())
    receipt = next(x for x in result.links if x.a.source_id == ex.RECEIPT_SOURCE_ID)
    # The total is unreadable on the receipt; the verifier's derived value is used.
    assert (receipt.status, receipt.b.record_id) == ("proposed", "b1")
    assert [c.record.record_id for c in receipt.competing] == ["b3"]
    assert receipt.features["card_last4"] == "match"
    # The invoice date is ambiguous and its only candidate is checked for nothing else.
    invoice = next(x for x in result.links if x.a.source_id == ex.INVOICE_SOURCE_ID)
    assert invoice.status == "ambiguous"
    assert invoice.features["days_apart"] == "unavailable"
    assert [(r.source_id, r.outcome) for r in result.recordless_sources] == [
        ("src-corrupt-01", "failed")
    ]
    row = entry_for(result, ex.RECEIPT_SOURCE_ID)
    assert (str(row.signed_amount), row.currency, row.payment_state) == ("-35.87", "USD", "paid")
    assert "DERIVED_TOTAL" in row.flags
    line = entry_for(result, ex.BANK_SOURCE_ID, "b1")
    assert line.currency == "USD"  # applied batch assumption
    unpaid = entry_for(result, ex.INVOICE_SOURCE_ID)
    assert (unpaid.transaction_kind, unpaid.signed_amount) == ("obligation", None)


def test_similar_same_amount_decoy_makes_the_pair_ambiguous():
    result = run(sale(), bank(bank_record("b1"), bank_record("b2", day=date(2026, 5, 7))))
    assert statuses(result) == [("r1", "b1", "ambiguous"), ("r1", "b2", "ambiguous")]
    for link in result.links:
        assert len(link.competing) == 1
    assert "AMBIGUOUS_LINK" in entry_for(result, "src-sale").flags


def test_two_sales_for_one_bank_line_are_ambiguous():
    result = run(sale("src-sale-a"), sale("src-sale-b"), bank())
    assert [x.status for x in result.links] == ["ambiguous", "ambiguous"]


def test_unsupported_decoy_is_listed_but_does_not_block():
    decoy = bank_record("b2", day=date(2026, 5, 10), text="QUARTERLY PLATFORM FEE")
    result = run(sale(), bank(bank_record(), decoy))
    [link] = result.links
    assert link.status == "proposed"
    assert [c.record.record_id for c in link.competing] == ["b2"]
    assert "UNLINKED_SAME_AMOUNT" in entry_for(result, "src-bank", "b2").flags


def test_amount_alone_gives_no_link():
    result = run(sale(), bank(bank_record(text="CARD PURCHASE 0093")))
    assert result.links == []
    assert all("UNLINKED_SAME_AMOUNT" in e.flags for e in result.entries)


def test_close_unsupported_rival_makes_a_weaker_candidate_ambiguous():
    weak = bank_record("b1", day=date(2026, 5, 11), text="POS MAPLE STREET")
    near = bank_record("b2", day=DAY, text="CARD PURCHASE")
    result = run(sale(), bank(weak, near))
    assert statuses(result) == [("r1", "b1", "ambiguous")]


@pytest.mark.parametrize(
    ("bank_day", "linked"),
    [(date(2026, 5, 3), False), (DAY, True), (date(2026, 5, 11), True), (date(2026, 5, 12), False)],
)
def test_date_window(bank_day, linked):
    assert bool(run(sale(), bank(bank_record(day=bank_day))).links) is linked


def test_date_window_is_configurable():
    documents = (sale(), bank(bank_record(day=date(2026, 5, 24))))
    assert run(*documents).links == []
    assert run(*documents, date_window_max_days=30).links[0].status == "proposed"


def test_missing_date_is_never_proposed():
    result = run(sale(day=None), bank())
    assert [x.status for x in result.links] == ["ambiguous"]


def test_invoice_reference_supports_a_pair_without_merchant_text():
    result = run(
        sale(kind="invoice", state="unpaid", ref="INV-7730", method=None),
        bank(bank_record(text="ACH PAYMENT INV-7730")),
    )
    assert result.links[0].status == "proposed"
    assert result.links[0].features["reference"] == "match"


@pytest.mark.parametrize(
    ("fields", "line", "flag"),
    [
        ({"state": "partially_paid"}, {}, "PARTIAL_PAYMENT"),
        ({"paid": "5.00"}, {"amount": "-5.00"}, "PARTIAL_PAYMENT"),
        ({"kind": "invoice", "due": "4.00"}, {}, "PARTIAL_PAYMENT"),
        ({"paid": "20.00"}, {"amount": "-20.00"}, "PAYMENT_AMOUNTS_INCONSISTENT"),
        ({"method": "split"}, {}, "SPLIT_PAYMENT"),
        ({"total": "-12.40"}, {"amount": "12.40"}, "REFUND_OR_CREDIT"),
        ({"total": None}, {}, "AMOUNT_UNRESOLVED"),
        ({"currency": None}, {}, "CURRENCY_UNRESOLVED"),
        ({"method": "cash"}, {}, "CASH_NO_BANK_MATCH_EXPECTED"),
        ({"currency": "EUR"}, {}, "CURRENCY_MISMATCH"),
    ],
)
def test_out_of_scope_records_are_flagged_and_not_linked(fields, line, flag):
    result = run(sale(**fields), bank(bank_record(**line)))
    assert result.links == []
    assert flag in entry_for(result, "src-sale").flags
    assert len(result.entries) == 2


def test_out_of_scope_rival_still_blocks_a_proposal():
    result = run(sale("src-sale-a"), sale("src-sale-b", state="partially_paid"), bank())
    assert [(x.a.source_id, x.status) for x in result.links] == [("src-sale-a", "ambiguous")]


def test_unknown_payment_state_asserts_no_cash_movement():
    row = entry_for(run(sale(state=None)), "src-sale")
    assert (row.transaction_kind, row.signed_amount) == ("unknown", None)


def test_bank_credit_is_preserved_and_flagged():
    row = run(bank(bank_record(amount="12.40"))).entries[0]
    assert (row.transaction_kind, str(row.signed_amount)) == ("inflow", "12.40")
    assert "BANK_CREDIT" in row.flags


def test_different_declared_scopes_are_never_linked():
    result = run(sale(scope="client-a"), bank(scope="client-b"))
    assert result.links == []
    assert "CROSS_SCOPE_AMOUNT_MATCH" in entry_for(result, "src-sale").flags


def test_billed_party_differing_from_account_owner_is_not_proposed():
    result = run(sale(kind="invoice", party="Juniper Labs"), bank(owner="Tidewater Studio"))
    assert [x.status for x in result.links] == ["ambiguous"]
    assert "ATTRIBUTION_CONFLICT" in entry_for(result, "src-bank").flags


def test_recordless_sources_are_listed_with_their_outcome():
    empty = document("src-empty", [])
    result = run(empty, ex.failed_extraction_verified())
    assert [(r.source_id, r.outcome) for r in result.recordless_sources] == [
        ("src-corrupt-01", "failed"),
        ("src-empty", "no_records"),
    ]
    assert result.entries == []


def test_duplicate_upload_is_flagged_and_both_kept():
    result = run(sale("src-a", content="same"), sale("src-b", content="same"), bank())
    assert [x.status for x in result.links] == ["ambiguous", "ambiguous"]
    assert "DUPLICATE_SOURCE_BYTES" in entry_for(result, "src-a").flags


def test_route_comes_from_the_named_policy():
    documents = [sale(route="exception"), bank(route="review")]
    result = reconcile(documents, **POLICIES)
    assert entry_for(result, "src-sale").route == "exception"
    assert entry_for(result, "src-bank").route == "review"
    other = reconcile(documents, policy_id="p", routing_policy_id="missing_policy")
    assert {e.route for e in other.entries} == {"exception"}
    assert all("ROUTING_MISSING" in e.flags for e in other.entries)


def test_output_does_not_depend_on_input_order():
    forward = reconcile(contract_batch(), **POLICIES)
    backward = reconcile(contract_batch()[::-1], **POLICIES)
    assert s.canonical_json(forward) == s.canonical_json(backward)


def test_one_document_per_source():
    with pytest.raises(ValueError):
        reconcile([sale(), sale()], **POLICIES)
