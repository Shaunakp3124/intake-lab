"""Audit system reconciliation and the separate, human-reviewed worksheet."""

from collections import Counter, defaultdict

from intake_engine.schema import (
    AddRecordEvent,
    LinkDecisionEvent,
    ReconciliationResult,
    RecordlessSource,
    ReviewState,
    VerifiedDocument,
)

from .labels import LabelSet
from .metrics import ratio


def _components(members: set[str], edges: list[tuple[str, str]]) -> set[frozenset[str]]:
    groups = {member: frozenset({member}) for member in members}
    for a, b in edges:
        merged = groups[a] | groups[b]
        for member in merged:
            groups[member] = merged
    return set(groups.values())


def _worksheet_audit(
    result: ReconciliationResult, expected_refs: set[str], authorized_confirmations: set[str]
) -> dict:
    confirmed = {
        link.link_id: link for link in result.links if link.link_id in authorized_confirmations
    }
    memberships: Counter[str] = Counter()
    unsupported = []
    oversized_entries = []
    for entry in sorted(result.entries, key=lambda entry: entry.entry_id):
        keys = [ref.key for ref in entry.source_records]
        members = set(keys)
        memberships.update(keys)
        if len(members) > 2:
            oversized_entries.append(entry.entry_id)
        expected_members = members & expected_refs
        edges = [
            (link.a.key, link.b.key)
            for link_id in entry.link_ids
            if (link := confirmed.get(link_id)) is not None and link.pair <= expected_members
        ]
        suppressed = len(_components(expected_members, edges)) - 1
        if suppressed > 0:
            unsupported.append({"entry_id": entry.entry_id, "count": suppressed})
    missing = sorted(expected_refs - memberships.keys())
    active_edges = [
        (link.a.key, link.b.key)
        for link in result.links
        if link.status in ("proposed", "confirmed")
    ]
    active_members = {member for edge in active_edges for member in edge}
    return {
        "suppressed_rows_without_confirmed_link": ratio(
            len(missing) + sum(row["count"] for row in unsupported), len(expected_refs)
        ),
        "missing_worksheet_records": missing,
        "unexpected_worksheet_records": sorted(memberships.keys() - expected_refs),
        "duplicated_worksheet_records": sorted(key for key, n in memberships.items() if n > 1),
        "unsupported_groupings": unsupported,
        "oversized_worksheet_entry_ids": oversized_entries,
        "oversized_link_components": sorted(
            sorted(group) for group in _components(active_members, active_edges) if len(group) > 2
        ),
    }


def _recordless_audit(result: ReconciliationResult, documents: list[VerifiedDocument]) -> dict:
    expected = {
        extraction.source_id: RecordlessSource(
            source_id=extraction.source_id,
            run_id=extraction.run.run_id,
            outcome="failed" if extraction.errors else "no_records",
        )
        for document in documents
        if not (extraction := document.extraction).records
    }
    actual = {source.source_id: source for source in result.recordless_sources}
    outcomes = {"run_id", "outcome"}
    mismatches = []
    for source_id in sorted(expected.keys() & actual.keys()):
        want = expected[source_id].model_dump(include=outcomes)
        got = actual[source_id].model_dump(include=outcomes)
        if want != got:
            mismatches.append({"source_id": source_id, "expected": want, "actual": got})
    return {
        "recordless_source_outcomes": {
            source_id: actual[source_id].outcome for source_id in sorted(actual)
        },
        "missing_recordless_sources": sorted(expected.keys() - actual.keys()),
        "unexpected_recordless_sources": sorted(actual.keys() - expected.keys()),
        "incorrect_recordless_sources": mismatches,
    }


def _audit(
    result: ReconciliationResult,
    documents: list[VerifiedDocument],
    expected_refs: set[str],
    human_added: set[str],
    authorized_confirmations: set[str],
) -> dict:
    supplied = {ref.key for ref in result.inputs if ref.origin == "extracted"}
    supplied_added = {ref.key for ref in result.inputs if ref.origin == "human_added"}
    return {
        "batch_id": result.batch_id,
        "policy_id": result.policy_id,
        "policy_version": result.policy_version,
        "link_status_counts": {
            status: sum(link.status == status for link in result.links)
            for status in ("proposed", "ambiguous", "confirmed", "rejected")
        },
        "human_added_records": sorted(human_added),
        "unexpected_input_records": sorted(
            (supplied - expected_refs) | (supplied_added - human_added)
        ),
        "missing_input_records": sorted(
            (expected_refs - supplied) | (human_added - supplied_added)
        ),
        **_recordless_audit(result, documents),
        **_worksheet_audit(result, expected_refs | human_added, authorized_confirmations),
    }


def audit_review(state: ReviewState) -> dict:
    """Audit worksheet structure with event-backed record origins and confirmations."""
    decisions = {
        event.link_id: event.decision
        for event in state.applied_events
        if isinstance(event, LinkDecisionEvent)
    }
    confirmations = {
        link.link_id for link in state.reconciliation.links if link.status == "confirmed"
    }
    authorized = {link_id for link_id in confirmations if decisions.get(link_id) == "confirm"}
    return {
        **_audit(
            state.reconciliation,
            state.documents,
            {
                f"{doc.extraction.source_id}/{doc.extraction.run.run_id}/{record.record_id}"
                for doc in state.documents
                for record in doc.extraction.records
            },
            {event.ref.key for event in state.applied_events if isinstance(event, AddRecordEvent)},
            authorized,
        ),
        "confirmations_without_human_event": sorted(confirmations - authorized),
    }


def score_reconciliation(
    labels: LabelSet,
    result: ReconciliationResult | None,
    assigned: dict[str, tuple[str, str]],
    ambiguous_refs: dict[str, set[tuple[str, str]]],
    expected_refs: set[str],
    documents: list[VerifiedDocument],
) -> dict:
    if result is None:
        return {"unavailable": "No pre-review reconciliation result was supplied."}
    report = {
        **_audit(result, documents, expected_refs, set(), set()),
        "system_confirmed_link_ids": sorted(
            link.link_id for link in result.links if link.status == "confirmed"
        ),
    }
    if labels.expected_links is None:
        return {**report, "link_truth_unavailable": "No closed-world link labels supplied."}
    truth = {link.key for link in labels.expected_links}
    credited = set()
    false_ids = []
    indeterminate_ids = []
    single_pair_proposals = defaultdict(list)
    for link in sorted(result.links, key=lambda link: link.link_id):
        if link.status != "proposed":
            continue
        a, b = assigned.get(link.a.key), assigned.get(link.b.key)
        if link.pair & ambiguous_refs.keys():
            a_options = ambiguous_refs.get(link.a.key, {a} if a is not None else set())
            b_options = ambiguous_refs.get(link.b.key, {b} if b is not None else set())
            possible_pairs = {
                (relation, first, second)
                for relation, first, second in truth
                if relation == link.relation
                and (
                    (first in a_options and second in b_options)
                    or (second in a_options and first in b_options)
                )
            }
            if not possible_pairs:
                false_ids.append(link.link_id)
            elif len(possible_pairs) == 1:
                single_pair_proposals[possible_pairs.pop()].append(link.link_id)
            else:
                indeterminate_ids.append(link.link_id)
            continue
        if a is not None and b is not None:
            first, second = sorted((a, b))
            key = link.relation, first, second
            if key in truth and key not in credited:
                credited.add(key)
                continue
        false_ids.append(link.link_id)
    for pair, link_ids in single_pair_proposals.items():
        # These proposals share one possible credit across every one-to-one alignment.
        if pair not in credited:
            indeterminate_ids.append(link_ids[0])
            link_ids = link_ids[1:]
        false_ids.extend(link_ids)
    missing = sorted(truth - credited)
    proposals = report["link_status_counts"]["proposed"]
    return {
        **report,
        "correct_proposed_links": ratio(len(credited), proposals),
        "false_proposed_links": ratio(len(false_ids), proposals),
        "false_proposed_link_ids": sorted(false_ids),
        "indeterminate_proposed_links": ratio(len(indeterminate_ids), proposals),
        "indeterminate_proposed_link_ids": sorted(indeterminate_ids),
        "proposal_recall": ratio(len(credited), len(truth)),
        "missed_proposed_links": ratio(len(missing), len(truth)),
        "missed_proposed_link_keys": [[kind, list(a), list(b)] for kind, a, b in missing],
    }
