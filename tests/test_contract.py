"""Contract tests for intake_engine.schema (v0.1 draft). All data is synthetic."""

import json
import re
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import jsonschema
import pytest
from pydantic import ValidationError

from intake_engine import schema as s
from intake_engine.cli import main as cli_main
from tests import contract_examples as ex

ROOT = Path(__file__).resolve().parent.parent
CONTRACT_DIR = ROOT / "contracts" / "v0.1"
EXAMPLES = ex.all_examples()


# --- examples: round trip, independent schema validation, drift ------------- #


@pytest.mark.parametrize("name", sorted(EXAMPLES))
def test_example_round_trips_through_json(name):
    kind, model = EXAMPLES[name]
    again = s.TOP_LEVEL_MODELS[kind].model_validate_json(model.model_dump_json())
    assert again == model
    assert s.canonical_json(again) == s.canonical_json(model)


@pytest.mark.parametrize("name", sorted(EXAMPLES))
def test_example_validates_against_exported_json_schema(name):
    kind, model = EXAMPLES[name]
    schema = s.export_json_schemas()[kind]
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.Draft202012Validator(schema).validate(model.model_dump(mode="json"))


@pytest.mark.parametrize("kind", sorted(s.TOP_LEVEL_MODELS))
def test_checked_in_schema_matches_code(kind):
    on_disk = json.loads((CONTRACT_DIR / "schema" / f"{kind}.schema.json").read_text())
    assert on_disk == s.export_json_schemas()[kind], "run scripts/export_contracts.py"


@pytest.mark.parametrize("name", sorted(EXAMPLES))
def test_checked_in_example_matches_builder(name):
    _, model = EXAMPLES[name]
    on_disk = json.loads((CONTRACT_DIR / "examples" / f"{name}.json").read_text())
    assert on_disk == model.model_dump(mode="json"), "run scripts/export_contracts.py"


def test_every_contract_kind_has_an_example():
    assert {kind for kind, _ in EXAMPLES.values()} == set(s.TOP_LEVEL_MODELS)


def test_canonical_json_is_strict_json():
    for name in EXAMPLES:
        json.loads(s.canonical_json(EXAMPLES[name][1]), parse_constant=pytest.fail)


def test_canonical_json_is_sorted_and_hash_is_stable():
    model = ex.receipt_extraction()
    text = s.canonical_json(model).decode()
    assert json.dumps(json.loads(text), sort_keys=True, separators=(",", ":")) == text
    assert s.canonical_sha256(model) == s.canonical_sha256(ex.receipt_extraction())
    assert re.fullmatch(r"[0-9a-f]{64}", s.canonical_sha256(model))


# --- money ------------------------------------------------------------------ #


def test_money_is_decimal_from_string_and_serialises_as_string():
    obs = s.AmountObservation(value="35.870", status="read")
    assert obs.value == Decimal("35.870")
    assert json.loads(obs.model_dump_json())["value"] == "35.870"


@pytest.mark.parametrize("bad", [35.87, 35, True, "1e2", "35,87", " 35.87", "$35.87", "NaN", ""])
def test_money_rejects_everything_but_plain_decimal_strings(bad):
    with pytest.raises(ValidationError):
        s.AmountObservation(value=bad, status="read")


def test_negative_amounts_are_allowed():
    assert s.AmountObservation(value="-35.87", status="read").value == Decimal("-35.87")


# --- observations ----------------------------------------------------------- #


def test_read_needs_a_value():
    with pytest.raises(ValidationError):
        s.TextObservation(value=None, status="read")


@pytest.mark.parametrize("status", ["unreadable", "absent", "unknown"])
def test_only_read_may_carry_a_value(status):
    with pytest.raises(ValidationError):
        s.AmountObservation(value="1.00", status=status)
    assert s.AmountObservation(value=None, status=status).value is None


@pytest.mark.parametrize("bad", [0, 1.5, 20260314, "2026-3-14", "14/03/2026", "20260314"])
def test_dates_are_iso_strings_never_numbers(bad):
    with pytest.raises(ValidationError):
        s.DateObservation(value=bad, status="read")
    assert s.DateObservation(value="2026-03-14", status="read").value.isoformat() == "2026-03-14"


def test_one_encoding_for_not_known_payment_method_and_state():
    for cls in (s.PaymentMethodObservation, s.PaymentStateObservation):
        with pytest.raises(ValidationError):
            cls(value="unknown", status="read")
        assert cls(value=None, status="unknown").value is None
    assert s.PaymentMethodObservation(value="split", status="read").value == "split"


def test_failed_or_ambiguous_normalization_cannot_carry_a_value():
    for outcome in ("ambiguous", "failed"):
        with pytest.raises(ValidationError):
            s.AmountObservation(
                value="35.00",
                status="read",
                raw_text="35.??",
                normalization=s.Normalization(outcome=outcome),
            )
    partial = s.AmountObservation(value=None, status="unreadable", raw_text="35.??")
    assert partial.raw_text == "35.??"


def test_card_numbers_account_numbers_and_currency_are_constrained():
    for bad in ("4111111111111234", "44", "4417 "):
        with pytest.raises(ValidationError):
            s.CardLast4Observation(value=bad, status="read")
    with pytest.raises(ValidationError):
        s.MaskedAccountObservation(value="000123456789", status="read")
    with pytest.raises(ValidationError):
        s.MaskedAccountObservation(value=None, status="unreadable", raw_text="Acct 000123456789")
    for bad in ("US DOLLARS (support=anchored)", "usd", "$"):
        with pytest.raises(ValidationError):
            s.CurrencyObservation(value=bad, status="read")
    symbol = s.CurrencyObservation(
        value=None,
        status="read",
        raw_text="$",
        normalization=s.Normalization(outcome="ambiguous", candidates=["USD", "CAD"]),
    )
    assert symbol.value is None


def test_text_that_was_read_but_cannot_be_normalised_keeps_raw_text_and_no_value():
    obs = s.DateObservation(
        value=None,
        status="read",
        raw_text="03/04/2026",
        normalization=s.Normalization(outcome="ambiguous", candidates=["2026-03-04", "2026-04-03"]),
    )
    assert obs.value is None
    with pytest.raises(ValidationError):
        s.DateObservation(
            value=None, status="read", normalization=s.Normalization(outcome="ambiguous")
        )


@pytest.mark.parametrize("extra", ["support", "confidence", "check", "route"])
def test_adapter_cannot_attach_support_confidence_checks_or_routing(extra):
    payload = {"value": "x", "status": "read", extra: "anchored"}
    with pytest.raises(ValidationError):
        s.TextObservation.model_validate(payload)
    record = ex.receipt_extraction().records[0].model_dump(mode="json")
    record[extra] = "clean"
    with pytest.raises(ValidationError):
        s.ReceiptRecord.model_validate(record)


def test_models_are_immutable():
    obs = s.TextObservation(value="x", status="read")
    with pytest.raises(ValidationError):
        obs.value = "y"


# --- source and evidence ---------------------------------------------------- #


def test_timestamps_must_be_timezone_aware():
    payload = ex.receipt_source().model_dump()
    payload["received_at"] = datetime(2026, 4, 2, 9, 0, 0)
    with pytest.raises(ValidationError):
        s.SourceDocument.model_validate(payload)


def test_derived_representation_must_name_its_parent_and_transforms():
    deskew = [s.Transform(op="deskew")]
    for kwargs in (
        {},
        {"derived_from": "p1"},
        {"transforms": deskew},
        {"derived_from": "x", "transforms": deskew},
    ):
        with pytest.raises(ValidationError):
            s.PageRepresentation(
                representation_id="x", page=1, kind="image", origin="derived", **kwargs
            )


def test_representation_graph_must_be_parent_first_on_the_same_existing_page():
    base = ex.receipt_source().model_dump(mode="json")
    dangling = json.loads(json.dumps(base))
    dangling["representations"][1]["derived_from"] = "nowhere"
    child_first = json.loads(json.dumps(base))
    child_first["representations"].reverse()
    other_page = json.loads(json.dumps(base))
    other_page["page_count"] = 2
    other_page["representations"][1]["page"] = 2
    beyond = json.loads(json.dumps(base))
    beyond["representations"][0]["page"] = 99
    for payload in (dangling, child_first, other_page, beyond):
        with pytest.raises(ValidationError):
            s.SourceDocument.model_validate(payload)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_geometry_and_scores_must_be_finite(bad):
    with pytest.raises(ValidationError):
        s.BBox(x0=bad, y0=0, x1=1, y1=1)
    with pytest.raises(ValidationError):
        s.ImageRegion(
            evidence_id="q",
            page=1,
            producer=s.Producer(kind="vlm", name="m"),
            reported_text="x",
            engine_confidence=bad,
        )


def test_model_reported_quote_needs_no_geometry_but_needs_something():
    vlm = s.Producer(kind="vlm", name="m")
    quote = s.ImageRegion(evidence_id="q1", page=1, producer=vlm, reported_text="TOTAL 11.00")
    assert quote.region is None
    with pytest.raises(ValidationError):
        s.ImageRegion(evidence_id="q2", page=1, producer=vlm)


def test_evidence_union_is_discriminated_by_kind():
    bundle = ex.bank_evidence()
    assert {item.kind for item in bundle.items} == {"table_cell"}
    payload = bundle.model_dump(mode="json")
    payload["items"][0]["kind"] = "hologram"
    with pytest.raises(ValidationError):
        s.EvidenceBundle.model_validate(payload)


def test_duplicate_evidence_ids_are_rejected():
    payload = ex.receipt_evidence().model_dump(mode="json")
    payload["items"][1]["evidence_id"] = payload["items"][0]["evidence_id"]
    with pytest.raises(ValidationError):
        s.EvidenceBundle.model_validate(payload)


# --- extraction ------------------------------------------------------------- #


def test_failed_source_is_a_valid_typed_result():
    failed = ex.failed_extraction()
    assert failed.records == [] and failed.errors[0].code == "invalid_input"


def test_record_ids_are_unique_within_a_result():
    payload = ex.bank_extraction().model_dump(mode="json")
    payload["records"][1]["record_id"] = payload["records"][0]["record_id"]
    with pytest.raises(ValidationError):
        s.ExtractionResult.model_validate(payload)


@pytest.mark.parametrize("field", ["total", "subtotal", "tendered", "document_ref", "payer"])
def test_every_observation_field_must_be_stated_and_absent_has_one_encoding(field):
    payload = ex.receipt_extraction().records[0].model_dump(mode="json")
    missing = {k: v for k, v in payload.items() if k != field}
    with pytest.raises(ValidationError):
        s.ReceiptRecord.model_validate(missing)
    as_null = {**payload, field: None}
    with pytest.raises(ValidationError):
        s.ReceiptRecord.model_validate(as_null)


def test_line_level_tax_and_discount_have_one_home():
    assert "tax" not in s.LineItem.model_fields and "discount" not in s.LineItem.model_fields
    payload = ex.invoice_extraction().records[0].model_dump(mode="json")
    payload["adjustments"][0].update({"scope": "line", "line_ids": ["l1"]})
    assert s.InvoiceRecord.model_validate(payload).adjustments[0].line_ids == ["l1"]
    payload["adjustments"][0]["line_ids"] = ["l9"]
    with pytest.raises(ValidationError):
        s.InvoiceRecord.model_validate(payload)


def test_extra_printed_amounts_are_preserved_with_their_own_currency():
    payload = ex.receipt_extraction().records[0].model_dump(mode="json")
    absent = {"value": None, "status": "absent"}
    payload["additional_amounts"] = [
        {
            "amount_id": "x1",
            "role": "charged_in_other_currency",
            "label": {"value": "Charged to card", "status": "read"},
            "amount": {"value": "46.12", "status": "read"},
            "currency": {"value": "EUR", "status": "read"},
        },
        {
            "amount_id": "x2",
            "role": "total_before_tip",
            "label": absent,
            "amount": {"value": "22.00", "status": "read"},
            "currency": absent,
        },
    ]
    record = s.ReceiptRecord.model_validate(payload)
    paths = dict(s.iter_record_observations(record))
    assert paths["additional_amounts/x1/currency"].value == "EUR"
    assert re.fullmatch(s.FIELD_PATH_PATTERN, "records/r1/additional_amounts/x2/amount")


def test_document_with_no_records_and_no_errors_is_valid():
    payload = ex.failed_extraction().model_dump(mode="json")
    payload["errors"] = []
    assert s.ExtractionResult.model_validate(payload).records == []


def test_run_records_which_evidence_the_extractor_was_given():
    assert ex.receipt_extraction().run.evidence_bundle_ids == ["ocr-run-01"]
    assert ex.invoice_extraction().run.evidence_bundle_ids == []


def test_replay_run_must_name_the_original_run():
    payload = ex.receipt_extraction().run.model_dump(mode="json")
    payload["replay_of"] = None
    with pytest.raises(ValidationError):
        s.RunMeta.model_validate(payload)


def test_field_paths_cover_every_observation_and_match_the_grammar():
    paths = dict(s.iter_observations(ex.receipt_extraction()))
    assert "records/r1/total" in paths
    assert "records/r1/line_items/l2/amount" in paths
    assert "records/r1/adjustments/a1/amount" in paths
    assert paths["records/r1/total"].status == "unreadable"
    bank_paths = [p for p, _ in s.iter_observations(ex.bank_extraction())]
    assert "statement/account_id" in bank_paths and "records/b3/amount" in bank_paths
    pattern = re.compile(s.FIELD_PATH_PATTERN)
    assert all(pattern.fullmatch(p) for p in [*paths, *bank_paths])


# --- verification ----------------------------------------------------------- #


def test_original_observation_survives_derivation_and_correction():
    derived = ex.receipt_verified()
    assert derived.extraction == ex.receipt_extraction()
    assert derived.extraction.records[0].total.status == "unreadable"
    assert derived.field_verdicts["records/r1/total"].resolution.origin == "derived"
    corrected = ex.invoice_verified(corrected=True)
    assert corrected.extraction == ex.invoice_extraction()
    assert corrected.extraction.records[0].document_date.value is None


@pytest.mark.parametrize(
    "resolution",
    [
        {"value": "1.00", "origin": "derived"},
        {"value": "1.00", "origin": "observed", "formula_id": "f"},
        {"value": "1.00", "origin": "human_corrected"},
        {"value": "1.00", "origin": "observed", "correction_event_id": "ev-1"},
        {"value": "1.00", "origin": "unresolved"},
    ],
)
def test_resolution_origin_must_be_explained(resolution):
    with pytest.raises(ValidationError):
        s.Resolution.model_validate(resolution)


def test_one_record_can_be_routed_under_two_policies_but_once_per_policy():
    document = ex.receipt_verified()
    assert {r.policy_id for r in document.routings} == {"strict_anchor", "evidence_neutral"}
    payload = document.model_dump(mode="json")
    payload["routings"][1]["policy_id"] = "strict_anchor"
    with pytest.raises(ValidationError):
        s.VerifiedDocument.model_validate(payload)


def test_verdicts_checks_and_routings_must_point_at_real_records():
    base = ex.receipt_verified().model_dump(mode="json")
    verdict = base["field_verdicts"]["records/r1/total"]
    for mutate in (
        lambda p: p["field_verdicts"].update({"records/r9/total": verdict}),
        lambda p: p["field_verdicts"].update({"statement/account_id": verdict}),
        lambda p: p["checks"][0].update({"record_id": "r9"}),
        lambda p: p["routings"][0].update({"record_id": "r9"}),
        lambda p: p["field_verdicts"].update({"not a path": verdict}),
        lambda p: p["field_verdicts"].update({"records/r1/items_complete": verdict}),
        lambda p: p["field_verdicts"].update({"records/r1/invented_field": verdict}),
        lambda p: p["field_verdicts"].update({"records/r1/line_items/l9/amount": verdict}),
        lambda p: p["field_verdicts"].update({"records/r1/line_items/l1/invented": verdict}),
        lambda p: p["flags"][0].update({"record_ids": ["r9"]}),
        lambda p: p["checks"][0].update({"tolerance": "-0.05"}),
    ):
        payload = json.loads(json.dumps(base))
        mutate(payload)
        with pytest.raises(ValidationError):
            s.VerifiedDocument.model_validate(payload)


def test_a_human_can_add_a_line_the_extractor_never_stated():
    payload = ex.receipt_verified().model_dump(mode="json")
    payload["field_verdicts"]["records/r1/line_items/l3/amount"] = {
        "support": "not_applicable",
        "resolution": {
            "value": "1.50",
            "origin": "human_corrected",
            "correction_event_id": "ev-9",
        },
    }
    document = s.VerifiedDocument.model_validate(payload)
    assert "records/r1/line_items/l3/amount" in document.field_verdicts
    assert len(document.extraction.records[0].line_items) == 2


# --- reconciliation and review ---------------------------------------------- #


def test_proposed_links_keep_every_record_on_its_own_row():
    result = ex.reconciliation_proposed()
    assert len(result.entries) == len(result.inputs) == 5
    assert all(len(e.source_records) == 1 for e in result.entries)
    assert all(not e.posting_eligible for e in result.entries)


def test_a_proposed_link_cannot_merge_rows():
    payload = ex.reconciliation_confirmed().model_dump(mode="json")
    for status in ("proposed", "ambiguous", "rejected"):
        payload["links"][0]["status"] = status
        with pytest.raises(ValidationError, match="confirmed links"):
            s.ReconciliationResult.model_validate(payload)
    payload["links"][0]["status"] = "confirmed"
    assert s.ReconciliationResult.model_validate(payload) == ex.reconciliation_confirmed()


def test_a_record_cannot_be_dropped_from_the_worksheet():
    payload = ex.reconciliation_proposed().model_dump(mode="json")
    del payload["entries"][-1]
    with pytest.raises(ValidationError, match="missing from the worksheet"):
        s.ReconciliationResult.model_validate(payload)


def test_a_record_cannot_appear_on_two_rows_or_from_nowhere():
    base = ex.reconciliation_proposed().model_dump(mode="json")
    twice = json.loads(json.dumps(base))
    twice["entries"][1]["source_records"].append(twice["entries"][0]["source_records"][0])
    with pytest.raises(ValidationError, match="more than one review entry"):
        s.ReconciliationResult.model_validate(twice)
    stranger = json.loads(json.dumps(base))
    stranger["inputs"].pop()
    with pytest.raises(ValidationError):
        s.ReconciliationResult.model_validate(stranger)


def test_a_link_must_join_two_different_known_records():
    payload = ex.reconciliation_proposed().model_dump(mode="json")
    payload["links"][0]["b"] = payload["links"][0]["a"]
    with pytest.raises(ValidationError):
        s.ReconciliationResult.model_validate(payload)


def test_recordless_sources_stay_visible_and_cannot_also_have_records():
    result = ex.reconciliation_proposed()
    assert result.recordless_sources[0].source_id == "src-corrupt-01"
    payload = result.model_dump(mode="json")
    payload["recordless_sources"][0]["source_id"] = ex.RECEIPT_SOURCE_ID
    with pytest.raises(ValidationError):
        s.ReconciliationResult.model_validate(payload)


def test_an_entry_must_list_exactly_the_links_that_touch_it():
    base = ex.reconciliation_proposed().model_dump(mode="json")
    hidden = json.loads(json.dumps(base))
    hidden["entries"][0]["link_ids"] = []
    misattributed = json.loads(json.dumps(base))
    misattributed["entries"][4]["link_ids"] = ["lk-1"]
    for payload in (hidden, misattributed):
        with pytest.raises(ValidationError, match="exactly the links"):
            s.ReconciliationResult.model_validate(payload)


def test_two_records_have_at_most_one_link_and_competitors_must_be_inputs():
    base = ex.reconciliation_proposed().model_dump(mode="json")
    contradictory = json.loads(json.dumps(base))
    second = json.loads(json.dumps(contradictory["links"][0]))
    second.update({"link_id": "lk-9", "status": "rejected"})
    second["a"], second["b"] = second["b"], second["a"]
    contradictory["links"].append(second)
    with pytest.raises(ValidationError, match="more than one link"):
        s.ReconciliationResult.model_validate(contradictory)
    stranger = json.loads(json.dumps(base))
    stranger["links"][0]["competing"][0]["record"]["record_id"] = "b99"
    with pytest.raises(ValidationError, match="unknown record"):
        s.ReconciliationResult.model_validate(stranger)


@pytest.mark.parametrize(
    "state", [{"review_state": "unreviewed"}, {"review_state": "approved", "route": "exception"}]
)
def test_posting_eligibility_needs_human_approval_and_no_exception(state):
    payload = ex.reconciliation_proposed().entries[0].model_dump(mode="json")
    payload.update({"posting_eligible": True, **state})
    with pytest.raises(ValidationError):
        s.ReviewEntry.model_validate(payload)
    payload.update({"review_state": "approved", "route": "review"})
    assert s.ReviewEntry.model_validate(payload).posting_eligible


def test_review_state_must_account_for_every_record_and_document():
    base = ex.review_state().model_dump(mode="json")
    dropped = json.loads(json.dumps(base))
    dropped["documents"].append(ex.failed_extraction_verified().model_dump(mode="json"))
    dropped["reconciliation"]["recordless_sources"] = []
    emptied = json.loads(json.dumps(base))
    emptied["reconciliation"].update({"inputs": [], "entries": [], "links": []})
    twice = json.loads(json.dumps(base))
    twice["documents"].append(twice["documents"][0])
    no_event = json.loads(json.dumps(base))
    no_event["applied_events"] = no_event["applied_events"][:2]
    for payload in (dropped, emptied, twice, no_event):
        with pytest.raises(ValidationError):
            s.ReviewState.model_validate(payload)


def test_a_human_added_record_is_on_the_worksheet_but_not_in_the_extraction():
    state = ex.review_state()
    added = [r for r in state.reconciliation.inputs if r.origin == "human_added"]
    assert [r.key for r in added] == ["src-bank-01/ev-4/b4"]
    assert state.applied_events[2].ref == added[0]
    bank = next(d for d in state.documents if d.extraction.source_id == "src-bank-01")
    assert [r.record_id for r in bank.extraction.records] == ["b1", "b2", "b3"]


def test_a_confirmed_link_needs_a_human_decision_event():
    payload = ex.review_state().model_dump(mode="json")
    payload["applied_events"] = payload["applied_events"][1:]
    with pytest.raises(ValidationError, match="without a human decision"):
        s.ReviewState.model_validate(payload)
    overturned = ex.review_state().model_dump(mode="json")
    reject = json.loads(json.dumps(overturned["applied_events"][0]))
    reject.update({"event_id": "ev-5", "decision": "reject"})
    overturned["applied_events"].append(reject)
    with pytest.raises(ValidationError, match="without a human decision"):
        s.ReviewState.model_validate(overturned)


def test_evidence_ids_are_namespaced_by_the_run_that_produced_them():
    bundle = ex.receipt_evidence().model_dump(mode="json")
    bundle["items"][0]["evidence_id"] = "l0"
    with pytest.raises(ValidationError, match="must have the form"):
        s.EvidenceBundle.model_validate(bundle)
    extraction = ex.invoice_extraction().model_dump(mode="json")
    extraction["produced_evidence"][0]["evidence_id"] = "ocr-run-01:l0"
    with pytest.raises(ValidationError, match="must have the form"):
        s.ExtractionResult.model_validate(extraction)


def test_extractor_must_say_whether_it_returned_every_record():
    payload = ex.bank_extraction().model_dump(mode="json")
    del payload["records_complete"]
    with pytest.raises(ValidationError):
        s.ExtractionResult.model_validate(payload)
    payload["records_complete"] = "partial"
    assert s.ExtractionResult.model_validate(payload).records_complete == "partial"


def test_applied_assumptions_are_typed_and_leave_the_observation_alone():
    document = ex.bank_verified()
    assert document.assumptions[0].kind == "currency" and document.assumptions[0].value == "USD"
    assert all(r.currency.status == "absent" for r in document.extraction.records)
    payload = document.model_dump(mode="json")
    payload["assumptions"][0]["record_ids"] = ["b9"]
    with pytest.raises(ValidationError):
        s.VerifiedDocument.model_validate(payload)


def test_events_cannot_name_the_same_record_twice():
    payload = ex.review_state().applied_events[0].model_dump(mode="json")
    payload["expected_revisions"][1] = payload["expected_revisions"][0]
    with pytest.raises(ValidationError):
        s.LinkDecisionEvent.model_validate(payload)


def test_review_state_keeps_stale_events_instead_of_applying_them():
    state = ex.review_state()
    assert [e.event_id for e in state.applied_events] == ["ev-1", "ev-2", "ev-4"]
    assert state.rejected_events[0].reason_code == "stale_revision"
    payload = state.model_dump(mode="json")
    payload["applied_events"][1]["event_id"] = "ev-1"
    with pytest.raises(ValidationError):
        s.ReviewState.model_validate(payload)


def test_correction_must_name_the_revision_it_expects():
    payload = ex.review_state().applied_events[1].model_dump(mode="json")
    del payload["expected_revision"]
    with pytest.raises(ValidationError):
        s.CorrectionEvent.model_validate(payload)


# --- command line ----------------------------------------------------------- #


def test_cli_exports_schemas(tmp_path, capsys):
    assert cli_main(["schema", "--out", str(tmp_path)]) == 0
    written = sorted(p.name for p in tmp_path.iterdir())
    assert written == sorted(f"{k}.schema.json" for k in s.TOP_LEVEL_MODELS)


def test_cli_validates_good_and_bad_files(tmp_path, capsys):
    good = CONTRACT_DIR / "examples" / "extraction_result.receipt_unreadable_total.json"
    assert cli_main(["validate", "extraction_result", str(good)]) == 0
    bad = tmp_path / "bad.json"
    payload = json.loads(good.read_text())
    payload["records"][0]["subtotal"]["value"] = 33.25
    bad.write_text(json.dumps(payload))
    assert cli_main(["validate", "extraction_result", str(bad)]) == 1
    assert "subtotal" in capsys.readouterr().err
    assert cli_main(["validate", "extraction_result", str(tmp_path / "missing.json")]) == 2
