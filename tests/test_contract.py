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


def test_derived_representation_must_name_its_parent():
    with pytest.raises(ValidationError):
        s.PageRepresentation(representation_id="x", page=1, kind="image", origin="derived")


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


def test_required_fields_must_be_stated_even_when_not_read():
    payload = ex.receipt_extraction().records[0].model_dump(mode="json")
    del payload["total"]
    with pytest.raises(ValidationError):
        s.ReceiptRecord.model_validate(payload)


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
    ):
        payload = json.loads(json.dumps(base))
        mutate(payload)
        with pytest.raises(ValidationError):
            s.VerifiedDocument.model_validate(payload)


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


def test_failed_sources_stay_visible_in_the_batch():
    assert ex.reconciliation_proposed().failed_sources[0].source_id == "src-corrupt-01"


def test_review_state_keeps_stale_events_instead_of_applying_them():
    state = ex.review_state()
    assert [e.event_id for e in state.applied_events] == ["ev-1", "ev-2"]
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
