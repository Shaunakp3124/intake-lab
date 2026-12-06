"""Routing policies for G1 (eval/protocol.md, "Routing policy specification for G1").

``route`` reads a verified document (verdicts, checks, flags, assumptions) and
returns one decision per record, or one document-level decision when the source
returned no records. It never changes the verified document and reads no
free-text field.

The two policies share every condition. ``strict_anchor`` adds one: required
facts, the operands of passing checks and the evidence behind the
evidence-based checks must be independently grounded.
"""

from __future__ import annotations

from typing import Any

from intake_engine import schema as s
from intake_engine.verify import (
    ALTERNATIVE_CHECKS,
    ARITHMETIC_CHECKS,
    CHK_CURRENCY,
    CHK_DATE_IN_PERIOD,
    CHK_RECORDLESS_SCAN,
    FLAG_GROUNDING_GAP_PREFIX,
    SUP_DATE_PERIOD,
    SUP_DATE_YEARLESS,
    currency_assumptions_for,
    required_fields,
)

POLICY_STRICT = "strict_anchor"
POLICY_NEUTRAL = "evidence_neutral"
POLICIES = (POLICY_STRICT, POLICY_NEUTRAL)
POLICY_VERSION = "0.2.0"

# Reason codes (RoutingDecision.reasons). Flag codes are also used as reasons.
RSN_CHECK_FAILED = "CHECK_FAILED"  # CHECK_FAILED:<check_id>
RSN_CHECK_UNVERIFIABLE = "CHECK_UNVERIFIABLE"  # CHECK_UNVERIFIABLE:<check_id>
RSN_REQUIRED_UNRESOLVED = "REQUIRED_UNRESOLVED"  # REQUIRED_UNRESOLVED:<field>
RSN_REQUIRED_UNSUPPORTED = "REQUIRED_UNSUPPORTED"  # REQUIRED_UNSUPPORTED:<field>
RSN_DERIVED = "DERIVED"  # DERIVED:<field>
RSN_NO_ARITHMETIC = "NO_ARITHMETIC_OR_ALTERNATIVE_CHECK"
RSN_NOT_ANCHORED = "NOT_ANCHORED"  # NOT_ANCHORED:<field path>, strict only
RSN_YEAR_NOT_GROUNDED = "YEAR_NOT_GROUNDED"  # YEAR_NOT_GROUNDED:<field path>, strict only
RSN_EXTRACTION_FAILED = "EXTRACTION_FAILED"
RSN_RECORDS_INCOMPLETE = "RECORDS_INCOMPLETE"


class _Reasons:
    def __init__(self) -> None:
        self.exception: list[str] = []
        self.review: list[str] = []

    def decision(self, record_id: str | None, policy_id: str) -> s.RoutingDecision:
        exception = list(dict.fromkeys(self.exception))
        review = [r for r in dict.fromkeys(self.review) if r not in exception]
        route = "exception" if exception else "review" if review else "clean"
        return s.RoutingDecision(
            record_id=record_id,
            policy_id=policy_id,
            policy_version=POLICY_VERSION,
            route=route,
            reasons=[*exception, *review],
        )


def _applies(record_ids: list[str] | None, record_id: str | None) -> bool:
    """A record-less flag or check covers the whole document."""
    return not record_ids or record_id in record_ids


def _flags(doc: s.VerifiedDocument, record_id: str | None, strict: bool, out: _Reasons) -> None:
    for flag in doc.flags:
        if not _applies(flag.record_ids, record_id):
            continue
        if flag.code.startswith(FLAG_GROUNDING_GAP_PREFIX):
            if strict:
                out.review.append(flag.code)
        elif flag.severity == "blocking":
            out.exception.append(flag.code)
        elif flag.severity == "review":
            out.review.append(flag.code)


def _checks(doc: s.VerifiedDocument, record_id: str | None) -> list[s.CheckResult]:
    return [c for c in doc.checks if c.record_id is None or c.record_id == record_id]


def _check_reasons(checks: list[s.CheckResult], out: _Reasons) -> None:
    for check in checks:
        if check.status == "fail":
            out.exception.append(f"{RSN_CHECK_FAILED}:{check.check_id}")
        elif check.status == "unverifiable":
            out.review.append(f"{RSN_CHECK_UNVERIFIABLE}:{check.check_id}")


def _not_anchored(verdict: s.FieldVerdict | None) -> bool:
    return (
        verdict is not None
        and verdict.resolution.origin == "observed"
        and verdict.resolution.value is not None
        and verdict.support != "anchored"
    )


def _record_decision(doc: s.VerifiedDocument, record: Any, policy_id: str) -> s.RoutingDecision:
    strict = policy_id == POLICY_STRICT
    rid = record.record_id
    out = _Reasons()
    _flags(doc, rid, strict, out)
    checks = _checks(doc, rid)
    _check_reasons(checks, out)
    status = {c.check_id: c.status for c in checks if c.record_id == rid}

    for name in required_fields(record):
        path = f"records/{rid}/{name}"
        verdict = doc.field_verdicts.get(path)
        if verdict is None:
            out.exception.append(f"{RSN_REQUIRED_UNRESOLVED}:{name}")
            continue
        resolution = verdict.resolution
        if resolution.origin == "derived":
            out.review.append(f"{RSN_DERIVED}:{name}")
        elif resolution.value is None:
            # A currency filled by the statement header or the declared batch
            # currency (any record type); the verifier passes CURRENCY only then.
            assumed = (
                name == "currency"
                and status.get(CHK_CURRENCY) == "pass"
                and len(currency_assumptions_for(doc.assumptions, rid)) == 1
            )
            if not assumed:
                out.exception.append(f"{RSN_REQUIRED_UNRESOLVED}:{name}")
        elif verdict.support == "unsupported":
            out.review.append(f"{RSN_REQUIRED_UNSUPPORTED}:{name}")
        if strict and _not_anchored(verdict):
            out.review.append(f"{RSN_NOT_ANCHORED}:{path}")
        if (
            strict
            and verdict.support_rule_id in (SUP_DATE_YEARLESS, SUP_DATE_PERIOD)
            and status.get(CHK_DATE_IN_PERIOD) != "pass"
        ):
            out.review.append(f"{RSN_YEAR_NOT_GROUNDED}:{path}")

    arithmetic = ARITHMETIC_CHECKS[record.record_type]
    alternative = ALTERNATIVE_CHECKS[record.record_type]
    covered = any(status.get(c) == "pass" for c in arithmetic) or (
        alternative is not None and status.get(alternative) == "pass"
    )
    if not covered:
        out.review.append(RSN_NO_ARITHMETIC)

    if strict:
        for check in checks:
            if check.status != "pass":
                continue
            for path in check.inputs:
                if _not_anchored(doc.field_verdicts.get(path)):
                    out.review.append(f"{RSN_NOT_ANCHORED}:{path}")
    return out.decision(rid, policy_id)


def _document_decision(doc: s.VerifiedDocument, policy_id: str) -> s.RoutingDecision:
    strict = policy_id == POLICY_STRICT
    extraction = doc.extraction
    out = _Reasons()
    if extraction.errors:
        out.exception.append(RSN_EXTRACTION_FAILED)
    if extraction.records_complete != "complete":
        out.exception.append(RSN_RECORDS_INCOMPLETE)
    _flags(doc, None, strict, out)
    checks = _checks(doc, None)
    _check_reasons(checks, out)
    if not any(c.status == "pass" for c in checks):
        out.review.append(f"{RSN_CHECK_UNVERIFIABLE}:{CHK_RECORDLESS_SCAN}")
    return out.decision(None, policy_id)


def route(verified_without_routing: s.VerifiedDocument, policy_id: str) -> list[s.RoutingDecision]:
    """Decisions under one policy. Existing routings on the input are ignored."""
    if policy_id not in POLICIES:
        raise ValueError(f"unknown routing policy: {policy_id}")
    records = verified_without_routing.extraction.records
    if not records:
        return [_document_decision(verified_without_routing, policy_id)]
    return [_record_decision(verified_without_routing, r, policy_id) for r in records]
