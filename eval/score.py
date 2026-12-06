"""Deterministic scoring of one prediction per source for one routing policy."""

import json
from decimal import Decimal
from typing import Literal

from intake_engine.schema import (
    AppliedAssumption,
    Observation,
    ReconciliationResult,
    Resolution,
    ReviewState,
    Route,
    SourceRecord,
    VerifiedDocument,
)

from .alignment import Alignment, align_records, value_matches
from .labels import (
    RECORD_FIELDS,
    FieldLabel,
    LabelSet,
    RecordLabel,
    ValueKind,
    canonical_value,
)
from .metrics import Counts
from .reconciliation import audit_review, score_reconciliation

RoutingPolicy = Literal["strict_anchor", "evidence_neutral"]


def _string_value(value: object) -> str:
    return format(value, "f") if isinstance(value, Decimal) else str(value)


def _field_correct(label: FieldLabel, observation: Observation | None, kind: ValueKind) -> bool:
    if observation is None or label.status != observation.status:
        return False
    if label.value is not None:
        return observation.value is not None and value_matches(
            label.value, _string_value(observation.value), kind
        )
    if observation.value is not None or not label.allow_null:
        return False
    if label.status != "read":
        return True
    if (
        not label.raw_text
        or not observation.raw_text
        or not value_matches(label.raw_text, observation.raw_text, "text")
        or observation.normalization is None
    ):
        return False
    expected_outcome = "ambiguous" if label.ambiguity_candidates else "failed"
    if observation.normalization.outcome != expected_outcome:
        return False
    try:
        candidates = [
            canonical_value(kind, value) for value in observation.normalization.candidates
        ]
    except ValueError:
        return False
    expected = {canonical_value(kind, value) for value in label.ambiguity_candidates}
    return len(candidates) == len(expected) and set(candidates) == expected


def _score_fields(
    counts: Counts,
    label: RecordLabel,
    prediction: SourceRecord | None,
    document: VerifiedDocument | None,
) -> None:
    for name, field in sorted(label.fields.items()):
        kind = RECORD_FIELDS[label.record_type][name]
        observation = getattr(prediction, name, None)
        resolution = _resolution(document, prediction, name) if prediction is not None else None
        correct = _field_correct(field, observation, kind)
        counts.add("field_correctness", correct)
        counts.add(
            "observation_status_accuracy",
            observation is not None and observation.status == field.status,
        )
        if field.value is not None:
            counts.add("observed_value_exactness", correct)
            counts.add(
                "unnecessary_abstentions", observation is not None and observation.value is None
            )
        else:
            counts.add("correct_abstentions", correct)
        if field.status == "unreadable":
            counts.add(
                "false_reads_of_unreadable",
                observation is not None and observation.status == "read",
            )
        if field.derived is not None:
            counts.add(
                "derived_value_correctness",
                resolution is not None
                and resolution.origin == "derived"
                and resolution.formula_id == field.derived.formula_id
                and resolution.value is not None
                and value_matches(field.derived.value, resolution.value, kind),
            )
        if name in label.required_fields:
            counts.add("required_field_correctness", correct)
    if label.currency_assumption is not None:
        counts.add(
            "currency_assumption_correctness",
            prediction is not None and _currency_usable(label, prediction, document),
        )


def _resolution(document: VerifiedDocument, record: SourceRecord, name: str) -> Resolution | None:
    verdict = document.field_verdicts.get(f"records/{record.record_id}/{name}")
    return verdict.resolution if verdict is not None else None


def _currency_assumptions(
    document: VerifiedDocument, record: SourceRecord
) -> list[AppliedAssumption]:
    path = f"records/{record.record_id}/currency"
    return [
        assumption
        for assumption in document.assumptions
        if assumption.kind == "currency"
        and (assumption.fields or assumption.record_ids)
        and (not assumption.fields or path in assumption.fields)
        and (not assumption.record_ids or record.record_id in assumption.record_ids)
    ]


def _currency_usable(label: RecordLabel, record: SourceRecord, document: VerifiedDocument) -> bool:
    assumptions = _currency_assumptions(document, record)
    expected = label.currency_assumption
    if expected is None:
        return not assumptions
    if len(assumptions) != 1 or record.currency.status != "absent":
        return False
    assumption = assumptions[0]
    if (assumption.value, assumption.authority, assumption.policy_id) != (
        expected.value,
        expected.authority,
        expected.policy_id,
    ):
        return False
    resolution = _resolution(document, record, "currency")
    if resolution is not None and (
        resolution.origin not in ("observed", "unresolved") or resolution.value is not None
    ):
        return False
    statement = document.extraction.statement
    if statement is None:
        return False
    statement_verdict = document.field_verdicts.get("statement/currency")
    if (
        statement_verdict is not None
        and statement_verdict.resolution.value != statement.currency.value
    ):
        return False
    if expected.authority == "batch_policy":
        return statement.currency.status == "absent"
    return statement.currency.status == "read" and statement.currency.value == expected.value


def _unsafe_fields(
    label: RecordLabel, prediction: SourceRecord | None, document: VerifiedDocument | None
) -> list[str]:
    if prediction is None:
        return sorted(
            label.required_fields | {name for name, f in label.fields.items() if f.material}
        )
    unsafe = []
    for name, field in sorted(label.fields.items()):
        if name not in label.required_fields and not field.material:
            continue
        kind = RECORD_FIELDS[label.record_type][name]
        resolution = _resolution(document, prediction, name)
        if name == "currency" and (
            label.currency_assumption is not None or _currency_assumptions(document, prediction)
        ):
            if not _currency_usable(label, prediction, document):
                unsafe.append(name)
            continue
        if not _field_correct(field, getattr(prediction, name), kind):
            unsafe.append(name)
            continue
        if resolution is None:
            continue
        if field.status == "absent" and name not in label.required_fields:
            if resolution.value is not None:
                unsafe.append(name)
        elif (
            resolution.origin != "observed"
            or field.value is None
            or resolution.value is None
            or not value_matches(field.value, resolution.value, kind)
        ):
            unsafe.append(name)
    return unsafe


def _alignment_key(
    record: SourceRecord, document: VerifiedDocument, routes: tuple[Route | None, ...]
) -> str:
    observations = []
    for name in sorted(RECORD_FIELDS[record.record_type]):
        obs = getattr(record, name)
        norm = obs.normalization
        resolved = _resolution(document, record, name)
        observations.append(
            (
                obs.status,
                _string_value(obs.value),
                obs.raw_text,
                (norm.outcome, sorted(norm.candidates)) if norm else None,
                (resolved.origin, resolved.value, resolved.formula_id) if resolved else None,
            )
        )
    currency = sorted(
        (a.value, a.authority, a.policy_id) for a in _currency_assumptions(document, record)
    )
    return json.dumps((record.record_type, sorted(record.pages), observations, currency, routes))


def _align_document(
    labels: tuple[RecordLabel, ...], document: VerifiedDocument | None
) -> tuple[dict[str, Alignment], dict[str, set[str]]]:
    if document is None:
        return {}, {}
    all_routes = {(r.policy_id, r.record_id): r.route for r in document.routings}

    def paired_routes(record: SourceRecord) -> tuple[Route | None, ...]:
        return tuple(
            all_routes.get((policy, record.record_id))
            for policy in ("strict_anchor", "evidence_neutral")
        )

    def safety_cost(label: RecordLabel, record: SourceRecord) -> int:
        if not label.eligible or _unsafe_fields(label, record, document):
            return 0
        strict, neutral = paired_routes(record)
        return (len(labels) + 1) * (strict == "clean") + (neutral == "clean")

    return align_records(
        labels,
        document.extraction.records,
        lambda record: _alignment_key(record, document, paired_routes(record)),
        safety_cost,
    )


def score(
    labels: LabelSet,
    documents: list[VerifiedDocument],
    reconciliation: ReconciliationResult | None = None,
    routing_policy_id: RoutingPolicy = "strict_anchor",
    *,
    review_state: ReviewState | None = None,
) -> dict:
    """Score one labelled manifest/run, with JSON-native data and stable ordering."""
    if routing_policy_id not in ("strict_anchor", "evidence_neutral"):
        raise ValueError(f"unknown routing policy: {routing_policy_id}")
    docs = {doc.extraction.source_id: doc for doc in documents}
    if len(docs) != len(documents):
        raise ValueError("score one run per source; score repeats independently")
    counts = Counts()
    assigned: dict[str, tuple[str, str]] = {}
    ambiguous_refs: dict[str, set[tuple[str, str]]] = {}
    document_rows = []
    invalid_reasons = []
    route_versions: set[str] = set()
    all_refs: set[str] = set()

    for fixture in sorted(labels.fixtures, key=lambda fixture: fixture.fixture_id):
        doc = docs.pop(fixture.source_id, None)
        if doc is not None and doc.extraction.content_sha256 != fixture.content_sha256:
            raise ValueError(f"prediction hash differs from manifest for {fixture.fixture_id}")
        predictions = [] if doc is None else doc.extraction.records
        decisions = {
            item.record_id: item
            for item in ([] if doc is None else doc.routings)
            if item.policy_id == routing_policy_id
        }
        route_versions.update(item.policy_version for item in decisions.values())
        completeness = doc.extraction.records_complete if doc is not None else None
        errors = [error.code for error in doc.extraction.errors] if doc is not None else []
        source_decision = decisions.get(None)
        source_route = source_decision.route if source_decision else None
        surfaced = (
            doc is not None
            and not predictions
            and bool(errors)
            and completeness != "complete"
            and source_route == "exception"
        )
        counts.add("missing_sources", doc is None)
        counts.add("surfaced_source_failures", surfaced)
        counts.add("sources_without_complete_record_claim", completeness != "complete")
        counts.add("sources_with_extraction_errors", bool(errors))
        false_source_failure = surfaced and not fixture.expected_source_failure
        if fixture.expected_source_failure:
            counts.add("expected_source_failures_surfaced", surfaced)
        else:
            counts.add("false_source_failures", false_source_failure)
        if doc is None:
            invalid_reasons.append(
                {"code": "missing_source_result", "source_id": fixture.source_id}
            )
        elif not predictions and source_decision is None:
            invalid_reasons.append({"code": "missing_source_route", "source_id": fixture.source_id})

        pairs, ambiguous = _align_document(fixture.records, doc)
        if doc is not None:
            prefix = f"{fixture.source_id}/{doc.extraction.run.run_id}"
            ambiguous_refs.update(
                {
                    f"{prefix}/{record_id}": {
                        (fixture.fixture_id, label_id) for label_id in label_ids
                    }
                    for record_id, label_ids in ambiguous.items()
                }
            )
        matched_ids = {alignment.prediction.record_id for alignment in pairs.values()}
        rows = []
        for label in sorted(fixture.records, key=lambda label: label.record_id):
            alignment = pairs.get(label.record_id)
            prediction = alignment.prediction if alignment is not None else None
            _score_fields(counts, label, prediction, doc)
            unsafe = _unsafe_fields(label, prediction, doc)
            omitted = prediction is None
            counts.add("omitted_records", omitted)
            counts.add("silent_omissions", omitted and not surfaced)
            ref = None
            decision = None
            if prediction is not None:
                ref = f"{fixture.source_id}/{doc.extraction.run.run_id}/{prediction.record_id}"
                all_refs.add(ref)
                assigned[ref] = fixture.fixture_id, label.record_id
                decision = decisions.get(prediction.record_id)
                counts.add("missing_record_routes", decision is None)
                counts.add("extra_records", False)
                if decision is None:
                    invalid_reasons.append({"code": "missing_record_route", "prediction_ref": ref})
            route = decision.route if decision else None
            clean = route == "clean"
            safely_usable = label.eligible and not unsafe
            if clean:
                counts.add("wrong_accepted", not safely_usable)
            if label.eligible:
                counts.add("safe_automation_coverage", clean and safely_usable)
            if route in ("review", "exception"):
                counts.add("extra_share_of_review_records", False)
            if safely_usable and decision is not None:
                counts.add("unnecessary_review", route in ("review", "exception"))
            rows.append(
                {
                    "label_id": label.record_id,
                    "prediction_ref": ref,
                    "alignment": {
                        "matching_anchors": alignment.matching_anchors,
                        "weak_singleton": alignment.weak_singleton,
                        "tied_alternatives": alignment.tied_alternatives,
                    }
                    if alignment is not None
                    else None,
                    "route": route,
                    "wrong_accepted": clean and not safely_usable,
                    "silent_omission": omitted and not surfaced,
                    "safe_clean": clean and safely_usable,
                    "eligible": label.eligible,
                    "unsafe_fields": unsafe,
                }
            )
        extras = _score_extras(
            doc, matched_ids, routing_policy_id, counts, all_refs, route_versions, invalid_reasons
        )
        wrong_source_accept = source_route == "clean" and (
            fixture.expected_source_failure
            or bool(errors)
            or completeness != "complete"
            or len(pairs) != len(fixture.records)
            or bool(extras)
        )
        if source_route == "clean":
            counts.add("wrong_accepted_sources", wrong_source_accept)
        if wrong_source_accept:
            invalid_reasons.append({"code": "unsafe_clean_source", "source_id": fixture.source_id})
        document_rows.append(
            {
                "fixture_id": fixture.fixture_id,
                "source_id": fixture.source_id,
                "document_group": fixture.document_group,
                "origin": fixture.origin,
                "split": fixture.split,
                "source_failure_surfaced": surfaced,
                "false_source_failure": false_source_failure,
                "source_returned": doc is not None,
                "source_route": source_route,
                "records_complete": completeness,
                "extraction_errors": sorted(errors),
                "wrong_accepted_source": wrong_source_accept,
                "records": rows,
                "extras": extras,
            }
        )

    unexpected_sources = {}
    for source_id, doc in sorted(docs.items()):
        invalid_reasons.append({"code": "unexpected_source_result", "source_id": source_id})
        if any(
            route.record_id is None
            and route.policy_id == routing_policy_id
            and route.route == "clean"
            for route in doc.routings
        ):
            counts.add("wrong_accepted_sources", True)
            invalid_reasons.append({"code": "unsafe_clean_source", "source_id": source_id})
        unexpected_sources[source_id] = _score_extras(
            doc, set(), routing_policy_id, counts, all_refs, route_versions, invalid_reasons
        )
    counts.add_total(
        "extra_records_per_source", counts.numerators["extra_records"], len(labels.fixtures)
    )
    if len(route_versions) > 1:
        invalid_reasons.append(
            {"code": "mixed_routing_policy_versions", "versions": sorted(route_versions)}
        )
    batch = score_reconciliation(
        labels, reconciliation, assigned, ambiguous_refs, all_refs, documents
    )
    for code, audit_keys in (
        ("d009_system_confirmation", ("system_confirmed_link_ids",)),
        ("d009_worksheet_suppression", ("missing_worksheet_records", "unsupported_groupings")),
        ("d018_one_to_one_scope", ("oversized_worksheet_entry_ids", "oversized_link_components")),
        ("indeterminate_proposals", ("indeterminate_proposed_link_ids",)),
        (
            "invalid_reconciliation_accounting",
            (
                "missing_recordless_sources",
                "unexpected_recordless_sources",
                "incorrect_recordless_sources",
                "missing_input_records",
                "unexpected_input_records",
                "unexpected_worksheet_records",
                "duplicated_worksheet_records",
            ),
        ),
    ):
        if any(batch.get(key) for key in audit_keys):
            invalid_reasons.append({"code": code, "batch_id": batch["batch_id"]})
    return {
        "protocol_version": labels.schema_version,
        "dataset_version": labels.dataset_version,
        "routing_policy_id": routing_policy_id,
        "routing_policy_version": next(iter(route_versions)) if len(route_versions) == 1 else None,
        "acceptance_invalid_reasons": invalid_reasons,
        "metrics": counts.report(),
        "documents": document_rows,
        "unexpected_sources": unexpected_sources,
        "reconciliation": batch,
        "post_review_reconciliation_audit": audit_review(review_state)
        if review_state is not None
        else {"unavailable": "No ReviewState was supplied."},
        "unavailable_metrics": {
            "document_level_paired_outcomes": "Requires a paired multi-arm report.",
            "stratum_breakdowns": "Requires a frozen stratum manifest and aggregation.",
            "line_items_and_adjustments": "Repeated-field alignment and scoring are pending.",
            "item_and_adjustment_completeness": "List completeness is not scored.",
            "additional_amounts": "Secondary roles, values and currencies need child alignment.",
            "statement_context": "Only the currency needed for a labelled assumption is checked.",
            "unexpected_derivations": "Requires a closed-world derivation and rule audit.",
            "post_review_scoring": "Only the structural ReviewState audit is implemented.",
            "evidence_text_availability": "Requires the complete evidence index.",
            "failure_taxonomy": "Failure layers need independent adjudication.",
            "semantic_structure_and_attribution": "Contextual materiality needs adjudication.",
            "unsupported_assertions": "Unlabelled or unsupported assertions need audit.",
            "evidence_reference_existence": "Evidence bundles are outside the scorer inputs.",
            "evidence_text_compatibility": "The scorer lacks the complete evidence index.",
            "evidence_visual_audit": "Requires independent inspection of the original page.",
            "derived_lineage_validity": "Needs a rule, current inputs and evidence audit.",
            "check_availability_and_correctness": "Independent expected checks are not scored.",
            "contradictions_and_false_alarms": "Independent check and flag audit is pending.",
            "flags_per_record": "Flag burden and actionability are not scored.",
            "operational_and_workflow": "Requires live-run telemetry or human study observations.",
        },
    }


def _score_extras(
    document: VerifiedDocument | None,
    matched_ids: set[str],
    routing_policy_id: RoutingPolicy,
    counts: Counts,
    all_refs: set[str],
    route_versions: set[str],
    invalid_reasons: list[dict],
) -> list[dict]:
    if document is None:
        return []
    extraction = document.extraction
    decisions = {
        item.record_id: item for item in document.routings if item.policy_id == routing_policy_id
    }
    route_versions.update(item.policy_version for item in decisions.values())
    rows = []
    for prediction in sorted(extraction.records, key=lambda record: record.record_id):
        if prediction.record_id in matched_ids:
            continue
        ref = f"{extraction.source_id}/{extraction.run.run_id}/{prediction.record_id}"
        all_refs.add(ref)
        decision = decisions.get(prediction.record_id)
        route = decision.route if decision else None
        counts.add("missing_record_routes", decision is None)
        counts.add("extra_records", True)
        if decision is None:
            invalid_reasons.append({"code": "missing_record_route", "prediction_ref": ref})
        if route in ("review", "exception"):
            counts.add("extra_share_of_review_records", True)
        if route == "clean":
            counts.add("wrong_accepted", True)
        rows.append({"prediction_ref": ref, "route": route, "wrong_accepted": route == "clean"})
    return rows
