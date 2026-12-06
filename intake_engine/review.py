"""The human review state machine: one event in, one new ReviewState out.

Pure functions. Event IDs and timestamps arrive inside the events; nothing here
reads a clock or makes an event ID. An event that cannot be applied is kept in
``rejected_events`` with its reason and changes nothing else.

Rules:

* A correction raises the record's revision, withdraws any confirmed link that
  touches the record, re-verifies the corrected document (``verify.reverify``:
  checks, derivations, flags and both routings are recomputed from the
  effective values), and then recomputes unconfirmed links and the worksheet.
* An approval survives only while the row it approved is unchanged. A
  ``rejected`` or ``needs_info`` mark survives while the row holds the same
  record revisions.
* An entry touched by a proposed or ambiguous link cannot be approved: the
  approval is rejected as ``invalid`` until a person confirms or rejects the
  link. Otherwise both rows of one payment could be approved and posted.
* Only a human ``confirm`` joins two records into one row.
* A record a human added has no evidence and is not verified; it routes ``review``.

Pass the same ``config`` that was given to ``reconcile``.
"""

from collections.abc import Sequence

from pydantic import ValidationError

from intake_engine.reconcile import (
    PENDING_LINK_FLAGS,
    PENDING_LINK_STATUSES,
    PROPOSED_LEAD,
    ReconcileConfig,
    RecordView,
    analyse,
    build_views,
    confirmed_records,
    double_entry_flags,
    project_entries,
    rejected_pairs,
)
from intake_engine.schema import (
    AdditionalAmount,
    AddRecordEvent,
    Adjustment,
    ApprovalEvent,
    CorrectionEvent,
    FieldVerdict,
    LineItem,
    LinkDecisionEvent,
    MatchLink,
    Observation,
    ReconciliationResult,
    RecordRevision,
    RejectedEvent,
    Resolution,
    ReviewEntry,
    ReviewEvent,
    ReviewState,
    VerifiedDocument,
)
from intake_engine.verify import reverify

_CHILD_MODELS = {
    "line_items": LineItem,
    "adjustments": Adjustment,
    "additional_amounts": AdditionalAmount,
}
_ACTION_STATE = {
    "approve": "approved",
    "withdraw": "unreviewed",
    "reject": "rejected",
    "needs_info": "needs_info",
}
_WITHDRAWN = ("confirmation", "invalidated_by_correction")


def initial_review_state(
    verified_documents: Sequence[VerifiedDocument], reconciliation: ReconciliationResult
) -> ReviewState:
    """The state before any human has acted. Every record starts at revision 0."""
    if any(e.review_state != "unreviewed" for e in reconciliation.entries):
        raise ValueError("a new review cannot start with entries that are already reviewed")
    documents = sorted(
        verified_documents, key=lambda d: (d.extraction.source_id, d.extraction.run.run_id)
    )
    return ReviewState(
        batch_id=reconciliation.batch_id,
        documents=documents,
        reconciliation=reconciliation,
        revisions=[RecordRevision(record=ref, revision=0) for ref in reconciliation.inputs],
    )


def apply_event(
    state: ReviewState, event: ReviewEvent, *, config: ReconcileConfig | None = None
) -> ReviewState:
    """Apply any review event."""
    if isinstance(event, CorrectionEvent):
        return apply_correction(state, event, config=config)
    if isinstance(event, ApprovalEvent):
        return apply_approval(state, event)
    if isinstance(event, AddRecordEvent):
        return apply_add_record(state, event, config=config)
    if isinstance(event, LinkDecisionEvent):
        return apply_link_decision(state, event, config=config)
    raise TypeError(f"not a review event: {type(event).__name__}")


# --------------------------------------------------------------------------- shared


def _rebuild(state: ReviewState, **changes: object) -> ReviewState:
    """A new, fully validated state."""
    values = {name: getattr(state, name) for name in ReviewState.model_fields}
    return ReviewState(**(values | changes))


def _reject(state: ReviewState, event: ReviewEvent, code: str, detail: str) -> ReviewState:
    rejected = RejectedEvent(event=event, reason_code=code, detail=detail)
    return _rebuild(state, rejected_events=[*state.rejected_events, rejected])


def _is_duplicate(state: ReviewState, event: ReviewEvent) -> bool:
    return any(e.event_id == event.event_id for e in state.applied_events)


def _duplicate(state: ReviewState, event: ReviewEvent) -> ReviewState:
    return _reject(state, event, "duplicate_event", "an event with this ID was already applied")


def _revisions(state: ReviewState) -> dict[str, int]:
    found = {ref.key: 0 for ref in state.reconciliation.inputs}
    found.update({r.record.key: r.revision for r in state.revisions})
    return found


def _check_expected(
    state: ReviewState, expected: Sequence[RecordRevision], records: set[str]
) -> tuple[str, str] | None:
    """Why the revisions a reviewer named do not fit, or None when they do."""
    known = {ref.key: ref for ref in state.reconciliation.inputs}
    for item in expected:
        if known.get(item.record.key) != item.record:
            return "unknown_target", f"unknown record {item.record.key}"
    if {item.record.key for item in expected} != records:
        return "invalid", "expected_revisions must name exactly the records concerned"
    current = _revisions(state)
    for item in expected:
        if current[item.record.key] != item.revision:
            return "stale_revision", (
                f"{item.record.key} is at revision {current[item.record.key]}; "
                f"the event expected revision {item.revision}"
            )
    return None


def _config(state: ReviewState, config: ReconcileConfig | None) -> ReconcileConfig:
    return config or ReconcileConfig(policy_version=state.reconciliation.policy_version)


def _commit(
    state: ReviewState,
    event: ReviewEvent,
    config: ReconcileConfig,
    *,
    links: list[MatchLink],
    documents: list[VerifiedDocument] | None = None,
    revisions: list[RecordRevision] | None = None,
    added: bool = False,
) -> ReviewState:
    """Record an applied event and reproject the rows it affects.

    The worksheet is projected from the old and the new state. A row whose
    projection and record revisions did not change is kept exactly as it was.
    """
    old = state.reconciliation
    documents = state.documents if documents is None else documents
    revisions = state.revisions if revisions is None else revisions
    events = [*state.applied_events, event]
    inputs = [*old.inputs, event.ref] if added else old.inputs
    routing = old.entries[0].routing_policy_id if old.entries else "unrouted"
    entry_ids = {frozenset(r.key for r in e.source_records): e.entry_id for e in old.entries}

    def project(views: list[RecordView], with_links: list[MatchLink]) -> list[ReviewEntry]:
        return project_entries(
            views,
            with_links,
            policy_id=old.policy_id,
            routing_policy_id=routing,
            config=config,
            entry_ids=entry_ids,
        )

    def members(entry: ReviewEntry) -> frozenset[str]:
        return frozenset(r.key for r in entry.source_records)

    before = {
        members(e): e
        for e in project(build_views(state.documents, state.applied_events), old.links)
    }
    existing = {members(e): e for e in old.entries}
    old_revisions = _revisions(state)
    new_revisions = {r.record.key: r.revision for r in revisions}

    entries = []
    for entry in project(build_views(documents, events), links):
        keys = members(entry)
        kept = existing.get(keys)
        if kept and all(new_revisions.get(k, 0) == old_revisions.get(k, 0) for k in keys):
            if before.get(keys) == entry:
                entry = kept
            elif kept.review_state in ("rejected", "needs_info"):
                entry = _with_review_state(entry, kept.review_state)
        entries.append(entry)

    reconciliation = ReconciliationResult(
        batch_id=old.batch_id,
        policy_id=old.policy_id,
        policy_version=old.policy_version,
        inputs=inputs,
        recordless_sources=old.recordless_sources,
        links=links,
        entries=entries,
        flags=[f for f in old.flags if f.code != "POSSIBLE_DOUBLE_ENTRY"]
        + double_entry_flags(links),
    )
    return _rebuild(
        state,
        documents=documents,
        reconciliation=reconciliation,
        revisions=revisions,
        applied_events=events,
    )


def _with_review_state(entry: ReviewEntry, review_state: str) -> ReviewEntry:
    values = {name: getattr(entry, name) for name in ReviewEntry.model_fields}
    values["review_state"] = review_state
    values["posting_eligible"] = (
        review_state == "approved"
        and entry.route != "exception"
        and PENDING_LINK_FLAGS.isdisjoint(entry.flags)
    )
    return ReviewEntry(**values)


def _with_link(link: MatchLink, **changes: object) -> MatchLink:
    values = {name: getattr(link, name) for name in MatchLink.model_fields}
    return MatchLink(**(values | changes))


def _demoted(link: MatchLink) -> MatchLink:
    """A proposal that is no longer the system's single suggestion becomes ambiguous."""
    if link.status != "proposed":
        return link
    # Keep the date, attribution and double-count notes; drop only the claim of uniqueness.
    notes = (link.explanation or "").removeprefix(PROPOSED_LEAD).strip()
    lead = "No longer the only plausible link for these records."
    return _with_link(link, status="ambiguous", explanation=f"{lead} {notes}".strip())


def _relink(
    state: ReviewState,
    views: list[RecordView],
    changed: frozenset[str],
    config: ReconcileConfig,
) -> list[MatchLink]:
    """Recompute unconfirmed links after record data changed.

    Human rejections stand. Confirmations touching a changed record are
    withdrawn. A link a human ever decided on is never dropped.
    """
    old = state.reconciliation.links
    decided = {e.link_id for e in state.applied_events if isinstance(e, LinkDecisionEvent)}
    withdrawn = {x.pair for x in old if x.status == "confirmed" and x.pair & changed}
    standing = [x for x in old if x.status in ("confirmed", "rejected") and x.pair not in withdrawn]
    locked = confirmed_records(standing)
    fresh = analyse(
        views,
        policy_id=state.reconciliation.policy_id,
        config=config,
        locked=locked,
        excluded=rejected_pairs(standing),
    ).links

    previous = {x.pair: x for x in old}
    result = {x.pair: x for x in standing}
    for link in fresh:
        prior = previous.get(link.pair)
        if prior is not None:
            features = dict(link.features)
            if prior.pair in withdrawn or _WITHDRAWN[0] in prior.features:
                features[_WITHDRAWN[0]] = _WITHDRAWN[1]
            link = _with_link(link, link_id=prior.link_id, features=features)
        result[link.pair] = link
    for prior in old:
        if prior.pair in result:
            continue
        if prior.pair in withdrawn or (prior.link_id in decided and prior.pair & changed):
            result[prior.pair] = _with_link(
                prior,
                status="ambiguous",
                score=None,
                competing=[],
                features={**prior.features, _WITHDRAWN[0]: _WITHDRAWN[1]},
                explanation=(
                    "A confirmation was withdrawn because a record changed. The current "
                    "values may not support this link."
                ),
            )
        elif (
            prior.link_id in decided
            or prior.relation != "payment_of"
            or (prior.pair & locked and not prior.pair & changed)
        ):
            result[prior.pair] = _demoted(prior)
    return sorted(result.values(), key=lambda x: (x.a.key, x.b.key))


# --------------------------------------------------------------------------- correction


def _observation_type(record: object, parts: list[str]) -> type[Observation] | None:
    if len(parts) == 3:
        observation = getattr(record, parts[2], None)
        return type(observation) if isinstance(observation, Observation) else None
    if not hasattr(record, parts[2]):
        return None
    info = _CHILD_MODELS[parts[2]].model_fields.get(parts[4])
    kind = info.annotation if info else None
    return kind if isinstance(kind, type) and issubclass(kind, Observation) else None


def _parsed(kind: type[Observation], text: str) -> object | None:
    """The typed value of a correction string, or None when it does not parse."""
    if not text.strip():
        return None
    try:
        return kind(value=text, status="read").value
    except ValidationError:
        return None


def _current_values(view: RecordView, path: str, parts: list[str]) -> list[str | None]:
    """What a reviewer may legitimately have seen as the old value of a field."""
    stored = None
    verdict = None if view.added else view.document.field_verdicts.get(path)
    if view.added and path in view.corrections:
        stored = view.corrections[path].new_value
    elif verdict is not None:
        stored = verdict.resolution.value
    else:
        if len(parts) == 3:
            observation = getattr(view.record, parts[2])
        else:
            id_name = {"line_items": "line_id", "adjustments": "adjustment_id"}.get(
                parts[2], "amount_id"
            )
            child = next(
                (c for c in getattr(view.record, parts[2]) if getattr(c, id_name) == parts[3]),
                None,
            )
            observation = getattr(child, parts[4], None)
        if observation is not None and observation.value is not None:
            value = observation.model_dump(mode="json")["value"]
            stored = str(value)
    # A reviewer may also quote an applied assumption shown on the worksheet.
    return [stored, view.get(parts[2]).value] if len(parts) == 3 else [stored]


def _same_value(kind: type[Observation], left: str | None, right: str | None) -> bool:
    if left is None or right is None or left == right:
        return left == right
    parsed = _parsed(kind, left)
    return parsed is not None and parsed == _parsed(kind, right)


def _corrected_document(
    document: VerifiedDocument, event: CorrectionEvent, value: str | None
) -> VerifiedDocument:
    """The document with the human value as the field's resolution, re-verified.

    The extraction itself is untouched; the original observation stays visible.
    ``reverify`` recomputes checks, derived values, flags and routings from the
    effective values, so nothing derived from the old value is left stale.
    """
    verdicts = dict(document.field_verdicts)
    verdicts[event.field] = FieldVerdict(
        support="not_applicable",
        resolution=Resolution(
            value=value, origin="human_corrected", correction_event_id=event.event_id
        ),
    )
    values = {name: getattr(document, name) for name in VerifiedDocument.model_fields}
    values["field_verdicts"] = verdicts
    return reverify(VerifiedDocument(**values))


def apply_correction(
    state: ReviewState, event: CorrectionEvent, *, config: ReconcileConfig | None = None
) -> ReviewState:
    """A human changes one field of one record."""
    if _is_duplicate(state, event):
        return _duplicate(state, event)
    key = event.record.key
    views = {v.ref.key: v for v in build_views(state.documents, state.applied_events)}
    view = views.get(key)
    if view is None or view.ref != event.record:
        return _reject(state, event, "unknown_target", f"unknown record {key}")
    current = _revisions(state)[key]
    if event.expected_revision != current:
        return _reject(
            state,
            event,
            "stale_revision",
            f"Record is at revision {current}; the event expected revision "
            f"{event.expected_revision}.",
        )
    parts = event.field.split("/")
    if parts[0] != "records" or parts[1] != event.record.record_id:
        return _reject(state, event, "invalid", "the field does not belong to the named record")
    kind = _observation_type(view.record, parts)
    if kind is None:
        return _reject(state, event, "invalid", f"the record has no field {event.field}")
    value = None
    if event.new_value is not None:
        parsed = _parsed(kind, event.new_value)
        if parsed is None:
            return _reject(state, event, "invalid", "new_value does not parse as the field's type")
        value = kind(value=parsed, status="read").model_dump(mode="json")["value"]
    if not any(
        _same_value(kind, event.old_value, seen)
        for seen in _current_values(view, event.field, parts)
    ):
        return _reject(state, event, "invalid", "old_value is not the field's current value")

    documents = state.documents
    if not view.added:
        documents = [
            _corrected_document(d, event, value) if d is view.document else d for d in documents
        ]
    revisions = [
        RecordRevision(record=ref, revision=_revisions(state)[ref.key] + (ref.key == key))
        for ref in state.reconciliation.inputs
    ]
    config = _config(state, config)
    new_views = build_views(documents, [*state.applied_events, event])
    links = _relink(state, new_views, frozenset((key,)), config)
    return _commit(state, event, config, links=links, documents=documents, revisions=revisions)


# --------------------------------------------------------------------------- other events


def apply_add_record(
    state: ReviewState, event: AddRecordEvent, *, config: ReconcileConfig | None = None
) -> ReviewState:
    """A human adds a record the system missed."""
    if _is_duplicate(state, event):
        return _duplicate(state, event)
    sources = [d for d in state.documents if d.extraction.source_id == event.source_id]
    if not sources:
        return _reject(state, event, "unknown_target", f"unknown source {event.source_id}")
    if any(s.source_id == event.source_id for s in state.reconciliation.recordless_sources):
        return _reject(
            state,
            event,
            "invalid",
            "contract v0.1 cannot hold a record for a source that extracted none",
        )
    if any(ref.key == event.ref.key for ref in state.reconciliation.inputs):
        return _reject(state, event, "invalid", f"record {event.ref.key} already exists")
    config = _config(state, config)
    views = build_views(state.documents, [*state.applied_events, event])
    links = _relink(state, views, frozenset((event.ref.key,)), config)
    revisions = [*state.revisions, RecordRevision(record=event.ref, revision=0)]
    return _commit(state, event, config, links=links, revisions=revisions, added=True)


def apply_approval(state: ReviewState, event: ApprovalEvent) -> ReviewState:
    """A human approves, withdraws, rejects or parks one worksheet entry."""
    if _is_duplicate(state, event):
        return _duplicate(state, event)
    old = state.reconciliation
    entry = next((e for e in old.entries if e.entry_id == event.entry_id), None)
    if entry is None:
        return _reject(state, event, "unknown_target", f"unknown entry {event.entry_id}")
    problem = _check_expected(
        state, event.expected_revisions, {r.key for r in entry.source_records}
    )
    if problem:
        return _reject(state, event, *problem)
    pending = sorted(
        link.link_id
        for link in old.links
        if link.link_id in entry.link_ids and link.status in PENDING_LINK_STATUSES
    )
    if event.action == "approve" and pending:
        return _reject(
            state,
            event,
            "invalid",
            f"the entry touches unconfirmed link(s) {', '.join(pending)}; a person must "
            "confirm or reject them before the entry can be approved",
        )
    updated = _with_review_state(entry, _ACTION_STATE[event.action])
    values = {name: getattr(old, name) for name in ReconciliationResult.model_fields}
    values["entries"] = [updated if e is entry else e for e in old.entries]
    return _rebuild(
        state,
        reconciliation=ReconciliationResult(**values),
        applied_events=[*state.applied_events, event],
    )


def apply_link_decision(
    state: ReviewState, event: LinkDecisionEvent, *, config: ReconcileConfig | None = None
) -> ReviewState:
    """A human confirms or rejects a link. Rejecting a confirmed link splits its row."""
    if _is_duplicate(state, event):
        return _duplicate(state, event)
    old = state.reconciliation
    link = next((x for x in old.links if x.link_id == event.link_id), None)
    if link is None:
        return _reject(state, event, "unknown_target", f"unknown link {event.link_id}")
    problem = _check_expected(state, event.expected_revisions, set(link.pair))
    if problem:
        return _reject(state, event, *problem)
    if event.decision == "confirm":
        currencies = {
            view.currency()
            for view in build_views(state.documents, state.applied_events)
            if view.ref.key in link.pair
        } - {None}
        if len(currencies) > 1:
            # One row cannot state a cash amount in two currencies. Confirming would
            # replace two movements with one blank amount.
            return _reject(
                state,
                event,
                "invalid",
                f"the two records are in different currencies ({', '.join(sorted(currencies))}); "
                "correct a currency or reject the link",
            )
        if any(x is not link and x.status == "confirmed" and x.pair & link.pair for x in old.links):
            return _reject(state, event, "invalid", "a record is already in another confirmed link")
        if any(
            e.review_state == "rejected" and link.pair & {r.key for r in e.source_records}
            for e in old.entries
        ):
            return _reject(
                state, event, "invalid", "a record's entry was rejected; withdraw that first"
            )
    features = {k: v for k, v in link.features.items() if k != _WITHDRAWN[0]}
    updated = _with_link(
        link,
        status="confirmed" if event.decision == "confirm" else "rejected",
        features=features,
    )
    links = []
    for other in old.links:
        if other is link:
            other = updated
        elif event.decision == "confirm" and other.pair & link.pair:
            other = _demoted(other)
        links.append(other)
    return _commit(state, event, _config(state, config), links=links)
