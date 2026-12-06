"""Evaluate batch links in aligned label space and worksheet rows in record space."""

from intake_engine.schema import MatchLink, ReconciliationResult, ReviewEntry

from .labels import LabelSet
from .metrics import ratio


def _worksheet_audit(
    entries: list[ReviewEntry], links: list[MatchLink], expected_refs: set[str]
) -> dict:
    confirmed = {link.link_id: link for link in links if link.status == "confirmed"}
    represented: set[str] = set()
    collapsed_without_confirmation = []
    for entry in sorted(entries, key=lambda entry: entry.entry_id):
        members = {ref.key for ref in entry.source_records} & expected_refs
        represented.update(members)
        groups = {member: frozenset({member}) for member in members}
        for link_id in sorted(entry.link_ids):
            link = confirmed.get(link_id)
            if link is None or link.a.key not in members or link.b.key not in members:
                continue
            merged = groups[link.a.key] | groups[link.b.key]
            for member in merged:
                groups[member] = merged
        suppressed = max(0, len(set(groups.values())) - 1)
        if suppressed:
            collapsed_without_confirmation.append(
                {
                    "entry_id": entry.entry_id,
                    "count": suppressed,
                }
            )
    missing = sorted(expected_refs - represented)
    return {
        "suppressed_rows_without_confirmed_link": ratio(
            len(missing) + sum(row["count"] for row in collapsed_without_confirmation),
            len(expected_refs),
        ),
        "missing_worksheet_records": missing,
        "unsupported_groupings": collapsed_without_confirmation,
    }


def score_reconciliation(
    labels: LabelSet,
    result: ReconciliationResult | None,
    assigned: dict[str, tuple[str, str]],
    expected_refs: set[str],
) -> dict:
    if result is None:
        return {"unavailable": "No reconciliation result was supplied."}
    supplied_refs = {ref.key for ref in result.inputs}
    statuses = {
        status: sum(link.status == status for link in result.links)
        for status in ("proposed", "ambiguous", "confirmed", "rejected")
    }
    report = {
        "batch_id": result.batch_id,
        "policy_id": result.policy_id,
        "policy_version": result.policy_version,
        "link_status_counts": statuses,
        "confirmation_authority_unavailable": "Requires the accepted review event trail.",
        "unexpected_input_records": sorted(supplied_refs - expected_refs),
        "missing_input_records": sorted(expected_refs - supplied_refs),
        **_worksheet_audit(result.entries, result.links, expected_refs),
    }
    if labels.expected_links is None:
        return {**report, "link_truth_unavailable": "No closed-world link labels supplied."}
    truth = {link.key for link in labels.expected_links}
    credited: dict[str, set[tuple]] = {"proposed": set(), "confirmed": set()}
    false_ids: dict[str, list[str]] = {"proposed": [], "confirmed": []}
    for link in sorted(result.links, key=lambda link: link.link_id):
        if link.status not in credited:
            continue
        a, b = assigned.get(link.a.key), assigned.get(link.b.key)
        if a is not None and b is not None:
            first, second = sorted((a, b))
            key = link.relation, first, second
            if key in truth and key not in credited[link.status]:
                credited[link.status].add(key)
                continue
        false_ids[link.status].append(link.link_id)

    report.update(
        {
            "correct_proposed_links": ratio(len(credited["proposed"]), statuses["proposed"]),
            "false_proposed_links": ratio(len(false_ids["proposed"]), statuses["proposed"]),
            "false_proposed_link_ids": false_ids["proposed"],
            "correct_confirmed_links": ratio(len(credited["confirmed"]), statuses["confirmed"]),
            "false_confirmed_links": ratio(len(false_ids["confirmed"]), statuses["confirmed"]),
            "false_confirmed_link_ids": false_ids["confirmed"],
        }
    )
    if statuses["confirmed"]:
        report["proposal_recall_unavailable"] = (
            "A confirmed link is present and proposal history is unavailable. "
            "Use the prereview proposal snapshot."
        )
    else:
        missing = sorted(truth - credited["proposed"])
        report.update(
            {
                "proposal_recall": ratio(len(credited["proposed"]), len(truth)),
                "missed_proposed_links": ratio(len(missing), len(truth)),
                "missed_proposed_link_keys": [[kind, list(a), list(b)] for kind, a, b in missing],
            }
        )
    return report
