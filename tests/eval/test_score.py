import json
from pathlib import Path

import pytest

from eval.labels import FieldLabel, FixtureLabel, LabelSet
from eval.score import score
from intake_engine import schema as s
from tests import contract_examples as examples

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def labels():
    return LabelSet(
        dataset_version="contract-smoke-v2",
        fixtures=tuple(
            FixtureLabel.model_validate_json((FIXTURES / f"{name}.json").read_text())
            for name in ("receipt", "invoice", "bank", "corrupt")
        ),
        expected_links=json.loads((FIXTURES / "links.json").read_text()),
    )


@pytest.fixture
def documents():
    return [
        examples.receipt_verified(),
        examples.invoice_verified(),
        examples.bank_verified(),
        examples.failed_extraction_verified(),
    ]


@pytest.fixture
def eligible_bank(labels):
    bank = next(fixture for fixture in labels.fixtures if fixture.fixture_id == "bank")
    bank = FixtureLabel.model_validate(
        {
            **bank.model_dump(mode="json"),
            "records": [
                {
                    **record.model_dump(mode="json"),
                    "eligible": True,
                    "ineligibility_reason": None,
                    "currency_assumption": None,
                    "fields": {
                        **record.model_dump(mode="json")["fields"],
                        "currency": {"status": "read", "value": "USD"},
                    },
                }
                for record in bank.records
            ],
        }
    )
    document = examples.bank_verified()
    records = [
        record.model_copy(update={"currency": s.CurrencyObservation(status="read", value="USD")})
        for record in document.extraction.records
    ]
    routings = [
        s.RoutingDecision(
            record_id=record.record_id,
            policy_id=policy,
            policy_version="0.0",
            route=route,
        )
        for policy, route in (("strict_anchor", "review"), ("evidence_neutral", "clean"))
        for record in records
    ]
    document = document.model_copy(
        update={
            "extraction": document.extraction.model_copy(update={"records": records}),
            "routings": routings,
            "assumptions": [],
            "flags": [],
        }
    )
    return LabelSet(dataset_version="explicit-bank-currency", fixtures=(bank,)), document


def metric(report, name, numerator, denominator):
    assert report["metrics"][name] == {
        "numerator": numerator,
        "denominator": denominator,
        "rate": numerator / denominator if denominator else None,
    }


def replace_records(document, records):
    return document.model_copy(
        update={
            "extraction": document.extraction.model_copy(update={"records": records}),
            "routings": [
                route
                for route in document.routings
                if route.record_id is None
                or route.record_id in {record.record_id for record in records}
            ],
        }
    )


def test_existing_batch_scores_labels_and_links(labels, documents):
    report = score(labels, documents, examples.reconciliation_proposed())
    metric(report, "required_field_correctness", 20, 20)
    metric(report, "omitted_records", 0, 5)
    metric(report, "extra_records", 0, 5)
    metric(report, "expected_source_failures_surfaced", 1, 1)
    assert report["reconciliation"]["proposal_recall"]["numerator"] == 2


def test_missing_bank_row_penalizes_required_fields_even_with_partial_error(labels, documents):
    bank = replace_records(documents[2], documents[2].extraction.records[1:])
    bank.extraction.errors.append(s.ExtractionError(code="truncated", message="partial output"))
    report = score(labels, [*documents[:2], bank, documents[3]])
    metric(report, "silent_omissions", 1, 5)
    metric(report, "omitted_records", 1, 5)
    metric(report, "required_field_correctness", 16, 20)


@pytest.mark.parametrize(
    ("complete", "error", "route", "silent"),
    [
        ("unknown", True, "exception", 0),
        ("complete", False, "exception", 3),
        ("unknown", False, "exception", 3),
        ("complete", True, "exception", 3),
        ("unknown", True, "review", 3),
        ("unknown", True, None, 3),
    ],
)
def test_only_explicit_whole_source_failure_surfaces_all_omissions(
    labels, documents, complete, error, route, silent
):
    bank = replace_records(documents[2], [])
    errors = [s.ExtractionError(code="timeout", message="no response")] if error else []
    bank = replace_source_outcome(bank, complete, errors, route)
    report = score(labels, [*documents[:2], bank, documents[3]])
    metric(report, "omitted_records", 3, 5)
    metric(report, "silent_omissions", silent, 5)
    metric(report, "required_field_correctness", 8, 20)
    metric(report, "surfaced_source_failures", 1 + (silent == 0), 4)
    metric(report, "false_source_failures", int(silent == 0), 3)
    metric(report, "sources_without_complete_record_claim", 1 + (complete != "complete"), 4)


def replace_source_outcome(document, completeness, errors, route):
    return document.model_copy(
        update={
            "extraction": document.extraction.model_copy(
                update={"records_complete": completeness, "errors": errors}
            ),
            "routings": []
            if route is None
            else [
                s.RoutingDecision(
                    record_id=None, policy_id="strict_anchor", policy_version="0.0", route=route
                )
            ],
        }
    )


def test_whole_source_failures_on_ineligible_documents_are_counted(
    labels, documents, eligible_bank
):
    eligible_labels, clean = eligible_bank
    fixture = eligible_labels.fixtures[0]
    fixture = fixture.model_copy(
        update={
            "fixture_id": "clean-bank",
            "source_id": "src-clean-bank",
            "document_group": "clean-bank",
            "content_sha256": "c" * 64,
            "records": fixture.records[:1],
        }
    )
    labels = LabelSet(dataset_version=labels.dataset_version, fixtures=(*labels.fixtures, fixture))
    clean = replace_records(clean, clean.extraction.records[:1])
    clean = clean.model_copy(
        update={
            "extraction": clean.extraction.model_copy(
                update={"source_id": fixture.source_id, "content_sha256": fixture.content_sha256}
            ),
            "routings": [route.model_copy(update={"route": "clean"}) for route in clean.routings],
        }
    )

    failed = documents[-1]
    operational_failures = [
        failed.model_copy(
            update={
                "extraction": failed.extraction.model_copy(
                    update={
                        "source_id": document.extraction.source_id,
                        "content_sha256": document.extraction.content_sha256,
                        "errors": [s.ExtractionError(code="timeout", message="no response")],
                    }
                )
            }
        )
        for document in documents[:-1]
    ]
    report = score(labels, [clean, *operational_failures, failed])
    metric(report, "wrong_accepted", 0, 1)
    metric(report, "silent_omissions", 0, 6)
    metric(report, "safe_automation_coverage", 1, 1)
    metric(report, "omitted_records", 5, 6)
    metric(report, "required_field_correctness", 4, 24)
    metric(report, "surfaced_source_failures", 4, 5)
    metric(report, "false_source_failures", 3, 4)
    assert {row["source_id"] for row in report["documents"] if row["false_source_failure"]} == {
        document.extraction.source_id for document in operational_failures
    }


def test_extras_create_review_workload(labels, documents):
    bank = documents[2]
    extras = [
        bank.extraction.records[0].model_copy(update={"record_id": f"copy-{i}"}) for i in range(10)
    ]
    bank = replace_records(bank, [*bank.extraction.records, *extras])
    bank.routings.extend(
        bank.routings[0].model_copy(update={"record_id": extra.record_id}) for extra in extras
    )
    report = score(labels, [*documents[:2], bank, documents[3]])
    metric(report, "extra_records_per_source", 10, 4)
    metric(report, "extra_share_of_review_records", 10, 15)
    assert len(report["documents"][0]["extras"]) == 10


def test_missing_route_invalidates_run_without_diluting_unnecessary_review(eligible_bank):
    labels, bank = eligible_bank
    bank = bank.model_copy(update={"routings": bank.routings[1:]})
    report = score(labels, [bank])
    metric(report, "unnecessary_review", 2, 2)
    metric(report, "missing_record_routes", 1, 3)
    assert report["acceptance_invalid_reasons"][0]["code"] == "missing_record_route"


def test_clean_document_route_on_expected_failure_is_charged(labels, documents):
    invalid = documents[3]
    failed = replace_source_outcome(invalid, "unknown", invalid.extraction.errors, "clean")
    report = score(labels, [*documents[:3], failed])
    metric(report, "wrong_accepted_sources", 1, 1)
    metric(report, "expected_source_failures_surfaced", 0, 1)
    assert report["acceptance_invalid_reasons"][0]["code"] == "unsafe_clean_source"


def test_clean_document_route_on_unexpected_source_is_charged(labels, documents):
    extra = replace_source_outcome(documents[-1], "complete", [], "clean")
    extra = extra.model_copy(
        update={
            "extraction": extra.extraction.model_copy(
                update={
                    "source_id": "unmanifested-source",
                }
            )
        }
    )
    report = score(labels, [*documents, extra])
    metric(report, "wrong_accepted_sources", 1, 1)
    assert report["acceptance_invalid_reasons"] == [
        {"code": "unexpected_source_result", "source_id": "unmanifested-source"},
        {"code": "unsafe_clean_source", "source_id": "unmanifested-source"},
    ]


def test_extra_and_duplicate_records_count(labels, documents):
    bank = documents[2]
    duplicate = bank.extraction.records[0].model_copy(update={"record_id": "zz-copy"})
    bank = replace_records(bank, [*bank.extraction.records, duplicate])
    report = score(labels, [*documents[:2], bank, documents[3]])
    metric(report, "extra_records", 1, 6)
    metric(report, "omitted_records", 0, 5)
    metric(report, "missing_record_routes", 1, 6)
    assert report["documents"][0]["extras"][0]["prediction_ref"].endswith("/zz-copy")


def test_wrong_material_value_on_clean_record_counts(eligible_bank):
    labels, bank = eligible_bank
    first, *others = bank.extraction.records
    wrong = first.model_copy(update={"amount": s.AmountObservation(value="-35.78", status="read")})
    report = score(
        labels, [replace_records(bank, [wrong, *others])], routing_policy_id="evidence_neutral"
    )
    metric(report, "wrong_accepted", 1, 3)
    metric(report, "safe_automation_coverage", 2, 3)


@pytest.mark.parametrize(
    ("mutation", "wrong"),
    [
        ("no_verdict", False),
        ("unresolved_null", False),
        ("observed_null", False),
        ("invented_observation", True),
        ("invented_resolution", True),
        ("derived_value", True),
    ],
)
def test_absent_material_field_on_clean_record(labels, documents, mutation, wrong):
    fixture = labels.fixtures[0].model_dump()
    row = fixture["records"][0]
    row.update(eligible=True, ineligibility_reason=None)
    row["fields"]["total"] = {"status": "read", "value": "35.87"}
    row["fields"]["amount_paid"] = {"status": "absent", "allow_null": True, "material": True}
    labelled_receipt = FixtureLabel.model_validate(fixture)
    labels = LabelSet(dataset_version=labels.dataset_version, fixtures=(labelled_receipt,))

    payload = documents[0].model_dump()
    record = payload["extraction"]["records"][0]
    record["total"] = {"status": "read", "value": "35.87"}
    path = f"records/{record['record_id']}"
    payload["field_verdicts"].pop(f"{path}/total")
    if mutation == "invented_observation":
        record["amount_paid"] = {"status": "read", "value": "35.87"}
    elif mutation != "no_verdict":
        resolution = {"origin": "observed", "value": None}
        if mutation == "unresolved_null":
            resolution["origin"] = "unresolved"
        elif mutation == "invented_resolution":
            resolution["value"] = "35.87"
        elif mutation == "derived_value":
            resolution.update(
                origin="derived",
                value="35.87",
                formula_id="copy_total",
                input_fields=[f"{path}/total"],
            )
        payload["field_verdicts"][f"{path}/amount_paid"] = {
            "support": "not_applicable",
            "resolution": resolution,
        }
    payload["routings"][0]["route"] = "clean"
    report = score(labels, [s.VerifiedDocument.model_validate(payload)])
    metric(report, "wrong_accepted", int(wrong), 1)
    metric(report, "safe_automation_coverage", int(not wrong), 1)
    assert report["documents"][0]["records"][0]["unsafe_fields"] == (
        ["amount_paid"] if wrong else []
    )


@pytest.mark.parametrize(
    ("name", "status"),
    [
        ("total", "absent"),
        ("amount_paid", "read"),
        ("amount_paid", "unknown"),
        ("amount_paid", "unreadable"),
    ],
)
def test_eligible_label_rejects_unresolved_required_or_present_material_field(labels, name, status):
    row = labels.fixtures[0].records[0].model_dump()
    row.update(eligible=True, ineligibility_reason=None)
    row["fields"]["total"] = {"status": "read", "value": "35.87"}
    row["fields"][name] = {"status": status, "allow_null": True, "material": True}
    if status == "read":
        row["fields"][name]["raw_text"] = "35.87"
    with pytest.raises(ValueError, match="eligible records need resolved"):
        type(labels.fixtures[0].records[0]).model_validate(row)


def test_false_proposal_and_missed_link_are_counted(labels, documents):
    proposal = examples.reconciliation_proposed()
    wrong = proposal.links[0].model_copy(update={"b": examples.BANK_REFS["b3"]})
    payload = {**proposal.model_dump(), "links": [wrong, proposal.links[1]]}
    # Contract 0.1.0-rc1 requires each entry to list exactly the links that touch it.
    for entry in payload["entries"]:
        if entry["entry_id"] == "e-b1":
            entry["link_ids"] = []
        if entry["entry_id"] == "e-b3":
            entry["link_ids"] = ["lk-1"]
    result = s.ReconciliationResult.model_validate(payload)
    report = score(labels, documents, result)["reconciliation"]
    assert report["false_proposed_links"] == {"numerator": 1, "denominator": 2, "rate": 0.5}
    assert report["missed_proposed_links"] == {"numerator": 1, "denominator": 2, "rate": 0.5}
    assert report["suppressed_rows_without_confirmed_link"]["numerator"] == 0


def test_worksheet_suppression_detected_even_if_row_is_dropped_from_inputs(labels, documents):
    proposal = examples.reconciliation_proposed()
    fee = examples.BANK_REFS["b3"]
    result = s.ReconciliationResult.model_validate(
        {
            **proposal.model_dump(),
            # Contract 0.1.0-rc1 rejects a competing candidate that is not an input.
            "links": [link.model_copy(update={"competing": []}) for link in proposal.links],
            "inputs": [ref for ref in proposal.inputs if ref != fee],
            "entries": [entry for entry in proposal.entries if fee not in entry.source_records],
        }
    )
    report = score(labels, documents, result)["reconciliation"]
    assert report["suppressed_rows_without_confirmed_link"] == {
        "numerator": 1,
        "denominator": 5,
        "rate": 0.2,
    }
    assert report["missing_input_records"] == [fee.key]


def test_system_confirmation_breaches_d009_and_cannot_collapse_rows(labels, documents):
    report = score(labels, documents, examples.reconciliation_confirmed())
    result = report["reconciliation"]
    assert result["system_confirmed_link_ids"] == ["lk-1"]
    assert result["suppressed_rows_without_confirmed_link"]["numerator"] == 1
    assert "correct_confirmed_links" not in result
    assert "d009_system_confirmation" in {
        row["code"] for row in report["acceptance_invalid_reasons"]
    }


def test_review_audit_accepts_event_backed_added_record_and_grouping(labels, documents):
    state = examples.review_state()
    # Confirm the manually added record as part of a pair with an extracted row.
    link = s.MatchLink(
        link_id="add-link",
        a=examples.BANK_REFS["b3"],
        b=examples.ADDED_REF,
        relation="other",
        status="confirmed",
        **examples.POLICY,
    )
    previous = state.applied_events[0]
    decision = previous.model_copy(
        update={
            "event_id": "ev-added-link",
            "link_id": link.link_id,
            "expected_revisions": [
                s.RecordRevision(record=ref, revision=0) for ref in (link.a, link.b)
            ],
        }
    )
    grouping = next(entry for entry in state.reconciliation.entries if entry.entry_id == "e-b3")
    grouping = grouping.model_copy(
        update={"source_records": [link.a, link.b], "link_ids": [link.link_id]}
    )
    batch = s.ReconciliationResult.model_validate(
        {
            **state.reconciliation.model_dump(),
            "entries": [
                entry
                for entry in state.reconciliation.entries
                if entry.entry_id not in ("e-b3", "e-b4")
            ]
            + [grouping],
            "links": [*state.reconciliation.links, link],
        }
    )
    state = s.ReviewState.model_validate(
        {
            **state.model_dump(),
            "reconciliation": batch,
            "applied_events": [*state.applied_events, decision],
        }
    )
    result = score(labels, documents, review_state=state)["post_review_reconciliation_audit"]
    assert result["unexpected_input_records"] == []
    assert result["missing_input_records"] == []
    assert result["unsupported_groupings"] == []
    assert result["human_added_records"] == [examples.ADDED_REF.key]


def test_d018_detects_large_entry_and_connected_proposals(labels, documents):
    batch = examples.reconciliation_proposed()
    receipt, bank = batch.links[0].a, batch.links[0].b
    third = examples.BANK_REFS["b3"]
    additional = batch.links[0].model_copy(update={"link_id": "lk-3", "a": bank, "b": third})
    members = [receipt, bank, third]
    grouped = batch.entries[0].model_copy(
        update={"source_records": members, "entry_id": "too-many"}
    )
    # Model a malformed projection that would be rejected by the contract validator.
    batch = batch.model_copy(update={"links": [*batch.links, additional], "entries": [grouped]})
    result = score(labels, documents, batch)["reconciliation"]
    assert result["oversized_worksheet_entry_ids"] == ["too-many"]
    assert result["oversized_link_components"] == [sorted(ref.key for ref in members)]
    assert result["unsupported_groupings"] == [{"entry_id": "too-many", "count": 2}]
    alternatives = batch.model_copy(
        update={"links": [link.model_copy(update={"status": "ambiguous"}) for link in batch.links]}
    )
    result = score(labels, documents, alternatives)["reconciliation"]
    assert result["oversized_link_components"] == []


def test_reconciliation_checks_recordless_outcomes_and_missing_sources(labels, documents):
    batch = examples.reconciliation_proposed()
    corrupt = examples.CORRUPT_SOURCE
    clean_empty = s.RecordlessSource(
        source_id="synthetic-empty", run_id="empty-run", outcome="no_records"
    )
    empty_doc = documents[3].extraction.model_copy(
        update={
            "source_id": clean_empty.source_id,
            "records_complete": "complete",
            "errors": [],
            "run": documents[3].extraction.run.model_copy(update={"run_id": clean_empty.run_id}),
        }
    )
    empty_fixture = labels.fixtures[3].model_copy(
        update={
            "fixture_id": "empty",
            "source_id": clean_empty.source_id,
            "expected_source_failure": False,
        }
    )
    labels = labels.model_copy(update={"fixtures": (*labels.fixtures, empty_fixture)})
    documents = [*documents, s.VerifiedDocument(extraction=empty_doc, rules_version="rules-0.0")]
    wrong = corrupt.model_copy(update={"outcome": "no_records", "run_id": None})
    foreign = clean_empty.model_copy(update={"source_id": "unknown"})
    batch = batch.model_copy(update={"recordless_sources": [wrong, foreign]})
    result = score(labels, documents, batch)["reconciliation"]
    assert result["missing_recordless_sources"] == [clean_empty.source_id]
    assert result["unexpected_recordless_sources"] == [foreign.source_id]
    assert result["incorrect_recordless_sources"] == [
        {
            "source_id": corrupt.source_id,
            "expected": {"run_id": corrupt.run_id, "outcome": "failed"},
            "actual": {"run_id": None, "outcome": "no_records"},
        }
    ]


def test_review_all_shows_zero_wrong_accepted_count_and_zero_coverage(eligible_bank):
    labels, bank = eligible_bank
    report = score(labels, [bank])
    metric(report, "wrong_accepted", 0, 0)
    metric(report, "safe_automation_coverage", 0, 3)
    metric(report, "unnecessary_review", 3, 3)


def test_derived_value_does_not_count_as_observed_success(labels, documents):
    report = score(labels, documents)
    metric(report, "derived_value_correctness", 1, 1)
    unknown_total = s.AmountObservation(status="unknown", value=None)
    receipt = documents[0]
    record = receipt.extraction.records[0].model_copy(update={"total": unknown_total})
    mutated = score(labels, [replace_records(receipt, [record]), *documents[1:]])
    metric(mutated, "derived_value_correctness", 1, 1)
    metric(mutated, "required_field_correctness", 19, 20)
    metric(report, "observed_value_exactness", 25, 25)
    metric(mutated, "observed_value_exactness", 25, 25)
    metric(report, "field_correctness", 51, 51)
    metric(mutated, "field_correctness", 50, 51)


def test_null_only_correct_where_explicitly_allowed(eligible_bank):
    labels, bank = eligible_bank
    first, *others = bank.extraction.records
    missing = first.model_copy(update={"amount": s.AmountObservation(value=None, status="absent")})
    report = score(labels, [replace_records(bank, [missing, *others])])
    metric(report, "required_field_correctness", 11, 12)
    metric(report, "unnecessary_abstentions", 1, 12)
    with pytest.raises(ValueError, match="explicitly allow null"):
        FieldLabel(status="absent")


def test_order_independence_across_labels_records_links_and_documents(labels, documents):
    result = examples.reconciliation_proposed()
    report = score(labels, documents, result)
    shuffled_labels = labels.model_copy(
        update={
            "fixtures": tuple(
                fixture.model_copy(update={"records": tuple(reversed(fixture.records))})
                for fixture in reversed(labels.fixtures)
            ),
            "expected_links": tuple(reversed(labels.expected_links)),
        }
    )
    shuffled_docs = [
        replace_records(doc, list(reversed(doc.extraction.records))) for doc in reversed(documents)
    ]
    shuffled_reconciliation = result.model_copy(
        update={
            "entries": list(reversed(result.entries)),
            "inputs": list(reversed(result.inputs)),
            "links": list(reversed(result.links)),
        }
    )
    assert json.dumps(score(shuffled_labels, shuffled_docs, shuffled_reconciliation)) == json.dumps(
        report
    )


def test_empty_denominators_are_undefined_not_zero_or_one():
    report = score(LabelSet(dataset_version="empty", fixtures=()), [])
    assert report["unavailable_metrics"]["evidence_reference_existence"]
    assert all(
        counts == {"numerator": 0, "denominator": 0, "rate": None}
        for counts in report["metrics"].values()
    )


def test_same_extraction_has_different_policy_coverage(eligible_bank):
    labels, bank = eligible_bank
    strict = score(labels, [bank], routing_policy_id="strict_anchor")
    neutral = score(labels, [bank], routing_policy_id="evidence_neutral")
    metric(strict, "safe_automation_coverage", 0, 3)
    metric(neutral, "safe_automation_coverage", 3, 3)
    metric(neutral, "wrong_accepted", 0, 3)
    assert (
        strict["metrics"]["required_field_correctness"]
        == neutral["metrics"]["required_field_correctness"]
    )


def test_rejected_candidate_does_not_hide_missed_proposal(labels, documents):
    proposal = examples.reconciliation_proposed()
    rejected = proposal.links[0].model_copy(update={"status": "rejected"})
    result = proposal.model_copy(update={"links": [rejected, proposal.links[1]]})
    report = score(labels, documents, result)["reconciliation"]
    assert report["link_status_counts"]["rejected"] == 1
    assert report["missed_proposed_links"]["numerator"] == 1


def test_alignment_can_find_both_pairs_when_greedy_identity_match_cannot(eligible_bank):
    labels, bank = eligible_bank
    fixture = labels.fixtures[0]
    labelled = {record.record_id: record for record in fixture.records}
    coffee = labelled["coffee-debit"]
    fee = labelled["platform-fee"]
    first, _, last = bank.extraction.records
    # The first prediction can match either label: same description/date/amount as
    # the coffee debit, and the platform fee's distinct reference. The other
    # prediction only qualifies for the coffee debit. Both pairs are possible.
    reference = s.TextObservation(value="fee-ref", status="read")
    first = first.model_copy(update={"reference": reference})
    last = last.model_copy(
        update={
            "description": first.description,
            "posting_date": first.posting_date,
        }
    )
    fee = fee.model_copy(
        update={"fields": {**fee.fields, "reference": FieldLabel(status="read", value="fee-ref")}}
    )
    labels = labels.model_copy(
        update={
            "fixtures": (
                fixture.model_copy(
                    update={"records": (coffee, fee)},
                ),
            )
        }
    )
    report = score(labels, [replace_records(bank, [first, last])])
    metric(report, "omitted_records", 0, 2)
    assert [
        row["prediction_ref"].rsplit("/", 1)[1] for row in report["documents"][0]["records"]
    ] == ["b3", "b1"]


def test_label_accepts_contract_split_payment(labels):
    receipt = next(f.records[0] for f in labels.fixtures if f.fixture_id == "receipt")
    _validate_field_change(receipt, "payment_method", {"status": "read", "value": "split"})


@pytest.mark.parametrize("name", ["payment_method", "payment_state"])
def test_label_rejects_unknown_payment_value(labels, name):
    receipt = next(f.records[0] for f in labels.fixtures if f.fixture_id == "receipt")
    with pytest.raises(ValueError, match=f"unknown {name}"):
        _validate_field_change(receipt, name, {"status": "read", "value": "unknown"})
    _validate_field_change(receipt, name, {"status": "unknown", "allow_null": True})


def test_label_requires_uppercase_currency(labels):
    with pytest.raises(ValueError, match="three-letter ISO 4217 code"):
        _validate_field_change(
            labels.fixtures[0].records[0], "currency", {"status": "read", "value": "usd"}
        )


@pytest.mark.parametrize("field_path", [("fields", "total"), ("line_items", "filters", "quantity")])
def test_label_requires_distinct_canonical_ambiguity_candidates(labels, field_path):
    record = labels.fixtures[0].records[0]
    payload = record.model_dump()
    fields = payload
    for part in field_path[:-1]:
        fields = fields[part]
    ambiguous = {"status": "read", "allow_null": True, "raw_text": "10"}
    fields[field_path[-1]] = {**ambiguous, "ambiguity_candidates": ("10.0", "10.00")}
    with pytest.raises(ValueError, match="distinct after canonicalisation"):
        type(record).model_validate(payload)
    fields[field_path[-1]] = {**ambiguous, "ambiguity_candidates": ("10.0", "100.00")}
    type(record).model_validate(payload)


def test_only_receipt_labels_allow_payer(labels):
    invoice = next(f.records[0] for f in labels.fixtures if f.fixture_id == "invoice")
    with pytest.raises(ValueError, match="scalar observation"):
        _validate_field_change(invoice, "payer", {"status": "absent", "allow_null": True})


def test_bank_label_requires_explicitly_absent_optional_scalar(labels):
    payload = labels.fixtures[2].records[0].model_dump()
    payload["fields"]["reference"] = {"status": "absent", "allow_null": True}
    type(labels.fixtures[2].records[0]).model_validate(payload)
    del payload["fields"]["reference"]
    with pytest.raises(ValueError, match="scalar observation"):
        type(labels.fixtures[2].records[0]).model_validate(payload)


def _validate_field_change(record, name, field):
    payload = record.model_dump()
    payload["fields"][name] = field
    return type(record).model_validate(payload)


def test_exchangeable_bank_alignment_is_conservative_under_record_id_swap(eligible_bank):
    labels, bank = eligible_bank
    fixture = labels.fixtures[0]
    first, *_, last = bank.extraction.records
    usd, *_, eur = fixture.records
    eur = eur.model_copy(
        update={"fields": {**usd.fields, "currency": FieldLabel(status="read", value="EUR")}}
    )
    labels = labels.model_copy(
        update={"fixtures": (fixture.model_copy(update={"records": (usd, eur)}),)}
    )
    other = first.model_copy(
        update={
            "currency": s.CurrencyObservation(status="read", value="EUR"),
        }
    )
    for usd_id, eur_id in ((first.record_id, last.record_id), (last.record_id, first.record_id)):
        doc = replace_records(
            bank,
            [
                first.model_copy(update={"record_id": usd_id}),
                other.model_copy(update={"record_id": eur_id}),
            ],
        )
        doc = doc.model_copy(
            update={
                "routings": [
                    route.model_copy(update={"route": "review"})
                    if route.record_id == eur_id
                    else route
                    for route in doc.routings
                ]
            }
        )
        report = score(labels, [doc], routing_policy_id="evidence_neutral")
        metric(report, "wrong_accepted", 1, 1)
        metric(report, "safe_automation_coverage", 0, 2)
        for row in report["documents"][0]["records"]:
            assert row["alignment"] == {
                "matching_anchors": 3,
                "weak_singleton": False,
                "tied_alternatives": True,
            }


def test_alignment_reports_weak_singleton(labels, documents):
    receipt = documents[0]
    prediction = receipt.extraction.records[0].model_copy(
        update={
            "merchant": s.TextObservation(status="read", value="Synthetic Other Merchant"),
            "document_date": s.DateObservation(status="absent", value=None),
        }
    )
    report = score(labels, [replace_records(receipt, [prediction]), *documents[1:]])
    row = next(doc for doc in report["documents"] if doc["fixture_id"] == "receipt")["records"][0]
    assert row["alignment"] == {
        "matching_anchors": 0,
        "weak_singleton": True,
        "tied_alternatives": False,
    }


@pytest.mark.parametrize(
    ("relation", "indeterminate", "false"),
    [("payment_of", ["lk-1"], 0), ("other", [], 1)],
)
def test_proposals_touching_exchangeable_predictions_get_no_truth_credit(
    labels, documents, relation, indeterminate, false
):
    bank = documents[2]
    first, second, third = bank.extraction.records
    duplicate = first.model_copy(update={"record_id": third.record_id})
    bank = replace_records(bank, [first, second, duplicate])
    batch = examples.reconciliation_proposed()
    batch = batch.model_copy(
        update={"links": [batch.links[0].model_copy(update={"relation": relation}), batch.links[1]]}
    )
    result = score(labels, [*documents[:2], bank, documents[3]], batch)["reconciliation"]
    assert result["indeterminate_proposed_link_ids"] == indeterminate
    assert result["correct_proposed_links"]["numerator"] == 1
    assert result["false_proposed_links"]["numerator"] == false
    assert result["proposal_recall"]["numerator"] == 1


def test_duplicate_endpoints_cannot_each_claim_the_same_indeterminate_pair(labels, documents):
    original = examples.reconciliation_proposed()
    first = original.links[0]
    refs = [
        ref.model_copy(update={"record_id": f"{ref.record_id}-dup"}) for ref in (first.a, first.b)
    ]
    duplicate_link = first.model_copy(update={"link_id": "lk-dup", "a": refs[0], "b": refs[1]})
    entries = [
        entry.model_copy(
            update={
                "entry_id": f"{entry.entry_id}-dup",
                "source_records": [ref],
                "link_ids": [duplicate_link.link_id],
            }
        )
        for entry in original.entries
        for ref in refs
        if entry.source_records[0].source_id == ref.source_id
        and entry.source_records[0].record_id == ref.record_id.removesuffix("-dup")
    ]
    batch = s.ReconciliationResult.model_validate(
        {
            **original.model_dump(),
            "inputs": [*original.inputs, *refs],
            "links": [duplicate_link, *original.links],
            "entries": [*original.entries, *entries],
        }
    )
    for index, ref in zip((0, 2), refs, strict=True):
        payload = documents[index].model_dump()
        payload["extraction"]["records"].append(
            {**payload["extraction"]["records"][0], "record_id": ref.record_id}
        )
        payload["routings"].append({**payload["routings"][0], "record_id": ref.record_id})
        documents[index] = s.VerifiedDocument.model_validate(payload)

    report = score(labels, documents, batch)
    result = report["reconciliation"]
    for name in ("correct_proposed_links", "false_proposed_links", "indeterminate_proposed_links"):
        assert result[name] == {"numerator": 1, "denominator": 3, "rate": 1 / 3}
    assert result["false_proposed_link_ids"] == ["lk-dup"]
    assert result["indeterminate_proposed_link_ids"] == ["lk-1"]
    assert report["acceptance_invalid_reasons"] == [
        {"code": "indeterminate_proposals", "batch_id": batch.batch_id}
    ]


@pytest.mark.parametrize("authority", ["batch_policy", "document_context"])
def test_eligible_bank_currency_requires_correct_scoped_assumption(labels, documents, authority):
    bank = documents[2]
    expected = {"value": "USD", "authority": authority, "policy_id": "frozen-currency"}
    fixture = labels.fixtures[2].model_dump()
    for row in fixture["records"]:
        row.update(eligible=True, ineligibility_reason=None, currency_assumption=expected)
    labelled_bank = FixtureLabel.model_validate(fixture)
    labels = LabelSet(dataset_version="bank-context-currency", fixtures=(labelled_bank,))
    assumptions = [
        s.AppliedAssumption(
            kind="currency",
            **expected,
            fields=[f"records/{record.record_id}/currency"],
            explanation="Synthetic fixture currency scope",
        )
        for record in bank.extraction.records
    ]
    statement = bank.extraction.statement
    if authority == "document_context":
        statement = statement.model_copy(
            update={"currency": s.CurrencyObservation(status="read", value="USD")}
        )
    bank = bank.model_copy(
        update={
            "extraction": bank.extraction.model_copy(update={"statement": statement}),
            "assumptions": assumptions,
            "routings": [r.model_copy(update={"route": "clean"}) for r in bank.routings],
        }
    )
    result = score(labels, [bank])
    metric(result, "safe_automation_coverage", 3, 3)
    metric(result, "required_field_correctness", 12, 12)
    metric(result, "currency_assumption_correctness", 3, 3)
    assert bank.extraction.records[0].currency.status == "absent"

    for changes in ({"value": "EUR"}, {"fields": []}, {"policy_id": "unknown-policy"}):
        wrong = [assumptions[0].model_copy(update=changes), *assumptions[1:]]
        result = score(labels, [bank.model_copy(update={"assumptions": wrong})])
        metric(result, "wrong_accepted", 1, 3)
        metric(result, "currency_assumption_correctness", 2, 3)

    conflicting_header = statement.model_copy(
        update={"currency": s.CurrencyObservation(status="read", value="EUR")}
    )
    result = score(
        labels,
        [
            bank.model_copy(
                update={
                    "extraction": bank.extraction.model_copy(
                        update={"statement": conflicting_header}
                    )
                }
            )
        ],
    )
    metric(result, "wrong_accepted", 3, 3)
    metric(result, "currency_assumption_correctness", 0, 3)

    for value in (statement.currency.value, "EUR"):
        verdict = s.FieldVerdict(
            support="unsupported",
            resolution=s.Resolution(origin="observed", value=value),
        )
        verified = bank.model_copy(
            update={"field_verdicts": {**bank.field_verdicts, "statement/currency": verdict}}
        )
        result = score(labels, [verified])
        matches = value == statement.currency.value
        metric(result, "wrong_accepted", 0 if matches else 3, 3)
        metric(result, "currency_assumption_correctness", 3 if matches else 0, 3)


def test_report_lists_defined_metrics_pending_automation():
    report = score(LabelSet(dataset_version="empty", fixtures=()), [])
    assert {
        "document_level_paired_outcomes",
        "stratum_breakdowns",
        "evidence_text_availability",
        "unexpected_derivations",
        "post_review_scoring",
        "statement_context",
        "item_and_adjustment_completeness",
        "additional_amounts",
        "failure_taxonomy",
    } <= report["unavailable_metrics"].keys()


def test_labelled_items_require_all_scalar_observations(labels):
    payload = labels.fixtures[0].records[0].model_dump()
    del payload["line_items"]["filters"]["quantity"]
    with pytest.raises(ValueError, match="filters.*scalar observation"):
        type(labels.fixtures[0].records[0]).model_validate(payload)
