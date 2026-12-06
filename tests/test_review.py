"""Review state machine tests on synthetic batches."""

from datetime import date

from intake_engine import schema as s
from intake_engine.reconcile import reconcile
from intake_engine.review import apply_event, initial_review_state
from tests import contract_examples as ex
from tests.test_reconcile import (
    POLICIES,
    assert_valid,
    bank,
    bank_record,
    contract_batch,
    document,
    entry_for,
    sale,
)

WHO = {"actor": "reviewer-t", "at": ex.T2, "policy_version": "0"}


def start(*documents):
    state = initial_review_state(list(documents), reconcile(list(documents), **POLICIES))
    assert_valid(state)
    return state


def step(state, event):
    result = apply_event(state, event)
    assert_valid(result)
    assert_valid(result.reconciliation)
    placed = sorted(r.key for e in result.reconciliation.entries for r in e.source_records)
    assert placed == sorted(r.key for r in result.reconciliation.inputs)
    return result


def revisions(state, refs):
    current = {r.record.key: r.revision for r in state.revisions}
    return [s.RecordRevision(record=ref, revision=current[ref.key]) for ref in refs]


def row(state, source_id, record_id=None):
    return entry_for(state.reconciliation, source_id, record_id)


def approval(state, entry, event_id, action="approve"):
    return s.ApprovalEvent(
        event_id=event_id,
        entry_id=entry.entry_id,
        action=action,
        expected_revisions=revisions(state, entry.source_records),
        **WHO,
    )


def decision(state, link, event_id, verdict):
    return s.LinkDecisionEvent(
        event_id=event_id,
        link_id=link.link_id,
        decision=verdict,
        expected_revisions=revisions(state, [link.a, link.b]),
        **WHO,
    )


def correction(state, source_id, field, old, new, event_id, record_id=None, revision=None):
    ref = next(
        r
        for r in state.reconciliation.inputs
        if r.source_id == source_id and record_id in (None, r.record_id)
    )
    return s.CorrectionEvent(
        event_id=event_id,
        record=ref,
        field=f"records/{ref.record_id}/{field}",
        expected_revision=revisions(state, [ref])[0].revision if revision is None else revision,
        old_value=old,
        new_value=new,
        **WHO,
    )


def last_rejection(state):
    return state.rejected_events[-1].reason_code


def test_initial_state():
    state = start(*contract_batch())
    assert {r.revision for r in state.revisions} == {0}
    assert state.applied_events == state.rejected_events == []
    assert all(link.status != "confirmed" for link in state.reconciliation.links)


def test_confirm_groups_two_rows_and_reject_restores_them():
    state = start(sale(), bank())
    [link] = state.reconciliation.links
    original = state.reconciliation.entries

    confirmed = step(state, decision(state, link, "ev-1", "confirm"))
    [entry] = confirmed.reconciliation.entries
    assert len(entry.source_records) == 2
    assert (str(entry.signed_amount), entry.date_type) == ("-12.40", "posting")
    assert (entry.document_date, entry.posting_date) == (date(2026, 5, 4), date(2026, 5, 5))
    assert entry.description == "Maple Street Bakery"
    assert "PROPOSED_LINK" not in entry.flags
    assert confirmed.reconciliation.flags == []

    split = step(confirmed, decision(confirmed, link, "ev-2", "reject"))
    assert [e.entry_id for e in split.reconciliation.entries] == [e.entry_id for e in original]
    assert [x.status for x in split.reconciliation.links] == ["rejected"]
    assert all(e.link_ids == [link.link_id] for e in split.reconciliation.entries)


def test_grouped_row_approval_does_not_survive_the_split():
    state = start(sale(), bank())
    [link] = state.reconciliation.links
    state = step(state, decision(state, link, "ev-1", "confirm"))
    state = step(state, approval(state, state.reconciliation.entries[0], "ev-2"))
    assert state.reconciliation.entries[0].posting_eligible
    state = step(state, decision(state, link, "ev-3", "reject"))
    assert len(state.reconciliation.entries) == 2
    assert not any(e.posting_eligible for e in state.reconciliation.entries)


def test_approval_sets_eligibility_except_for_exceptions():
    state = start(sale(), bank(route="exception"))
    state = step(state, approval(state, row(state, "src-sale"), "ev-1"))
    state = step(state, approval(state, row(state, "src-bank"), "ev-2"))
    assert row(state, "src-sale").posting_eligible
    assert row(state, "src-bank").review_state == "approved"
    assert not row(state, "src-bank").posting_eligible
    state = step(state, approval(state, row(state, "src-sale"), "ev-3", "withdraw"))
    assert row(state, "src-sale").review_state == "unreviewed"
    assert not row(state, "src-sale").posting_eligible


def test_correction_invalidates_approval_and_keeps_the_observation():
    state = start(sale(), bank())
    state = step(state, approval(state, row(state, "src-sale"), "ev-1"))
    state = step(
        state,
        correction(
            state,
            "src-sale",
            "merchant",
            "Maple Street Bakery",
            "Maple Street Bakery Annex",
            "ev-2",
        ),
    )
    entry = row(state, "src-sale")
    assert (entry.review_state, entry.posting_eligible) == ("unreviewed", False)
    assert entry.description == "Maple Street Bakery Annex"
    assert entry.route == "review"  # was clean; checks were not rerun
    assert "CORRECTED_NOT_REVERIFIED" in entry.flags
    assert revisions(state, entry.source_records)[0].revision == 1
    sales = next(d for d in state.documents if d.extraction.source_id == "src-sale")
    assert sales.extraction.records[0].merchant.value == "Maple Street Bakery"
    verdict = sales.field_verdicts["records/r1/merchant"]
    assert verdict.resolution.correction_event_id == "ev-2"


def test_correction_withdraws_a_confirmed_link():
    state = start(sale(), bank())
    [link] = state.reconciliation.links
    state = step(state, decision(state, link, "ev-1", "confirm"))
    state = step(state, correction(state, "src-sale", "total", "12.40", "21.40", "ev-2"))
    assert len(state.reconciliation.entries) == 2
    [kept] = state.reconciliation.links
    assert (kept.link_id, kept.status) == (link.link_id, "ambiguous")
    assert kept.features["confirmation"] == "invalidated_by_correction"
    # A later unrelated change keeps the decided link visible.
    state = step(state, correction(state, "src-bank", "balance_after", None, "100.00", "ev-3"))
    assert [x.link_id for x in state.reconciliation.links] == [link.link_id]


def test_correction_of_an_unresolved_amount_creates_a_proposal():
    state = start(sale(total=None), bank())
    assert state.reconciliation.links == []
    state = step(state, correction(state, "src-sale", "total", None, "12.40", "ev-1"))
    assert [x.status for x in state.reconciliation.links] == ["proposed"]
    assert str(row(state, "src-sale").signed_amount) == "-12.40"


def test_correcting_an_input_blanks_the_derived_total():
    state = start(ex.receipt_verified(), ex.bank_verified())
    assert str(row(state, ex.RECEIPT_SOURCE_ID).signed_amount) == "-35.87"
    state = step(
        state, correction(state, ex.RECEIPT_SOURCE_ID, "subtotal", "33.25", "34.25", "ev-1")
    )
    assert row(state, ex.RECEIPT_SOURCE_ID).signed_amount is None
    assert "AMOUNT_UNRESOLVED" in row(state, ex.RECEIPT_SOURCE_ID).flags
    receipt = next(d for d in state.documents if d.extraction.source_id == ex.RECEIPT_SOURCE_ID)
    assert receipt.field_verdicts["records/r1/total"].resolution.origin == "unresolved"


def test_adding_an_adjustment_blanks_the_derived_total():
    state = start(ex.receipt_verified())
    event = correction(state, ex.RECEIPT_SOURCE_ID, "adjustments/new1/amount", None, "1.00", "ev-1")
    state = step(state, event)
    assert row(state, ex.RECEIPT_SOURCE_ID).signed_amount is None


def test_unaffected_approval_survives_another_records_correction():
    other = sale("src-other", merchant="Quill Supply", total="99.00")
    state = start(sale(), bank(), other)
    state = step(state, approval(state, row(state, "src-other"), "ev-1"))
    approved = row(state, "src-other")
    state = step(state, correction(state, "src-sale", "total", "12.40", "13.00", "ev-2"))
    assert row(state, "src-other") == approved


def test_rejected_mark_survives_changes_elsewhere():
    state = start(sale(), bank())
    state = step(state, approval(state, row(state, "src-sale"), "ev-1", "reject"))
    [link] = state.reconciliation.links
    refused = step(state, decision(state, link, "ev-2", "confirm"))
    assert last_rejection(refused) == "invalid"
    state = step(state, decision(state, link, "ev-3", "reject"))
    assert row(state, "src-sale").review_state == "rejected"


def test_stale_events_are_rejected_logged_and_change_nothing():
    state = start(sale(), bank())
    [link] = state.reconciliation.links
    old_view = state
    state = step(state, correction(state, "src-sale", "total", "12.40", "12.41", "ev-1"))
    state = step(state, correction(state, "src-sale", "total", "12.41", "12.40", "ev-2"))
    stale = [
        correction(old_view, "src-sale", "total", "12.40", "50.00", "ev-3"),
        approval(old_view, row(old_view, "src-sale"), "ev-4"),
        decision(old_view, link, "ev-5", "confirm"),
    ]
    for event in stale:
        after = step(state, event)
        assert last_rejection(after) == "stale_revision"
        assert after.rejected_events[-1].event == event
        assert after.reconciliation == state.reconciliation
        assert after.applied_events == state.applied_events
        state = after
    assert len(state.rejected_events) == 3


def test_duplicate_unknown_and_invalid_events():
    state = start(sale(), bank())
    entry = row(state, "src-sale")
    state = step(state, approval(state, entry, "ev-1"))
    assert last_rejection(step(state, approval(state, entry, "ev-1"))) == "duplicate_event"
    unknown = s.ApprovalEvent(
        event_id="ev-2",
        entry_id="e-nothing",
        action="approve",
        expected_revisions=revisions(state, entry.source_records),
        **WHO,
    )
    assert last_rejection(step(state, unknown)) == "unknown_target"
    for field, old, new in [
        ("total", "12.40", "twelve"),
        ("total", "99.99", "13.00"),
        ("nickname", None, "x"),
        ("merchant", "Maple Street Bakery", "  "),
    ]:
        bad = correction(state, "src-sale", field, old, new, "ev-3")
        assert last_rejection(step(state, bad)) == "invalid"


def test_a_record_cannot_be_in_two_confirmed_links():
    state = start(sale(), bank(bank_record("b1"), bank_record("b2", day=date(2026, 5, 7))))
    first, second = state.reconciliation.links
    state = step(state, decision(state, first, "ev-1", "confirm"))
    assert len(state.reconciliation.entries) == 2
    after = step(state, decision(state, second, "ev-2", "confirm"))
    assert last_rejection(after) == "invalid"


def test_rejecting_one_ambiguous_link_never_confirms_the_other():
    state = start(sale(), bank(bank_record("b1"), bank_record("b2", day=date(2026, 5, 7))))
    state = step(state, decision(state, state.reconciliation.links[0], "ev-1", "reject"))
    assert [x.status for x in state.reconciliation.links] == ["rejected", "ambiguous"]
    state = step(state, correction(state, "src-sale", "total", "12.40", "12.40", "ev-2"))
    assert [x.status for x in state.reconciliation.links] == ["rejected", "proposed"]


def test_confirming_an_alternative_withdraws_the_other_proposal():
    undated = bank_record("b2", day=None, text="POS MAPLE STREET")
    state = start(sale(), bank(bank_record("b1", day=date(2026, 5, 4)), undated))
    proposed, other = state.reconciliation.links
    assert (proposed.status, other.status) == ("proposed", "ambiguous")
    state = step(state, decision(state, other, "ev-1", "confirm"))
    assert [x.status for x in state.reconciliation.links] == ["ambiguous", "confirmed"]


def add_event(source_id, record, event_id="ev-add"):
    return s.AddRecordEvent(event_id=event_id, source_id=source_id, record=record, **WHO)


def test_added_record_gets_a_row_can_be_corrected_and_resets_affected_approval():
    state = start(sale(), bank(bank_record("b1", text="UNRELATED", amount="-1.00")))
    state = step(state, approval(state, row(state, "src-sale"), "ev-1"))
    state = step(state, add_event("src-bank", bank_record("b2")))
    added = row(state, "src-bank", "b2")
    assert (added.route, "HUMAN_ADDED_RECORD" in added.flags) == ("review", True)
    assert [x.status for x in state.reconciliation.links] == ["proposed"]
    assert row(state, "src-sale").review_state == "unreviewed"
    state = step(
        state, correction(state, "src-bank", "amount", "-12.40", "-14.00", "ev-2", record_id="b2")
    )
    assert str(row(state, "src-bank", "b2").signed_amount) == "-14.00"
    assert state.reconciliation.links == []


def test_add_record_refusals():
    state = start(sale(), ex.failed_extraction_verified())
    assert last_rejection(step(state, add_event("src-nowhere", bank_record()))) == "unknown_target"
    # Contract gap: a source with no extracted records cannot receive one.
    assert last_rejection(step(state, add_event("src-corrupt-01", bank_record()))) == "invalid"


def test_replaying_the_contract_scenario():
    state = start(*contract_batch())
    receipt_link = next(x for x in state.reconciliation.links if x.a == ex.RECEIPT_REF)
    state = step(state, decision(state, receipt_link, "ev-1", "confirm"))
    state = step(
        state,
        correction(state, ex.INVOICE_SOURCE_ID, "document_date", None, "2026-03-04", "ev-2"),
    )
    state = step(state, add_event(ex.BANK_SOURCE_ID, ex.ADDED_BANK_LINE, "ev-4"))
    stale = correction(
        state, ex.INVOICE_SOURCE_ID, "document_date", None, "2026-04-03", "ev-3", revision=0
    )
    state = step(state, stale)
    assert last_rejection(state) == "stale_revision"
    grouped = row(state, ex.RECEIPT_SOURCE_ID)
    assert len(grouped.source_records) == 2
    assert len(state.reconciliation.entries) == 5


def test_externally_built_state_keeps_untouched_rows_verbatim():
    state = ex.review_state()
    before = {e.entry_id: e for e in state.reconciliation.entries}
    old = "QUARTERLY PLATFORM FEE"
    event = correction(
        state, ex.BANK_SOURCE_ID, "description", old, "ANNUAL FEE", "ev-9", record_id="b3"
    )
    after = step(state, event)
    rows = {e.entry_id: e for e in after.reconciliation.entries}
    assert rows["e-receipt-b1"] == before["e-receipt-b1"]
    assert rows["e-b4"] == before["e-b4"]
    assert rows["e-b3"].description == "ANNUAL FEE"
    # Unconfirmed links are recomputed from current values: 14 days is outside the window.
    assert [x.link_id for x in after.reconciliation.links] == ["lk-1"]


def test_functions_do_not_mutate_the_input_state():
    state = start(sale(), bank(), document("src-empty", []))
    snapshot = s.canonical_json(state)
    apply_event(state, correction(state, "src-sale", "total", "12.40", "1.00", "ev-1"))
    apply_event(state, decision(state, state.reconciliation.links[0], "ev-2", "confirm"))
    assert s.canonical_json(state) == snapshot
