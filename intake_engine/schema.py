"""Canonical data contracts for the intake engine.

Status: v0.1 DRAFT. Not frozen. See DECISIONS.md D008 and D009.

Five layers. Each layer has exactly one writer, so a model adapter can never
write its own support level, check result or routing decision.

    1. Source        written by ingest      SourceDocument
    2. Evidence      written by perceive,   EvidenceBundle
                     or by an adapter that
                     perceives while extracting
    3. Extraction    written by adapters    ExtractionResult
    4. Verification  written by verify and  VerifiedDocument
                     route
    5. Batch/review  written by reconcile   ReconciliationResult, ReviewState
                     and review

Rules that hold everywhere:

* Validators enforce shape, type and referential structure. They do not enforce
  financial consistency. That is the verifier's job.
* Money and quantities are ``Decimal`` built from strings and serialised as
  plain decimal strings. Floats and integers are rejected.
* Unknown is null, never zero.
* Timestamps are timezone-aware UTC and are injected at the boundary. Nothing in
  this module reads a clock.
* Identity has five separate parts: content hash (the bytes), source ID (one
  upload), run ID (one perception or extraction run), record ID (one record
  within one run) and record revision (one state of a record under review).
  Record IDs are not assumed stable across runs.
"""

import hashlib
import json
import re
from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    PlainValidator,
    StringConstraints,
    WithJsonSchema,
    model_validator,
)

SCHEMA_VERSION = "0.1.0-draft"

# --------------------------------------------------------------------------- #
# Primitive types
# --------------------------------------------------------------------------- #

_DECIMAL_PATTERN = r"^-?\d+(\.\d+)?$"
_DECIMAL_RE = re.compile(_DECIMAL_PATTERN)


def _parse_decimal(value: Any) -> Decimal:
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, str):
        if not _DECIMAL_RE.fullmatch(value):
            raise ValueError("expected a plain decimal string such as '12.50'")
        result = Decimal(value)
    else:
        raise ValueError("decimal values must be strings, never floats or integers")
    if not result.is_finite():
        raise ValueError("decimal value must be finite")
    return result


def _format_decimal(value: Decimal) -> str:
    return format(value, "f")


DecimalStr = Annotated[
    Decimal,
    PlainValidator(_parse_decimal),
    PlainSerializer(_format_decimal, return_type=str, when_used="json"),
    WithJsonSchema({"type": "string", "pattern": _DECIMAL_PATTERN}),
]


def _require_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(UTC)


UtcDatetime = Annotated[datetime, AfterValidator(_require_utc)]

_ID_PATTERN = r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}"
_NAME_PATTERN = r"[a-z][a-z0-9_]*"

Ident = Annotated[str, StringConstraints(pattern=rf"^{_ID_PATTERN}$")]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]

FIELD_PATH_PATTERN = (
    rf"^(statement/{_NAME_PATTERN}"
    rf"|records/{_ID_PATTERN}/{_NAME_PATTERN}"
    rf"|records/{_ID_PATTERN}/(line_items|adjustments)/{_ID_PATTERN}/{_NAME_PATTERN})$"
)
FieldPath = Annotated[str, StringConstraints(pattern=FIELD_PATH_PATTERN)]
"""Address of one observation inside an ExtractionResult.

Forms: ``statement/<field>``, ``records/<record_id>/<field>``,
``records/<record_id>/line_items/<line_id>/<field>`` and
``records/<record_id>/adjustments/<adjustment_id>/<field>``.
"""


class Model(BaseModel):
    """Base for every contract model: unknown keys are errors, instances are immutable."""

    model_config = ConfigDict(extra="forbid", frozen=True)


def _require_unique(values: list[str], what: str) -> None:
    seen: set[str] = set()
    for value in values:
        if value in seen:
            raise ValueError(f"duplicate {what}: {value}")
        seen.add(value)


# --------------------------------------------------------------------------- #
# Layer 1: source
# --------------------------------------------------------------------------- #


class Transform(Model):
    """One step applied to produce a derived representation. Parameters are strings."""

    op: Literal["render", "rotate", "deskew", "contrast", "crop", "scale", "other"]
    params: dict[str, str] = Field(default_factory=dict)


class PageRepresentation(Model):
    """An immutable view of one page. Derived views never replace the original."""

    representation_id: Ident
    page: int = Field(ge=1)
    kind: Literal["text", "image"]
    origin: Literal["original", "native_text_layer", "rendered", "derived"]
    width: float | None = Field(default=None, gt=0)
    height: float | None = Field(default=None, gt=0)
    unit: Literal["px", "pt"] | None = None
    derived_from: Ident | None = None
    transforms: list[Transform] = Field(default_factory=list)
    content_sha256: Sha256 | None = None

    @model_validator(mode="after")
    def _derived_has_parent(self) -> "PageRepresentation":
        if self.origin == "derived" and self.derived_from is None:
            raise ValueError("a derived representation must name what it was derived from")
        return self


class EmailEnvelope(Model):
    """Headers parsed deterministically from an email source. Not model output."""

    sender: str | None = None
    recipients: list[str] = Field(default_factory=list)
    subject: str | None = None
    sent_at: UtcDatetime | None = None


class SourceDocument(Model):
    schema_version: str = SCHEMA_VERSION
    source_id: Ident
    content_sha256: Sha256
    display_filename: str
    media_type: str
    byte_size: int = Field(ge=0)
    page_count: int = Field(ge=0)
    received_at: UtcDatetime
    original_ref: str
    """Opaque handle to the stored original bytes. Never a path inside the repository."""
    representations: list[PageRepresentation] = Field(default_factory=list)
    email: EmailEnvelope | None = None

    @model_validator(mode="after")
    def _unique_representations(self) -> "SourceDocument":
        _require_unique([r.representation_id for r in self.representations], "representation_id")
        return self


# --------------------------------------------------------------------------- #
# Layer 2: evidence
# --------------------------------------------------------------------------- #


class Producer(Model):
    kind: Literal["native_text", "ocr", "vlm", "parser", "human"]
    name: str
    version: str | None = None


class BBox(Model):
    """Axis-aligned box. Origin is the top-left of the named representation."""

    x0: float
    y0: float
    x1: float
    y1: float

    @model_validator(mode="after")
    def _ordered(self) -> "BBox":
        if self.x1 < self.x0 or self.y1 < self.y0:
            raise ValueError("bounding box corners are out of order")
        return self


class Region(Model):
    """A location on a page, in the coordinate frame of one representation.

    ``precision`` says whether the producer measured the geometry (``exact``) or
    only estimated it (``approximate``). A producer with no geometry gives no
    Region at all. Coordinates are never invented.
    """

    representation_id: Ident
    bbox: BBox
    polygon: list[tuple[float, float]] | None = Field(default=None, min_length=3)
    precision: Literal["exact", "approximate"]


class _EvidenceBase(Model):
    evidence_id: Ident
    page: int = Field(ge=1)
    producer: Producer
    engine_confidence: float | None = Field(default=None, ge=0)
    """Raw engine score if the engine supplied one. Not a calibrated probability."""


class TextSpan(_EvidenceBase):
    """Text taken from a text-bearing source: a native text layer, OCR output or an email body."""

    kind: Literal["text_span"] = "text_span"
    representation_id: Ident
    text: str
    line: int | None = Field(default=None, ge=0)
    char_start: int | None = Field(default=None, ge=0)
    char_end: int | None = Field(default=None, ge=0)
    region: Region | None = None

    @model_validator(mode="after")
    def _offsets(self) -> "TextSpan":
        if (self.char_start is None) != (self.char_end is None):
            raise ValueError("give both character offsets or neither")
        if self.char_start is not None and self.char_end < self.char_start:
            raise ValueError("char_end is before char_start")
        return self


class ImageRegion(_EvidenceBase):
    """A place on a page image, with what the producer says it shows.

    A model-reported quote with a page but no geometry is an ImageRegion with
    ``reported_text`` and no ``region``.
    """

    kind: Literal["image_region"] = "image_region"
    representation_id: Ident | None = None
    region: Region | None = None
    reported_text: str | None = None

    @model_validator(mode="after")
    def _has_content(self) -> "ImageRegion":
        if self.region is None and self.reported_text is None:
            raise ValueError("an image region needs a region, reported text, or both")
        return self


class TableCell(_EvidenceBase):
    kind: Literal["table_cell"] = "table_cell"
    representation_id: Ident
    table_id: Ident
    row: int = Field(ge=0)
    col: int = Field(ge=0)
    row_span: int = Field(default=1, ge=1)
    col_span: int = Field(default=1, ge=1)
    is_header: bool = False
    text: str
    region: Region | None = None


EvidenceItem = Annotated[TextSpan | ImageRegion | TableCell, Field(discriminator="kind")]


class EvidenceGap(Model):
    """Something perception could not produce, recorded instead of silently omitted."""

    page: int | None = Field(default=None, ge=1)
    reason: str


class EvidenceBundle(Model):
    schema_version: str = SCHEMA_VERSION
    source_id: Ident
    content_sha256: Sha256
    perception_run_id: Ident
    items: list[EvidenceItem] = Field(default_factory=list)
    gaps: list[EvidenceGap] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_items(self) -> "EvidenceBundle":
        _require_unique([i.evidence_id for i in self.items], "evidence_id")
        return self


# --------------------------------------------------------------------------- #
# Layer 3: extraction (the only thing an adapter writes)
# --------------------------------------------------------------------------- #

ObservationStatus = Literal["read", "unreadable", "absent", "unknown"]
"""``unknown`` means the extractor cannot tell whether the value is absent or unreadable."""

PaymentMethod = Literal["cash", "card", "transfer", "other", "unknown"]
PaymentState = Literal["paid", "unpaid", "partially_paid", "unknown"]
DocumentType = Literal["receipt", "invoice", "bank_statement", "email_receipt", "unknown"]
Completeness = Literal["complete", "partial", "not_itemized", "unknown"]


class Normalization(Model):
    """How raw text became a value, or why it could not."""

    outcome: Literal["exact", "normalized", "ambiguous", "failed"]
    rule_id: str | None = None
    candidates: list[str] = Field(default_factory=list)
    note: str | None = None


class Observation[T](Model):
    """What an extractor says it saw for one field.

    ``status == "read"`` normally carries a value. The one exception is text that
    was read but could not be normalised (an ambiguous date, for instance): then
    ``value`` is null, ``raw_text`` holds the text and ``normalization.outcome``
    is ``ambiguous`` or ``failed``. Any other status carries no value.

    There is deliberately no support level, confidence or check result here.
    """

    value: T | None
    status: ObservationStatus
    evidence_refs: list[Ident] = Field(default_factory=list)
    raw_text: str | None = None
    normalization: Normalization | None = None

    @model_validator(mode="after")
    def _status_matches_value(self) -> "Observation[T]":
        if self.status == "read":
            if self.value is None:
                unresolved = self.normalization is not None and self.normalization.outcome in (
                    "ambiguous",
                    "failed",
                )
                if not (unresolved and self.raw_text):
                    raise ValueError(
                        "status 'read' needs a value, or raw_text with an ambiguous or "
                        "failed normalization"
                    )
        elif self.value is not None:
            raise ValueError("a value may only be given with status 'read'")
        return self


class TextObservation(Observation[str]):
    pass


class AmountObservation(Observation[DecimalStr]):
    pass


class DateObservation(Observation[date]):
    pass


class PaymentMethodObservation(Observation[PaymentMethod]):
    pass


class PaymentStateObservation(Observation[PaymentState]):
    pass


class LineItem(Model):
    line_id: Ident
    description: TextObservation
    amount: AmountObservation
    quantity: AmountObservation | None = None
    unit_price: AmountObservation | None = None
    discount: AmountObservation | None = None
    tax: AmountObservation | None = None


class Adjustment(Model):
    """A tax, discount, fee, tip or shipping amount printed on the document.

    ``amount`` is the magnitude as printed. ``effect`` says how it enters the step
    from the stated subtotal to the stated total:

    * ``adds``      it is added to the subtotal
    * ``subtracts`` it is subtracted from the subtotal
    * ``included``  it is already inside the subtotal or the line amounts
                    (a discount already netted, or tax-inclusive prices)
    * ``unknown``   the document does not make this clear
    """

    adjustment_id: Ident
    kind: Literal["tax", "discount", "fee", "tip", "shipping", "other"]
    label: TextObservation | None = None
    amount: AmountObservation
    effect: Literal["adds", "subtracts", "included", "unknown"]
    scope: Literal["document", "line", "unknown"]
    line_ids: list[Ident] = Field(default_factory=list)


class _RecordBase(Model):
    record_id: Ident
    pages: list[int] = Field(default_factory=list)
    currency: TextObservation
    """ISO 4217 code when read. A bare symbol is ``read`` with an ambiguous normalization."""


class _SalesRecord(_RecordBase):
    merchant: TextObservation
    """The seller, vendor or payee named on the document."""
    document_date: DateObservation
    document_ref: TextObservation | None = None
    line_items: list[LineItem] = Field(default_factory=list)
    items_complete: Completeness
    """Extractor's claim about whether ``line_items`` covers every printed item."""
    subtotal: AmountObservation | None = None
    adjustments: list[Adjustment] = Field(default_factory=list)
    adjustments_complete: Completeness
    total: AmountObservation
    amount_paid: AmountObservation | None = None
    payment_state: PaymentStateObservation
    payment_method: PaymentMethodObservation
    card_last4: TextObservation | None = None
    payer: TextObservation | None = None

    @model_validator(mode="after")
    def _unique_children(self) -> "_SalesRecord":
        _require_unique([i.line_id for i in self.line_items], "line_id")
        _require_unique([a.adjustment_id for a in self.adjustments], "adjustment_id")
        return self


class ReceiptRecord(_SalesRecord):
    record_type: Literal["receipt"] = "receipt"
    tendered: AmountObservation | None = None
    change: AmountObservation | None = None


class InvoiceRecord(_SalesRecord):
    record_type: Literal["invoice"] = "invoice"
    due_date: DateObservation | None = None
    terms: TextObservation | None = None
    amount_due: AmountObservation | None = None
    bill_to: TextObservation | None = None


class BankLineRecord(_RecordBase):
    record_type: Literal["bank_line"] = "bank_line"
    posting_date: DateObservation
    transaction_date: DateObservation | None = None
    description: TextObservation
    amount: AmountObservation
    """Signed. Outflows are negative. ``raw_text`` keeps the printed form and
    ``normalization.rule_id`` names the sign rule that was applied."""
    balance_after: AmountObservation | None = None
    reference: TextObservation | None = None
    card_last4: TextObservation | None = None


SourceRecord = Annotated[
    ReceiptRecord | InvoiceRecord | BankLineRecord, Field(discriminator="record_type")
]


class StatementContext(Model):
    """Facts about a bank statement that apply to all of its lines."""

    account_id: TextObservation | None = None
    """Masked form only. Never a full account number."""
    account_owner: TextObservation | None = None
    period_start: DateObservation | None = None
    period_end: DateObservation | None = None
    opening_balance: AmountObservation | None = None
    closing_balance: AmountObservation | None = None
    lines_complete: Completeness
    """``complete`` means every line between the opening and closing balance is present."""


class ModelRef(Model):
    provider: str
    model: str
    version: str | None = None


class Usage(Model):
    calls: int = Field(ge=0)
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    cost: DecimalStr | None = None
    cost_currency: str | None = None
    cost_basis: Literal["reported", "calculated"] | None = None
    pricing_as_of: date | None = None


class RunMeta(Model):
    run_id: Ident
    extractor_id: str
    extractor_version: str
    arm: str | None = None
    """Experiment arm label, if the run belongs to one."""
    mode: Literal["live", "replay"]
    replay_of: Ident | None = None
    model: ModelRef | None = None
    prompt_sha256: Sha256 | None = None
    config_sha256: Sha256 | None = None
    inputs_used: list[Literal["native_text", "page_image", "ocr_text", "table_structure"]] = Field(
        default_factory=list
    )
    """What the extractor was actually shown. Reported so arms can be compared honestly."""
    attempts: int = Field(default=1, ge=1)
    started_at: UtcDatetime
    duration_ms: int | None = Field(default=None, ge=0)
    usage: Usage | None = None

    @model_validator(mode="after")
    def _replay_names_original(self) -> "RunMeta":
        if self.mode == "replay" and self.replay_of is None:
            raise ValueError("a replay run must name the run it replays")
        return self


class ExtractionError(Model):
    code: Literal[
        "invalid_input",
        "unsupported_type",
        "provider_error",
        "timeout",
        "schema_violation",
        "refused",
        "truncated",
        "other",
    ]
    message: str
    page: int | None = Field(default=None, ge=1)
    retryable: bool = False


class ExtractionResult(Model):
    """Everything an adapter returns for one source document.

    Zero records with one or more errors is a valid, typed failure. A failed
    source is never dropped.
    """

    schema_version: str = SCHEMA_VERSION
    source_id: Ident
    content_sha256: Sha256
    run: RunMeta
    document_type: DocumentType
    records: list[SourceRecord] = Field(default_factory=list)
    statement: StatementContext | None = None
    produced_evidence: list[EvidenceItem] = Field(default_factory=list)
    """Evidence the adapter created while extracting (a direct VLM's quotes or regions)."""
    errors: list[ExtractionError] = Field(default_factory=list)
    diagnostics: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_ids(self) -> "ExtractionResult":
        _require_unique([r.record_id for r in self.records], "record_id")
        _require_unique([e.evidence_id for e in self.produced_evidence], "evidence_id")
        return self


def _observation_fields(model: BaseModel) -> Iterator[tuple[str, Observation[Any]]]:
    for name in type(model).model_fields:
        value = getattr(model, name)
        if isinstance(value, Observation):
            yield name, value


def iter_observations(result: ExtractionResult) -> Iterator[tuple[str, Observation[Any]]]:
    """Yield ``(field_path, observation)`` for every observation in a result.

    This is the one definition of field paths. The verifier, the scorer and
    review events all address fields this way.
    """
    if result.statement is not None:
        for name, obs in _observation_fields(result.statement):
            yield f"statement/{name}", obs
    for record in result.records:
        base = f"records/{record.record_id}"
        for name, obs in _observation_fields(record):
            yield f"{base}/{name}", obs
        for item in getattr(record, "line_items", []):
            for name, obs in _observation_fields(item):
                yield f"{base}/line_items/{item.line_id}/{name}", obs
        for adjustment in getattr(record, "adjustments", []):
            for name, obs in _observation_fields(adjustment):
                yield f"{base}/adjustments/{adjustment.adjustment_id}/{name}", obs


# --------------------------------------------------------------------------- #
# Layer 4: verification (written by verify and route, never by an adapter)
# --------------------------------------------------------------------------- #

SupportLevel = Literal["anchored", "model_reported", "unsupported", "not_applicable"]
"""``anchored``: the value was matched against evidence the extractor did not author.
``model_reported``: only the extractor's own evidence supports it.
``unsupported``: no usable evidence. ``not_applicable``: nothing to support (absent, derived)."""

Severity = Literal["info", "review", "blocking"]
Route = Literal["clean", "review", "exception"]


class Resolution(Model):
    """The value the system proposes to use for a field, and where it came from.

    The original observation is never changed. It stays in the embedded
    ExtractionResult. ``value`` is the canonical string form.
    """

    value: str | None
    origin: Literal["observed", "derived", "human_corrected", "unresolved"]
    formula_id: str | None = None
    input_fields: list[FieldPath] = Field(default_factory=list)
    correction_event_id: Ident | None = None

    @model_validator(mode="after")
    def _origin_is_explained(self) -> "Resolution":
        if self.origin == "derived" and not (self.formula_id and self.input_fields):
            raise ValueError("a derived value needs a formula_id and its input fields")
        if self.origin != "derived" and (self.formula_id or self.input_fields):
            raise ValueError("only a derived value may carry a formula or input fields")
        if self.origin == "human_corrected" and self.correction_event_id is None:
            raise ValueError("a human-corrected value needs its correction event ID")
        if self.origin != "human_corrected" and self.correction_event_id is not None:
            raise ValueError("only a human-corrected value may name a correction event")
        if self.origin == "unresolved" and self.value is not None:
            raise ValueError("an unresolved field has no value")
        return self


class FieldVerdict(Model):
    support: SupportLevel
    support_rule_id: str | None = None
    supporting_evidence: list[Ident] = Field(default_factory=list)
    """Evidence the verifier itself matched. May differ from what the extractor cited."""
    resolution: Resolution


class CheckResult(Model):
    check_id: str
    rule_version: str
    record_id: Ident | None = None
    status: Literal["pass", "fail", "unverifiable", "not_applicable"]
    reason_code: str | None = None
    """Why the check could not run or did not apply."""
    inputs: list[FieldPath] = Field(default_factory=list)
    observed: str | None = None
    expected: str | None = None
    tolerance: DecimalStr | None = None
    severity: Severity
    explanation: str
    assumptions: list[str] = Field(default_factory=list)


class Flag(Model):
    code: str
    severity: Severity
    record_ids: list[Ident] = Field(default_factory=list)
    fields: list[FieldPath] = Field(default_factory=list)
    evidence_refs: list[Ident] = Field(default_factory=list)
    explanation: str


class RoutingDecision(Model):
    """One routing outcome under one named policy.

    A document carries a decision per policy, so the same extraction can be
    reported under strict provenance-aware routing and under an evidence-neutral
    evaluation policy. ``record_id`` is null for a document-level decision.
    """

    record_id: Ident | None
    policy_id: str
    policy_version: str
    route: Route
    reasons: list[str] = Field(default_factory=list)


class VerifiedDocument(Model):
    schema_version: str = SCHEMA_VERSION
    extraction: ExtractionResult
    evidence_bundle_ids: list[Ident] = Field(default_factory=list)
    """Perception runs whose evidence the verifier was given."""
    rules_version: str
    field_verdicts: dict[FieldPath, FieldVerdict] = Field(default_factory=dict)
    checks: list[CheckResult] = Field(default_factory=list)
    flags: list[Flag] = Field(default_factory=list)
    routings: list[RoutingDecision] = Field(default_factory=list)

    @model_validator(mode="after")
    def _references_exist(self) -> "VerifiedDocument":
        record_ids = {r.record_id for r in self.extraction.records}
        for path in self.field_verdicts:
            parts = path.split("/")
            if parts[0] == "records" and parts[1] not in record_ids:
                raise ValueError(f"verdict refers to an unknown record: {path}")
            if parts[0] == "statement" and self.extraction.statement is None:
                raise ValueError(f"verdict refers to a statement that does not exist: {path}")
        for check in self.checks:
            if check.record_id is not None and check.record_id not in record_ids:
                raise ValueError(f"check refers to an unknown record: {check.record_id}")
        seen: set[tuple[str | None, str]] = set()
        for routing in self.routings:
            if routing.record_id is not None and routing.record_id not in record_ids:
                raise ValueError(f"routing refers to an unknown record: {routing.record_id}")
            key = (routing.record_id, routing.policy_id)
            if key in seen:
                raise ValueError(f"more than one routing for {key}")
            seen.add(key)
        return self


# --------------------------------------------------------------------------- #
# Layer 5: batch reconciliation and review
# --------------------------------------------------------------------------- #


class RecordRef(Model):
    source_id: Ident
    run_id: Ident
    record_id: Ident

    @property
    def key(self) -> str:
        return f"{self.source_id}/{self.run_id}/{self.record_id}"


class CompetingCandidate(Model):
    record: RecordRef
    score: DecimalStr | None = None
    reason: str | None = None


class MatchLink(Model):
    """A relationship between two source records. A proposal is not a confirmation."""

    link_id: Ident
    relation: Literal["payment_of", "duplicate_of", "refund_of", "other"]
    a: RecordRef
    b: RecordRef
    status: Literal["proposed", "ambiguous", "confirmed", "rejected"]
    score: DecimalStr | None = None
    features: dict[str, str] = Field(default_factory=dict)
    competing: list[CompetingCandidate] = Field(default_factory=list)
    policy_id: str
    policy_version: str
    explanation: str | None = None

    @model_validator(mode="after")
    def _two_different_records(self) -> "MatchLink":
        if self.a.key == self.b.key:
            raise ValueError("a link must join two different records")
        return self


class ReviewEntry(Model):
    """One row of the provisional cash-basis review worksheet."""

    entry_id: Ident
    source_records: list[RecordRef] = Field(min_length=1)
    link_ids: list[Ident] = Field(default_factory=list)
    """Every link, of any status, that touches a record in this entry."""
    transaction_kind: Literal["outflow", "inflow", "obligation", "unknown"]
    signed_amount: DecimalStr | None = None
    currency: str | None = None
    entry_date: date | None = None
    date_type: Literal["posting", "document", "unknown"] = "unknown"
    document_date: date | None = None
    posting_date: date | None = None
    description: str | None = None
    payment_state: PaymentState = "unknown"
    account_scope: str | None = None
    route: Route
    routing_policy_id: str
    review_state: Literal["unreviewed", "approved", "rejected", "needs_info"] = "unreviewed"
    posting_eligible: bool = False
    flags: list[str] = Field(default_factory=list)


class SourceFailure(Model):
    """A source that produced no records. It still appears in the batch result."""

    source_id: Ident
    run_id: Ident | None = None
    reason: str


class ReconciliationResult(Model):
    """Links and worksheet projection for one batch.

    Two invariants are enforced here because they are structural, not financial:

    * Every input record appears in exactly one review entry. Nothing is hidden.
    * An entry may hold more than one record only when confirmed links join all
      of them. A proposed, ambiguous or rejected link never merges rows.
    """

    schema_version: str = SCHEMA_VERSION
    batch_id: Ident
    policy_id: str
    policy_version: str
    inputs: list[RecordRef] = Field(default_factory=list)
    failed_sources: list[SourceFailure] = Field(default_factory=list)
    links: list[MatchLink] = Field(default_factory=list)
    entries: list[ReviewEntry] = Field(default_factory=list)
    flags: list[Flag] = Field(default_factory=list)

    @model_validator(mode="after")
    def _no_row_is_suppressed(self) -> "ReconciliationResult":
        input_keys = [r.key for r in self.inputs]
        _require_unique(input_keys, "input record")
        _require_unique([link.link_id for link in self.links], "link_id")
        _require_unique([e.entry_id for e in self.entries], "entry_id")
        links = {link.link_id: link for link in self.links}

        placed: dict[str, str] = {}
        for entry in self.entries:
            for ref in entry.source_records:
                if ref.key in placed:
                    raise ValueError(f"record {ref.key} appears in more than one review entry")
                placed[ref.key] = entry.entry_id
        missing = sorted(set(input_keys) - set(placed))
        if missing:
            raise ValueError(f"input records missing from the worksheet: {missing}")
        unknown = sorted(set(placed) - set(input_keys))
        if unknown:
            raise ValueError(f"worksheet holds records that were not inputs: {unknown}")

        for link in self.links:
            for ref in (link.a, link.b):
                if ref.key not in placed:
                    raise ValueError(f"link {link.link_id} refers to an unknown record")

        for entry in self.entries:
            for link_id in entry.link_ids:
                if link_id not in links:
                    raise ValueError(f"entry {entry.entry_id} names an unknown link: {link_id}")
            members = [r.key for r in entry.source_records]
            if len(members) > 1:
                group = {members[0]}
                confirmed = [links[i] for i in entry.link_ids if links[i].status == "confirmed"]
                grew = True
                while grew:
                    grew = False
                    for link in confirmed:
                        a, b = link.a.key, link.b.key
                        if (a in group) != (b in group) and a in members and b in members:
                            group.update((a, b))
                            grew = True
                if group != set(members):
                    raise ValueError(
                        f"entry {entry.entry_id} groups records that are not all joined by "
                        "confirmed links"
                    )
        return self


class RecordRevision(Model):
    record: RecordRef
    revision: int = Field(ge=0)


class CorrectionEvent(Model):
    event_type: Literal["correction"] = "correction"
    event_id: Ident
    record: RecordRef
    field: FieldPath
    expected_revision: int = Field(ge=0)
    """The record revision the reviewer was looking at. A mismatch makes the event stale."""
    old_value: str | None
    new_value: str | None
    reason: str
    actor: str
    at: UtcDatetime
    policy_version: str


class ApprovalEvent(Model):
    event_type: Literal["approval"] = "approval"
    event_id: Ident
    entry_id: Ident
    action: Literal["approve", "withdraw", "reject", "needs_info"]
    expected_revisions: list[RecordRevision] = Field(min_length=1)
    reason: str | None = None
    actor: str
    at: UtcDatetime
    policy_version: str


class LinkDecisionEvent(Model):
    event_type: Literal["link_decision"] = "link_decision"
    event_id: Ident
    link_id: Ident
    decision: Literal["confirm", "reject"]
    expected_revisions: list[RecordRevision] = Field(min_length=2)
    reason: str | None = None
    actor: str
    at: UtcDatetime
    policy_version: str


ReviewEvent = Annotated[
    CorrectionEvent | ApprovalEvent | LinkDecisionEvent, Field(discriminator="event_type")
]


class RejectedEvent(Model):
    """An event that was not applied. It is kept, with the reason."""

    event: ReviewEvent
    reason_code: Literal["stale_revision", "duplicate_event", "unknown_target", "invalid"]
    detail: str | None = None


class ReviewState(Model):
    """The full state of a batch under review. Events are append-only."""

    schema_version: str = SCHEMA_VERSION
    batch_id: Ident
    documents: list[VerifiedDocument] = Field(default_factory=list)
    reconciliation: ReconciliationResult
    revisions: list[RecordRevision] = Field(default_factory=list)
    applied_events: list[ReviewEvent] = Field(default_factory=list)
    rejected_events: list[RejectedEvent] = Field(default_factory=list)

    @model_validator(mode="after")
    def _consistent(self) -> "ReviewState":
        if self.reconciliation.batch_id != self.batch_id:
            raise ValueError("reconciliation belongs to a different batch")
        _require_unique([r.record.key for r in self.revisions], "record revision")
        _require_unique([e.event_id for e in self.applied_events], "applied event_id")
        return self


# --------------------------------------------------------------------------- #
# Serialisation helpers
# --------------------------------------------------------------------------- #

TOP_LEVEL_MODELS: dict[str, type[Model]] = {
    "source_document": SourceDocument,
    "evidence_bundle": EvidenceBundle,
    "extraction_result": ExtractionResult,
    "verified_document": VerifiedDocument,
    "reconciliation_result": ReconciliationResult,
    "review_state": ReviewState,
}


def canonical_json(model: Model) -> bytes:
    """Deterministic JSON bytes: sorted keys, no extra whitespace, UTF-8."""
    payload = model.model_dump(mode="json")
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return text.encode("utf-8")


def canonical_sha256(model: Model) -> str:
    return hashlib.sha256(canonical_json(model)).hexdigest()


def export_json_schemas() -> dict[str, dict[str, Any]]:
    """JSON Schema for each top-level contract, keyed by its short name."""
    return {name: cls.model_json_schema() for name, cls in TOP_LEVEL_MODELS.items()}
