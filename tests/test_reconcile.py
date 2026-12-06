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
    if isinstance(value, s.Observation):
        return value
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
        "tendered": None,
        "change": None,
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
            tendered=read(s.AmountObservation, fields["tendered"]),
            change=read(s.AmountObservation, fields["change"]),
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
        # Both records route clean, but a row with an undecided link is review at best.
        assert entry.route == "review"
    assert [f.code for f in result.flags] == ["POSSIBLE_DOUBLE_ENTRY"]


def test_contract_batch():
    result = run(*contract_batch())
    receipt = next(x for x in result.links if x.a.source_id == ex.RECEIPT_SOURCE_ID)
    # The total is unreadable on the receipt; the verifier's derived value is used.
    assert (receipt.status, receipt.b.record_id) == ("proposed", "b1")
    assert [c.record.record_id for c in receipt.competing] == ["b3"]
    assert receipt.features["card_last4"] == "match"
    # The invoice date is ambiguous: its single supported candidate is proposed, with
    # the gap reported for each reading and no reading chosen.
    invoice = next(x for x in result.links if x.a.source_id == ex.INVOICE_SOURCE_ID)
    assert (invoice.status, invoice.relation) == ("proposed", "payment_of")
    assert invoice.features["date_check"] == "document_date_ambiguous"
    assert invoice.features["days_apart"] == "unavailable"
    assert invoice.features["days_apart_candidates"] == "2026-03-04:14 2026-04-03:-16"
    assert invoice.features["document_role"] == "obligation"
    assert invoice.features["attribution"] == "owner_unknown"
    assert "No reading falls inside" in invoice.explanation
    for key in invoice.pair:
        flags = next(e for e in result.entries if e.source_records[0].key == key).flags
        assert {"DATE_AMBIGUOUS_FOR_LINK", "POSSIBLE_DOUBLE_COUNT"} <= set(flags)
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
    ("bank_day", "check", "flag"),
    [
        (date(2026, 3, 20), "bank_before_document", "DATE_CONFLICT_BANK_BEFORE_DOCUMENT"),
        (date(2026, 5, 3), "bank_before_document", "DATE_CONFLICT_BANK_BEFORE_DOCUMENT"),
        (DAY, "in_window", None),
        (date(2026, 5, 11), "in_window", None),
        (date(2026, 5, 12), "gap_exceeds_window", "DATE_GAP_EXCEEDS_WINDOW"),
        (date(2026, 6, 18), "gap_exceeds_window", "DATE_GAP_EXCEEDS_WINDOW"),
    ],
)
def test_date_gap_is_a_named_warning_not_a_filter(bank_day, check, flag):
    result = run(sale(), bank(bank_record(day=bank_day)))
    [link] = result.links
    gap = (bank_day - DAY).days
    assert link.status == "proposed"
    assert (link.features["date_check"], link.features["days_apart"]) == (check, str(gap))
    expected = " ".join(code for code in (flag, "ATTRIBUTION_UNRESOLVED") if code)
    assert link.features["warnings"] == expected
    for entry in result.entries:
        assert ("POSSIBLE_DOUBLE_COUNT" in entry.flags) and ("PROPOSED_LINK" in entry.flags)
        if flag:
            assert flag in entry.flags
        assert not {f for f in entry.flags if f.startswith("DATE_")} - {flag}
    if flag:
        assert str(DAY) in link.explanation and str(bank_day) in link.explanation
        assert f"{abs(gap)} days" in link.explanation


def test_score_prefers_the_normal_window():
    near = run(sale(), bank(bank_record(day=date(2026, 5, 6)))).links[0].score
    far = run(sale(), bank(bank_record(day=date(2026, 5, 20)))).links[0].score
    before = run(sale(), bank(bank_record(day=date(2026, 5, 1)))).links[0].score
    assert near > far and near > before


@pytest.mark.parametrize("bank_day", [date(2026, 6, 19), date(2026, 3, 19)])
def test_supported_pair_beyond_the_outer_limit_is_dropped(bank_day):
    result = run(sale(), bank(bank_record(day=bank_day)))
    assert result.links == []
    assert len(result.entries) == 2


def test_amount_alone_outside_the_window_gives_no_link_or_rival():
    result = run(sale(), bank(bank_record(day=date(2026, 5, 20), text="CARD PURCHASE 0093")))
    assert result.links == []
    assert not any("UNLINKED_SAME_AMOUNT" in e.flags for e in result.entries)


def test_date_window_and_outer_limit_are_configurable():
    documents = (sale(), bank(bank_record(day=date(2026, 5, 24))))
    assert run(*documents).links[0].features["date_check"] == "gap_exceeds_window"
    assert run(*documents, date_window_max_days=30).links[0].features["date_check"] == "in_window"
    assert run(*documents, date_outer_limit_days=15).links == []
    for bad in ({"date_window_min_days": 1}, {"date_outer_limit_days": 5}):
        with pytest.raises(ValueError):
            ReconcileConfig(**bad)


def test_missing_date_is_proposed_with_a_warning():
    result = run(sale(day=None), bank())
    [link] = result.links
    assert (link.status, link.features["date_check"]) == ("proposed", "date_unavailable")
    assert "document date is missing or unreadable" in link.explanation
    assert all("DATE_UNAVAILABLE_FOR_LINK" in e.flags for e in result.entries)


def ambiguous_day(*candidates):
    return s.DateObservation(
        value=None,
        status="read",
        raw_text="04/05/2026",
        normalization=s.Normalization(
            outcome="ambiguous", rule_id="day_month_order", candidates=list(candidates)
        ),
    )


def test_ambiguous_date_reports_each_reading_and_hints_without_resolving():
    result = run(sale(day=ambiguous_day("2026-04-05", "2026-05-04")), bank())
    [link] = result.links
    assert link.status == "proposed"
    assert link.features["date_check"] == "document_date_ambiguous"
    assert link.features["days_apart_candidates"] == "2026-04-05:30 2026-05-04:1"
    assert link.features["days_apart"] == "unavailable"
    assert "Only the reading 2026-05-04 falls inside" in link.explanation
    row = entry_for(result, "src-sale")
    assert row.document_date is None
    assert "DATE_AMBIGUOUS_FOR_LINK" in row.flags


def test_card_purchase_posted_before_the_receipt_date_is_surfaced():
    result = run(sale(day=date(2026, 5, 6)), bank(bank_record(day=date(2026, 5, 5))))
    [link] = result.links
    assert (link.status, link.features["date_check"]) == ("proposed", "bank_before_document")
    assert "1 day before the document date 2026-05-06" in link.explanation


def test_invoice_paid_before_its_date_by_reference_is_an_obligation_link():
    invoice = sale(kind="invoice", state="unpaid", ref="INV-5521", method=None, merchant="Oakfern")
    line = bank(bank_record(day=date(2026, 4, 28), text="TRANSFER REF INV-5521"))
    result = run(invoice, line)
    [link] = result.links
    assert (link.status, link.relation) == ("proposed", "payment_of")
    assert link.features["date_check"] == "bank_before_document"
    assert link.features["reference"] == "match"
    assert link.features["document_role"] == "obligation"
    assert "obligation, not a cash movement" in link.explanation
    obligation, payment = entry_for(result, "src-sale"), entry_for(result, "src-bank")
    assert (obligation.transaction_kind, obligation.signed_amount) == ("obligation", None)
    assert (payment.transaction_kind, str(payment.signed_amount)) == ("outflow", "-12.40")
    for row in (obligation, payment):
        assert {"POSSIBLE_DOUBLE_COUNT", "DATE_CONFLICT_BANK_BEFORE_DOCUMENT"} <= set(row.flags)


def test_supported_rival_far_outside_the_window_keeps_both_links_ambiguous():
    result = run(sale(), bank(bank_record("b1"), bank_record("b2", day=date(2026, 6, 4))))
    assert statuses(result) == [("r1", "b1", "ambiguous"), ("r1", "b2", "ambiguous")]
    far = result.links[1]
    assert far.features["date_check"] == "gap_exceeds_window"


def test_invoice_reference_supports_a_pair_without_merchant_text():
    result = run(
        sale(kind="invoice", state="unpaid", ref="INV-7730", method=None),
        bank(bank_record(text="ACH PAYMENT INV-7730")),
    )
    assert result.links[0].status == "proposed"
    assert result.links[0].features["reference"] == "match"


def test_invoice_stated_only_as_amount_due_can_be_linked_to_its_payment():
    """Regression: an invoice read with an amount due and no total had no amount to
    match, so its payment by reference was not surfaced."""
    result = run(
        sale(kind="invoice", state="unpaid", ref="INV-7730", method=None, total=None, due="12.40"),
        bank(bank_record(text="ACH PAYMENT INV-7730")),
    )
    assert [link.status for link in result.links] == ["proposed"]
    assert result.links[0].features["amount_basis"] == "amount_due"
    assert result.links[0].features["document_role"] == "obligation"
    assert len(result.entries) == 2


def test_unprinted_currency_is_a_warning_on_the_link_not_a_reason_to_hide_it():
    """Regression: a batch whose receipts and bank lines print no currency showed no
    relationship at all, so a possible double count was invisible."""
    result = run(sale(currency=None), bank(bank_record()))
    assert [link.status for link in result.links] == ["proposed"]
    link = result.links[0]
    assert link.features["currency"] == "unresolved"
    assert "CURRENCY_UNRESOLVED_FOR_LINK" in link.features["warnings"].split()
    assert "currency is not printed" in link.explanation
    assert len(result.entries) == 2
    for name in ("src-sale", "src-bank"):
        assert "POSSIBLE_DOUBLE_COUNT" in entry_for(result, name).flags
    assert "CURRENCY_UNRESOLVED" in entry_for(result, "src-sale").flags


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
        ({"method": "cash"}, {}, "CASH_NO_BANK_MATCH_EXPECTED"),
        (
            {"method": None, "tendered": "20.00", "change": "7.60"},
            {},
            "CASH_NO_BANK_MATCH_EXPECTED",
        ),
        ({"currency": "EUR"}, {}, "CURRENCY_MISMATCH"),
    ],
)
def test_out_of_scope_records_are_flagged_and_not_linked(fields, line, flag):
    result = run(sale(**fields), bank(bank_record(**line)))
    assert result.links == []
    assert flag in entry_for(result, "src-sale").flags
    assert len(result.entries) == 2


@pytest.mark.parametrize(
    "fields",
    [{"method": "cash"}, {"method": None, "tendered": "20.00", "change": "7.60"}],
)
def test_cash_receipt_is_never_linked_and_same_amount_line_is_flagged(fields):
    result = run(sale(**fields), bank())
    assert result.links == []
    for row in result.entries:
        assert "UNLINKED_SAME_AMOUNT" in row.flags
        assert "POSSIBLE_DOUBLE_COUNT" not in row.flags


def test_cash_receipt_is_not_a_rival():
    result = run(sale("src-card"), sale("src-cash", method="cash"), bank())
    [link] = result.links
    assert (link.a.source_id, link.status, link.competing) == ("src-card", "proposed", [])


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
    [link] = result.links
    assert (link.status, link.features["attribution"]) == ("ambiguous", "conflict")
    assert "Attribution conflict" in link.explanation
    for row in result.entries:
        assert {"ATTRIBUTION_CONFLICT", "POSSIBLE_DOUBLE_COUNT"} <= set(row.flags)


def test_unknown_account_owner_keeps_the_link_with_attribution_unresolved():
    result = run(sale(party="Juniper Labs"), bank(owner=None))
    [link] = result.links
    assert (link.status, link.features["attribution"]) == ("proposed", "owner_unknown")
    assert "Attribution unresolved" in link.explanation
    assert all("ATTRIBUTION_UNRESOLVED" in e.flags for e in result.entries)
    known = run(sale(party="Juniper Labs"), bank(owner="Juniper Labs LLC")).links[0]
    assert (known.status, known.features["attribution"]) == ("proposed", "consistent")
    assert "ATTRIBUTION" not in known.features["warnings"]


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


def test_new_date_paths_do_not_depend_on_input_order():
    documents = [
        sale("src-a", day=ambiguous_day("2026-04-05", "2026-05-04")),
        sale("src-b", merchant="Oakfern Hardware", total="40.00", day=date(2026, 5, 20)),
        sale("src-c", merchant="Larkspur Books", total="9.99", method="cash"),
        bank(
            bank_record("b1"),
            bank_record("b2", day=date(2026, 5, 2), text="OAKFERN HARDWARE", amount="-40.00"),
            bank_record("b3", text="LARKSPUR BOOKS", amount="-9.99"),
        ),
    ]
    forward = run(*documents)
    backward = run(*documents[::-1])
    assert s.canonical_json(forward) == s.canonical_json(backward)
    assert sorted(x.features["date_check"] for x in forward.links) == [
        "bank_before_document",
        "document_date_ambiguous",
    ]


def test_one_document_per_source():
    with pytest.raises(ValueError):
        reconcile([sale(), sale()], **POLICIES)
