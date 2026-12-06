"""Conservative one-to-one batch reconciliation and the worksheet projection.

Pure functions: no model calls, no clock, no random IDs. Link, entry and batch
IDs are hashes of the record keys they stand for, so the same batch gives the
same output in any input order.

The only relation proposed here is ``payment_of`` between a sales record
(receipt or invoice) and a bank line. A proposal is an annotation: every record
keeps its own row until a human confirms the link (D009). This module never
emits a confirmed link.

Date distance is scored, not used as a filter. A same-amount pair with real
support (merchant tokens or a document reference) is surfaced at any date gap up
to an outer limit; a gap outside the normal window, a bank date before the
document date, an ambiguous or a missing date is named on the link
(``date_check``) and flagged on both records. The link feature
``document_role`` says whether the document is an obligation the bank line would
pay (an unpaid or state-unknown invoice) or a record of the same payment.

A row touched by a proposed or ambiguous link routes ``review`` at best and is
never posting-eligible until a person confirms or rejects the link; otherwise both
rows of one payment could be approved and posted.

``review`` and ``export`` reuse the record views and the projection below, so a
worksheet row means the same thing before and after review.
"""

import hashlib
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from intake_engine.schema import (
    AddRecordEvent,
    BankLineRecord,
    CompetingCandidate,
    CorrectionEvent,
    Flag,
    MatchLink,
    ReconciliationResult,
    RecordlessSource,
    RecordRef,
    ReviewEntry,
    VerifiedDocument,
)

POLICY_VERSION = "0.3.0"
PENDING_LINK_STATUSES = frozenset({"proposed", "ambiguous"})
"""Link statuses that await a human decision."""
PENDING_LINK_FLAGS = frozenset({"PROPOSED_LINK", "AMBIGUOUS_LINK"})
"""Entry flags set exactly when a pending link touches the entry. Such an entry
routes ``review`` at best and is never posting-eligible."""
PROPOSED_LEAD = "Only supported candidate for both records. Awaiting human confirmation."
"""First sentence of a proposed link's explanation; the date and attribution notes follow."""


@dataclass(frozen=True)
class ReconcileConfig:
    """Matching thresholds. Untuned starting values, not measured ones.

    The contract stores only the policy ID and version, so a caller that changes
    a threshold should also change ``policy_version`` and pass the same config to
    ``review``.
    """

    date_window_min_days: int = 0
    date_window_max_days: int = 7
    """The normal window: bank date minus document date, inclusive. It must contain 0.
    Inside it the date adds to the score; outside it the pair is still surfaced
    when supported, with a named date warning. Untuned default."""
    date_outer_limit_days: int = 45
    """A supported pair is surfaced up to this many days either side of the
    document date; beyond it, the pair is dropped. Untuned default."""
    date_conflict_penalty: Decimal = Decimal("0.05")
    """Subtracted from the score when the gap is outside the normal window. Untuned default."""
    min_merchant_overlap: Decimal = Decimal("0.6")
    """Share of the merchant's name tokens that must appear in the bank description."""
    close_margin: Decimal = Decimal("0.15")
    """A rival scoring no more than this below a candidate counts as close."""
    policy_version: str = POLICY_VERSION
    batch_id: str | None = None
    """Derived from the documents when not given."""

    def __post_init__(self) -> None:
        if not self.date_window_min_days <= 0 <= self.date_window_max_days:
            raise ValueError("the date window must contain 0")
        furthest = max(-self.date_window_min_days, self.date_window_max_days)
        if self.date_outer_limit_days < furthest:
            raise ValueError("date_outer_limit_days must cover the date window")
        if self.date_conflict_penalty < 0:
            raise ValueError("date_conflict_penalty cannot be negative")
        if not Decimal(0) < self.min_merchant_overlap <= Decimal(1):
            raise ValueError("min_merchant_overlap must be above 0 and at most 1")
        if self.close_margin < 0:
            raise ValueError("close_margin cannot be negative")


def stable_id(prefix: str, *parts: str) -> str:
    digest = hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()
    return f"{prefix}-{digest[:20]}"


# --------------------------------------------------------------------------- record views

_DECIMAL_RE = re.compile(r"-?\d+(\.\d+)?")
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_CURRENCY_RE = re.compile(r"[A-Z]{3}")


@dataclass(frozen=True)
class Value:
    """The current value of one field as a canonical string, and where it came from."""

    value: str | None = None
    origin: str = "unresolved"
    """``observed``, ``derived``, ``human_corrected``, ``assumed`` or ``unresolved``."""


UNRESOLVED = Value()


def _text_of(value: object) -> str:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


@dataclass(frozen=True)
class RecordView:
    """One record as it currently stands: extraction, verdicts and human changes."""

    ref: RecordRef
    record: object
    document: VerifiedDocument
    corrections: Mapping[str, CorrectionEvent] = field(default_factory=dict)
    """Applied corrections to this record, latest per field path."""

    @property
    def added(self) -> bool:
        return self.ref.origin == "human_added"

    @property
    def is_bank(self) -> bool:
        return isinstance(self.record, BankLineRecord)

    def _assumption(self, kind: str, path: str) -> str | None:
        for item in self.document.assumptions:
            if item.kind != kind:
                continue
            if not item.record_ids and not item.fields:
                return item.value
            # A human-added record never inherits an assumption by a matching ID.
            if not self.added and (self.ref.record_id in item.record_ids or path in item.fields):
                return item.value
        return None

    def _resolve(self, path: str, observation: object | None) -> Value:
        """Verdict first, then the observation. A human-added record has no verdicts."""
        if self.added:
            event = self.corrections.get(path)
            if event is not None:
                return Value(event.new_value, "human_corrected")
        else:
            verdict = self.document.field_verdicts.get(path)
            if verdict is not None:
                resolution = verdict.resolution
                return Value(resolution.value, resolution.origin)
        if observation is None or observation.status != "read" or observation.value is None:
            return UNRESOLVED
        origin = "human_corrected" if self.added else "observed"
        return Value(_text_of(observation.value), origin)

    def statement(self, name: str) -> Value:
        context = self.document.extraction.statement
        if context is None:
            return UNRESOLVED
        path = f"statement/{name}"
        verdict = self.document.field_verdicts.get(path)
        if verdict is not None:
            return Value(verdict.resolution.value, verdict.resolution.origin)
        observation = getattr(context, name)
        if observation.status != "read" or observation.value is None:
            return UNRESOLVED
        return Value(_text_of(observation.value), "observed")

    def get(self, name: str) -> Value:
        observation = getattr(self.record, name, None)
        if observation is None:
            return UNRESOLVED
        path = f"records/{self.ref.record_id}/{name}"
        value = self._resolve(path, observation)
        if name != "currency" or value.value is not None or value.origin == "human_corrected":
            return value
        assumed = self._assumption("currency", path)
        if assumed is not None:
            return Value(assumed, "assumed")
        if self.is_bank and observation.status == "absent" and not self._currency_rejected():
            return self.statement("currency")
        return value

    def _currency_rejected(self) -> bool:
        """The verifier's currency check failed for this record: inherit nothing."""
        return any(
            check.check_id == "CURRENCY"
            and check.status == "fail"
            and check.record_id == self.ref.record_id
            for check in self.document.checks
        )

    def amount(self, name: str) -> Decimal | None:
        text = self.get(name).value
        return Decimal(text) if text is not None and _DECIMAL_RE.fullmatch(text) else None

    def day(self, name: str) -> date | None:
        text = self.get(name).value
        if text is None or not _DATE_RE.fullmatch(text):
            return None
        try:
            return date.fromisoformat(text)
        except ValueError:
            return None

    def date_candidates(self, name: str) -> tuple[date, ...]:
        """The readings of an ambiguous date whose value is unresolved. None is chosen.

        Empty when the date has a value, or when a human set the field.
        """
        observation = getattr(self.record, name, None)
        if observation is None or self.day(name) is not None:
            return ()
        path = f"records/{self.ref.record_id}/{name}"
        if self.added:
            if path in self.corrections:
                return ()
        else:
            verdict = self.document.field_verdicts.get(path)
            if verdict is not None and verdict.resolution.origin == "human_corrected":
                return ()
        normalization = observation.normalization
        if normalization is None or normalization.outcome != "ambiguous":
            return ()
        found = set()
        for text in normalization.candidates:
            if _DATE_RE.fullmatch(text):
                try:
                    found.add(date.fromisoformat(text))
                except ValueError:
                    continue
        return tuple(sorted(found))

    def currency(self) -> str | None:
        text = self.get("currency").value
        return text if text is not None and _CURRENCY_RE.fullmatch(text) else None

    def text(self, name: str) -> str | None:
        text = self.get(name).value
        return text if text is not None and text.strip() else None

    def declared_scope(self) -> str | None:
        """The client or account scope an authority declared for this record, if any."""
        return self._assumption("account_scope", f"records/{self.ref.record_id}")


def build_views(
    documents: Sequence[VerifiedDocument], applied_events: Sequence[object] = ()
) -> list[RecordView]:
    """Every record of a batch in report order: extracted by source, then human-added."""
    ordered = sorted(documents, key=lambda d: (d.extraction.source_id, d.extraction.run.run_id))
    corrections: dict[str, dict[str, CorrectionEvent]] = {}
    for event in applied_events:
        if isinstance(event, CorrectionEvent):
            corrections.setdefault(event.record.key, {})[event.field] = event
    views = []
    for document in ordered:
        extraction = document.extraction
        for record in extraction.records:
            ref = RecordRef(
                source_id=extraction.source_id,
                run_id=extraction.run.run_id,
                record_id=record.record_id,
            )
            views.append(RecordView(ref, record, document, corrections.get(ref.key, {})))
    by_source: dict[str, VerifiedDocument] = {}
    for document in ordered:
        by_source.setdefault(document.extraction.source_id, document)
    for event in applied_events:
        if isinstance(event, AddRecordEvent):
            ref = event.ref
            views.append(
                RecordView(
                    ref, event.record, by_source[event.source_id], corrections.get(ref.key, {})
                )
            )
    return views


# --------------------------------------------------------------------------- text matching

_NAME_STOPWORDS = frozenset(
    "and the co company inc llc ltd limited corp corporation plc gmbh".split()
)


def _tokens(text: str | None) -> list[str]:
    if not text:
        return []
    decomposed = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    plain = plain.casefold().replace("'", "").replace("’", "")
    return re.findall(r"[^\W_]+", plain)


def _name_tokens(text: str | None) -> set[str]:
    return set(_tokens(text)) - _NAME_STOPWORDS


def _reference_in(reference: str | None, bank: RecordView) -> bool:
    """Whole-token match of a document reference of useful length that holds a digit."""
    wanted = _tokens(reference)
    joined = "".join(wanted)
    if len(joined) < 4 or not any(c.isdigit() for c in joined):
        return False
    if "".join(_tokens(bank.text("reference"))) == joined:
        return True
    # Whole tokens, compared with separators removed: a bank narrative often drops
    # the hyphen or space a document prints inside its reference.
    found = _tokens(bank.text("description"))
    for start in range(len(found)):
        run = ""
        for token in found[start:]:
            run += token
            if run == joined:
                return True
            if not joined.startswith(run):
                break
    return False


def _card_feature(sale: RecordView, bank: RecordView) -> str:
    last4 = sale.text("card_last4")
    if last4 is None:
        return "unavailable"
    on_line = bank.text("card_last4")
    if on_line is not None:
        return "match" if on_line == last4 else "mismatch"
    return "match" if last4 in _tokens(bank.text("description")) else "unavailable"


# --------------------------------------------------------------------------- one-to-one scope


@dataclass(frozen=True)
class _Scope:
    """Whether one record may take part in automatic one-to-one matching."""

    flags: tuple[str, ...]
    linkable: bool
    amounts: Mapping[Decimal, str]
    """Positive amounts a counterpart could equal, mapped to the field they come from."""
    match_amount: Decimal | None
    match_field: str
    cash: bool = False
    """Paid in cash: never linked, never a rival, but a same-amount bank line is flagged."""


def _paid_in_cash(view: RecordView) -> bool:
    """Payment method cash, or tendered and change both printed with no non-cash method."""
    method = view.text("payment_method")
    if method == "cash":
        return True
    if method in ("card", "transfer", "split"):
        return False
    return view.amount("tendered") is not None and view.amount("change") is not None


_PAYMENT_WORDING = re.compile(r"\b(paid|payment|received|settled|tendered)\b", re.IGNORECASE)
"""Wording that states a payment. A charge, a total or an amount due does not."""


def payment_established(view: RecordView) -> bool:
    """Whether a "paid" reading of a document rests on something that states a payment.

    The payment state is the reader's interpretation of a cited phrase, and a phrase
    that only names a charge or an amount has been read as "paid" on some runs and as
    unknown on others. A document counts as paid only when a person said so, when a
    payment method, card, tender or change was read from it, or when the cited phrase
    itself states a payment. Otherwise its payment state is unknown: it is not a cash
    movement on its own, and a bank line may still be confirmed as its payment.
    """
    if view.get("payment_state").origin == "human_corrected":
        return True
    if view.text("payment_method") is not None or view.text("card_last4") is not None:
        return True
    if view.amount("tendered") is not None or view.amount("change") is not None:
        return True
    observation = getattr(view.record, "payment_state", None)
    return bool(_PAYMENT_WORDING.search(getattr(observation, "raw_text", None) or ""))


def payment_state_of(view: RecordView) -> str | None:
    """The payment state reconciliation works with: "paid" only when established."""
    state = view.text("payment_state")
    if state == "paid" and not payment_established(view):
        return None
    return state


# A currency that is not printed does not stop a candidate from being shown. Real
# receipts and bank excerpts often print none, and hiding the relationship would
# hide a possible double count. The link carries a warning instead.
_LINK_WARNING_ONLY = frozenset({"CURRENCY_UNRESOLVED"})


def _sales_scope(view: RecordView) -> _Scope:
    total, paid = view.amount("total"), view.amount("amount_paid")
    due = view.amount("amount_due")
    state, method = view.text("payment_state"), view.text("payment_method")
    cash = _paid_in_cash(view)
    other_roles = {a.role for a in view.record.additional_amounts}
    flags: set[str] = set()

    if method == "split":
        flags.add("SPLIT_PAYMENT")
    if state == "partially_paid" or "deposit" in other_roles:
        flags.add("PARTIAL_PAYMENT")
    if total is not None:
        for part in (paid, due):
            if part is not None and 0 < part < total:
                flags.add("PARTIAL_PAYMENT")
            if part is not None and part > total >= 0:
                flags.add("PAYMENT_AMOUNTS_INCONSISTENT")
        if state == "paid" and paid == 0 and total > 0:
            flags.add("PAYMENT_AMOUNTS_INCONSISTENT")
    if any(a is not None and a < 0 for a in (total, paid, due)):
        flags.add("REFUND_OR_CREDIT")

    use_paid = paid is not None and paid != 0
    match_field = "amount_paid" if use_paid else "total"
    match_amount = paid if use_paid else total
    if match_amount is None and due is not None:
        # An invoice may state its amount only as the amount due, with no total.
        match_field, match_amount = "amount_due", due
    if match_amount is None:
        flags.add("AMOUNT_UNRESOLVED")
    elif match_amount == 0:
        flags.add("ZERO_AMOUNT")
    if view.currency() is None:
        flags.add("CURRENCY_UNRESOLVED")
    if "charged_in_other_currency" in other_roles:
        flags.add("CURRENCY_AMBIGUOUS")

    linkable = not flags - _LINK_WARNING_ONLY and not cash
    amounts: dict[Decimal, str] = {}
    if cash:
        flags.add("CASH_NO_BANK_MATCH_EXPECTED")
    if "REFUND_OR_CREDIT" not in flags:
        stated = [(total, "total"), (paid, "amount_paid")]
        if total is None:
            stated.append((due, "amount_due"))
        for amount, name in stated:
            if amount is not None and amount > 0:
                amounts.setdefault(amount, name)
    return _Scope(tuple(sorted(flags)), linkable, amounts, match_amount, match_field, cash)


def _bank_scope(view: RecordView) -> _Scope:
    amount = view.amount("amount")
    flags: set[str] = set()
    if amount is None:
        flags.add("AMOUNT_UNRESOLVED")
    elif amount > 0:
        flags.add("BANK_CREDIT")
    elif amount == 0:
        flags.add("ZERO_AMOUNT")
    if view.currency() is None:
        flags.add("CURRENCY_UNRESOLVED")
    debit = amount.copy_negate() if amount is not None and amount < 0 else None
    amounts = {} if debit is None else {debit: "amount"}
    return _Scope(tuple(sorted(flags)), not flags - _LINK_WARNING_ONLY, amounts, debit, "amount")


def _scope(view: RecordView) -> _Scope:
    return _bank_scope(view) if view.is_bank else _sales_scope(view)


# --------------------------------------------------------------------------- dates

_DATE_FLAGS = {
    "bank_before_document": "DATE_CONFLICT_BANK_BEFORE_DOCUMENT",
    "gap_exceeds_window": "DATE_GAP_EXCEEDS_WINDOW",
    "document_date_ambiguous": "DATE_AMBIGUOUS_FOR_LINK",
    "date_unavailable": "DATE_UNAVAILABLE_FOR_LINK",
}


def _days(count: int) -> str:
    return f"{abs(count)} day" if abs(count) == 1 else f"{abs(count)} days"


def _relative(gap: int) -> str:
    """Where the bank date falls relative to the document date, in words."""
    if gap == 0:
        return "the same day as"
    return f"{_days(gap)} {'after' if gap > 0 else 'before'}"


@dataclass(frozen=True)
class _Dates:
    """The date relation of a sale and a bank line. Never resolves an ambiguous date."""

    check: str
    """in_window, bank_before_document, gap_exceeds_window, document_date_ambiguous or
    date_unavailable."""
    document_day: date | None
    bank_day: date | None
    candidates: tuple[date, ...]
    readings: tuple[tuple[date, int], ...]
    """Each usable document date with the bank date minus it, in days."""

    def inside(self, config: ReconcileConfig) -> list[date]:
        low, high = config.date_window_min_days, config.date_window_max_days
        return [day for day, gap in self.readings if low <= gap <= high]

    def beyond_outer_limit(self, config: ReconcileConfig) -> bool:
        limit = config.date_outer_limit_days
        return bool(self.readings) and all(abs(gap) > limit for _, gap in self.readings)

    def sentence(self, config: ReconcileConfig) -> str:
        low, high = config.date_window_min_days, config.date_window_max_days
        window = f"the normal {low}..{high} day window"
        if self.check in ("in_window", "bank_before_document", "gap_exceeds_window"):
            gap = self.readings[0][1]
            where = (
                f"bank date {self.bank_day} is {_relative(gap)} the document date "
                f"{self.document_day}"
            )
            if self.check == "in_window":
                return f"Dates: {where}, inside {window}."
            if self.check == "bank_before_document":
                return (
                    f"Date conflict: {where} ({gap} days apart). This can happen, for "
                    "example when a receipt is dated or printed later, but needs review."
                )
            return (
                f"Date gap: {where}, outside {window} "
                f"(outer limit {config.date_outer_limit_days} days)."
            )
        if self.check == "document_date_ambiguous":
            readings = ", ".join(str(day) for day in self.candidates)
            if self.bank_day is None:
                return (
                    f"Document date is ambiguous (readings {readings}) and the bank line has "
                    "no date, so no gap can be computed."
                )
            gaps = "; ".join(
                f"reading {day} puts bank date {self.bank_day} {_relative(gap)} it"
                for day, gap in self.readings
            )
            inside = self.inside(config)
            if len(inside) == 1:
                hint = (
                    f" Only the reading {inside[0]} falls inside {window}: a hint for the "
                    "reviewer, not a resolution of the date."
                )
            elif inside:
                hint = f" More than one reading falls inside {window}."
            else:
                hint = f" No reading falls inside {window}."
            return f"Document date is ambiguous and is not resolved here: {gaps}.{hint}"
        missing = []
        if self.document_day is None:
            missing.append("the document date is missing or unreadable")
        if self.bank_day is None:
            missing.append("the bank line has no date")
        return f"Date gap cannot be checked: {' and '.join(missing)}."


def _dates(sale: RecordView, bank: RecordView, config: ReconcileConfig) -> _Dates:
    document_day = sale.day("document_date")
    bank_day = bank.day("posting_date") or bank.day("transaction_date")
    candidates = () if document_day else sale.date_candidates("document_date")
    days = (document_day,) if document_day else candidates
    readings = tuple((d, (bank_day - d).days) for d in days) if bank_day else ()
    if document_day and bank_day:
        gap = readings[0][1]
        if gap < config.date_window_min_days:
            check = "bank_before_document"
        elif gap > config.date_window_max_days:
            check = "gap_exceeds_window"
        else:
            check = "in_window"
    elif candidates:
        check = "document_date_ambiguous"
    else:
        check = "date_unavailable"
    return _Dates(check, document_day, bank_day, candidates, readings)


# --------------------------------------------------------------------------- candidates


@dataclass(frozen=True)
class _Candidate:
    sale: RecordView
    bank: RecordView
    score: Decimal
    features: Mapping[str, str]
    linkable: bool
    """Both sides in scope and something besides the amount supports the pair."""
    passes: bool
    """Linkable and attribution does not conflict. A date warning does not block."""
    reason: str
    """What is wrong with the pair, for a rival's entry in ``competing``."""
    problems: str
    """Only what keeps the pair from being proposed on its own."""
    notes: str
    """Plain sentences on dates, attribution and what the link would mean."""
    cash: bool = False


def _attribution(sale: RecordView, bank: RecordView) -> tuple[str, str]:
    party_text = sale.text("bill_to") or sale.text("payer")
    owner_text = bank.statement("account_owner").value
    party, owner = _name_tokens(party_text), _name_tokens(owner_text)
    if party and owner:
        if party & owner:
            return "consistent", ""
        return "conflict", (
            f"Attribution conflict: the billed party ({party_text}) differs from the account "
            f"owner ({owner_text}). Not resolved here."
        )
    if not owner:
        return "owner_unknown", (
            "Attribution unresolved: the statement does not name the account owner, so whose "
            "payment this is has not been checked."
        )
    return "party_not_stated", ""


def _document_role(sale: RecordView) -> tuple[str, str]:
    state = payment_state_of(sale)
    if sale.record.record_type == "invoice" and state != "paid":
        return "obligation", (
            "The invoice is an obligation, not a cash movement; the bank line would be its "
            "payment. Both stay separate rows until a human confirms."
        )
    if state == "paid":
        return "payment_record", (
            "Both records describe one payment: summing both rows would count it twice "
            "until a human confirms the link."
        )
    return "payment_state_unknown", (
        "The document does not say it was paid; the bank line may be its payment. Both "
        "rows are kept until a human confirms."
    )


def _evaluate(
    sale: RecordView,
    bank: RecordView,
    scopes: Mapping[str, _Scope],
    config: ReconcileConfig,
    pair_flags: dict[str, set[str]],
) -> _Candidate | None:
    sale_scope, bank_scope = scopes[sale.ref.key], scopes[bank.ref.key]
    debit = bank_scope.match_amount
    if debit is None or not sale_scope.amounts:
        return None

    merchant = _name_tokens(sale.text("merchant"))
    shared = merchant & set(_tokens(bank.text("description")))
    overlap = Decimal(len(shared)) / Decimal(len(merchant)) if merchant else Decimal(0)
    merchant_ok = bool(merchant) and overlap >= config.min_merchant_overlap
    reference_ok = _reference_in(sale.text("document_ref"), bank)
    card = _card_feature(sale, bank)
    supported = (merchant_ok or reference_ok) and card != "mismatch"

    def mark(code: str) -> None:
        pair_flags.setdefault(sale.ref.key, set()).add(code)
        pair_flags.setdefault(bank.ref.key, set()).add(code)

    # Date distance is a feature. A supported pair survives any gap up to the outer
    # limit; a pair with nothing but the amount must sit inside the normal window.
    dates = _dates(sale, bank, config)
    if dates.beyond_outer_limit(config):
        return None
    if not supported and dates.readings and not dates.inside(config):
        return None

    if debit not in sale_scope.amounts:
        if reference_ok:
            mark("REFERENCE_AMOUNT_MISMATCH")
        return None
    sale_currency, bank_currency = sale.currency(), bank.currency()
    if sale_currency and bank_currency and sale_currency != bank_currency:
        if supported:
            mark("CURRENCY_MISMATCH")
        return None
    scopes_declared = (sale.declared_scope(), bank.declared_scope())
    if all(scopes_declared) and scopes_declared[0] != scopes_declared[1]:
        if supported:
            mark("CROSS_SCOPE_AMOUNT_MATCH")
        return None

    attribution, attribution_note = _attribution(sale, bank)
    role, role_note = _document_role(sale)

    score = Decimal("0.40") + Decimal("0.35") * overlap
    if dates.check == "in_window":
        furthest = max(-config.date_window_min_days, config.date_window_max_days)
        distance = Decimal(abs(dates.readings[0][1])) / Decimal(furthest + 1)
        score += Decimal("0.15") * (1 - distance)
    elif dates.check in ("bank_before_document", "gap_exceeds_window"):
        score -= config.date_conflict_penalty
    if reference_ok:
        score += Decimal("0.07")
    if card == "match":
        score += Decimal("0.03")
    score = score.quantize(Decimal("0.0001"))

    warnings = []
    if dates.check != "in_window":
        warnings.append(_DATE_FLAGS[dates.check])
    if attribution == "conflict":
        warnings.append("ATTRIBUTION_CONFLICT")
    elif attribution == "owner_unknown":
        warnings.append("ATTRIBUTION_UNRESOLVED")

    if not (sale_currency and bank_currency):
        warnings.append("CURRENCY_UNRESOLVED_FOR_LINK")

    exact = dates.document_day is not None and dates.readings
    features = {
        "amount": "exact",
        "amount_basis": sale_scope.amounts[debit],
        "currency": sale_currency if sale_currency and bank_currency else "unresolved",
        "date_check": dates.check,
        "document_date": (
            str(dates.document_day)
            if dates.document_day
            else ("ambiguous" if dates.candidates else "unavailable")
        ),
        "bank_date": str(dates.bank_day) if dates.bank_day else "unavailable",
        "days_apart": str(dates.readings[0][1]) if exact else "unavailable",
        "date_window_days": f"{config.date_window_min_days}..{config.date_window_max_days}",
        "date_outer_limit_days": str(config.date_outer_limit_days),
        "merchant_token_overlap": format(overlap.quantize(Decimal("0.01")), "f"),
        "merchant_tokens_matched": " ".join(sorted(shared)),
        "reference": "match" if reference_ok else "no_match",
        "card_last4": card,
        "attribution": attribution,
        "document_role": role,
        "warnings": " ".join(warnings),
    }
    if dates.candidates:
        features["document_date_candidates"] = " ".join(str(d) for d in dates.candidates)
        features["days_apart_candidates"] = (
            " ".join(f"{day}:{gap}" for day, gap in dates.readings) or "unavailable"
        )

    in_scope = sale_scope.linkable and bank_scope.linkable and debit == sale_scope.match_amount
    linkable = in_scope and supported
    passes = linkable and attribution != "conflict"
    problems = []
    if sale_scope.cash:
        problems.append("paid in cash; no bank match expected")
    elif not in_scope:
        problems.append("a record is outside one-to-one scope")
    if card == "mismatch":
        problems.append("card suffix differs")
    if not (merchant_ok or reference_ok):
        problems.append("same amount, no merchant or reference support")
    if attribution == "conflict":
        problems.append("account owner and billed party differ")
    date_problem = [] if dates.check == "in_window" else [f"date: {dates.check}"]
    reason = "; ".join(problems + date_problem) or "same amount, supported, inside the date window"
    currency_note = (
        ""
        if sale_currency and bank_currency
        else "A currency is not printed on at least one of the two records, "
        "so the amounts match only as numbers."
    )
    notes = " ".join(
        n for n in (dates.sentence(config), currency_note, attribution_note, role_note) if n
    )
    if linkable:
        for code in warnings:
            mark(code)
    return _Candidate(
        sale,
        bank,
        score,
        features,
        linkable,
        passes,
        reason,
        "; ".join(problems),
        notes,
        cash=sale_scope.cash,
    )


@dataclass(frozen=True)
class Analysis:
    links: list[MatchLink]
    """Proposed and ambiguous links only."""
    record_flags: Mapping[str, tuple[str, ...]]
    """Matching flags per record key."""


def link_id_for(a: RecordRef, b: RecordRef) -> str:
    return stable_id("lk", *sorted((a.key, b.key)))


def analyse(
    views: Sequence[RecordView],
    *,
    policy_id: str,
    config: ReconcileConfig,
    locked: frozenset[str] = frozenset(),
    excluded: frozenset[frozenset[str]] = frozenset(),
) -> Analysis:
    """Find links among records.

    ``locked`` holds records already joined by a human confirmation; they are
    neither proposed nor counted as rivals. ``excluded`` holds pairs a human
    rejected.
    """
    scopes = {v.ref.key: _scope(v) for v in views}
    pair_flags: dict[str, set[str]] = {}
    open_views = [v for v in views if v.ref.key not in locked]
    sales = sorted((v for v in open_views if not v.is_bank), key=lambda v: v.ref.key)
    banks = sorted((v for v in open_views if v.is_bank), key=lambda v: v.ref.key)

    candidates: list[_Candidate] = []
    for sale in sales:
        for bank in banks:
            if frozenset((sale.ref.key, bank.ref.key)) in excluded:
                continue
            found = _evaluate(sale, bank, scopes, config, pair_flags)
            if found is not None:
                candidates.append(found)

    by_record: dict[str, list[_Candidate]] = {}
    for item in candidates:
        by_record.setdefault(item.sale.ref.key, []).append(item)
        by_record.setdefault(item.bank.ref.key, []).append(item)

    links = []
    for item in candidates:
        if not item.linkable:
            continue
        rivals = [
            other
            for key in (item.sale.ref.key, item.bank.ref.key)
            for other in by_record[key]
            if other is not item and not other.cash
        ]
        close = [r for r in rivals if r.score >= item.score - config.close_margin]
        unique = item.passes and not close and not any(r.passes for r in rivals)
        competing = []
        for rival in rivals:
            shares_sale = rival.sale.ref.key == item.sale.ref.key
            other = rival.bank if shares_sale else rival.sale
            competing.append(
                CompetingCandidate(record=other.ref, score=rival.score, reason=rival.reason)
            )
        competing.sort(key=lambda c: (-c.score, c.record.key))
        if unique:
            lead = PROPOSED_LEAD
        elif rivals:
            lead = f"Not the only plausible candidate: {len(rivals)} competing."
            if item.problems:
                lead = f"{lead} Also: {item.problems}."
        else:
            lead = f"Cannot be proposed on its own: {item.problems}."
        explanation = f"{lead} {item.notes}"
        links.append(
            MatchLink(
                link_id=link_id_for(item.sale.ref, item.bank.ref),
                relation="payment_of",
                a=item.sale.ref,
                b=item.bank.ref,
                status="proposed" if unique else "ambiguous",
                score=item.score,
                features=dict(item.features),
                competing=competing,
                policy_id=policy_id,
                policy_version=config.policy_version,
                explanation=explanation,
            )
        )

    linked = {key for link in links for key in link.pair}
    record_flags = {}
    for view in views:
        key = view.ref.key
        flags = set(scopes[key].flags) | pair_flags.get(key, set())
        if key not in linked and any(not c.linkable for c in by_record.get(key, [])):
            flags.add("UNLINKED_SAME_AMOUNT")
        record_flags[key] = tuple(sorted(flags))
    links.sort(key=lambda link: (link.a.key, link.b.key))
    return Analysis(links, record_flags)


def confirmed_records(links: Sequence[MatchLink]) -> frozenset[str]:
    return frozenset(key for link in links if link.status == "confirmed" for key in link.pair)


def rejected_pairs(links: Sequence[MatchLink]) -> frozenset[frozenset[str]]:
    return frozenset(link.pair for link in links if link.status == "rejected")


# --------------------------------------------------------------------------- worksheet

_ROUTE_RANK = {"clean": 0, "review": 1, "exception": 2}


def _worst(routes: Sequence[str]) -> str:
    return max(routes, key=_ROUTE_RANK.__getitem__)


def _source_flags(view: RecordView, duplicated: frozenset[str]) -> set[str]:
    extraction = view.document.extraction
    flags = set()
    if view.added:
        flags.add("HUMAN_ADDED_RECORD")
    else:
        for item in view.document.flags:
            if not item.record_ids or view.ref.record_id in item.record_ids:
                flags.add(item.code)
        if extraction.records_complete != "complete":
            flags.add("SOURCE_POSSIBLY_INCOMPLETE")
        if extraction.errors:
            flags.add("SOURCE_HAS_ERRORS")
    if extraction.content_sha256 in duplicated:
        flags.add("DUPLICATE_SOURCE_BYTES")
    if view.corrections:
        flags.add("HUMAN_CORRECTED")
    return flags


def _route(view: RecordView, policy_id: str) -> tuple[str, set[str]]:
    """The policy's decision for a record, never better than its document's decision.

    A corrected extracted record carries the decision of its re-verified document
    (review re-verifies on every correction). A human-added record has no evidence
    and no verification, so it routes ``review`` at best.
    """
    flags: set[str] = set()
    if view.added:
        route = "review"
    else:
        own = document = None
        for decision in view.document.routings:
            if decision.policy_id != policy_id:
                continue
            if decision.record_id == view.ref.record_id:
                own = decision.route
            elif decision.record_id is None:
                document = decision.route
        if own is None:
            own = "exception"
            flags.add("ROUTING_MISSING")
        route = _worst([own, document or own])
    if view.added:
        route = _worst([route, "review"])
    return route, flags


@dataclass(frozen=True)
class Cells:
    """The projected values of one worksheet row, each with its origin."""

    transaction_kind: str
    payment_state: str
    amount: Value
    """Signed cash movement. Unresolved when no movement can be asserted."""
    currency: Value
    document_date: Value
    posting_date: Value
    counterparty: Value
    description: str | None
    account_scope: str | None


def _typed(view: RecordView, name: str, parsed: object) -> Value:
    return view.get(name) if parsed is not None else UNRESOLVED


def _single_cells(view: RecordView) -> Cells:
    scope = _scope(view)
    currency = _typed(view, "currency", view.currency())
    account = view.declared_scope()
    if view.is_bank:
        amount = view.amount("amount")
        kind = "unknown"
        if amount is not None and amount != 0:
            kind = "outflow" if amount < 0 else "inflow"
        return Cells(
            transaction_kind=kind,
            payment_state="paid" if kind == "outflow" else "unknown",
            amount=_typed(view, "amount", amount),
            currency=currency,
            document_date=UNRESOLVED,
            posting_date=_typed(view, "posting_date", view.day("posting_date")),
            counterparty=_typed(view, "description", view.text("description")),
            description=view.text("description"),
            account_scope=account or view.statement("account_id").value,
        )

    state = payment_state_of(view)
    if state not in ("paid", "unpaid", "partially_paid"):
        state = "unknown"
    blocked = {"REFUND_OR_CREDIT", "CURRENCY_AMBIGUOUS"} & set(scope.flags)
    partial = "PARTIAL_PAYMENT" in scope.flags
    inconsistent = "PAYMENT_AMOUNTS_INCONSISTENT" in scope.flags
    signed = UNRESOLVED
    if "REFUND_OR_CREDIT" in scope.flags:
        kind = "unknown"
    elif state in ("unpaid", "partially_paid") or partial:
        kind = "obligation"
    elif state == "paid":
        kind = "outflow"
        # An amount still due is an obligation. It is never exported as cash paid,
        # whatever the payment state says.
        movement = scope.match_amount if scope.match_field != "amount_due" else None
        if not blocked and not inconsistent and movement is not None:
            source = view.get(scope.match_field)
            signed = Value(format(scope.match_amount.copy_negate(), "f"), source.origin)
    else:
        kind = "unknown"
    merchant, reference = view.text("merchant"), view.text("document_ref")
    return Cells(
        transaction_kind=kind,
        payment_state=state,
        amount=signed,
        currency=currency,
        document_date=_typed(view, "document_date", view.day("document_date")),
        posting_date=UNRESOLVED,
        counterparty=_typed(view, "merchant", merchant),
        description=" ".join(p for p in (merchant, reference) if p) or None,
        account_scope=account,
    )


def project_cells(members: Sequence[RecordView]) -> Cells:
    """Values for a row. A confirmed sale and bank line take cash facts from the bank."""
    if len(members) == 1:
        return _single_cells(members[0])
    sales = [m for m in members if not m.is_bank]
    banks = [m for m in members if m.is_bank]
    if len(sales) != 1 or len(banks) != 1:
        return Cells(
            "unknown", "unknown", *([UNRESOLVED] * 5), description=None, account_scope=None
        )
    sale, bank = _single_cells(sales[0]), _single_cells(banks[0])
    amount, currency = bank.amount, bank.currency
    if sale.currency.value and currency.value and sale.currency.value != currency.value:
        amount = currency = UNRESOLVED
    scopes = {s for s in (sales[0].declared_scope(), banks[0].declared_scope()) if s}
    return Cells(
        transaction_kind=bank.transaction_kind,
        payment_state=bank.payment_state,
        amount=amount,
        currency=currency,
        document_date=sale.document_date,
        posting_date=bank.posting_date,
        counterparty=sale.counterparty if sale.counterparty.value else bank.counterparty,
        description=sale.description or bank.description,
        account_scope=None if len(scopes) > 1 else (bank.account_scope or sale.account_scope),
    )


def entry_date_of(cells: Cells) -> tuple[Value, str]:
    if cells.posting_date.value:
        return cells.posting_date, "posting"
    if cells.document_date.value:
        return cells.document_date, "document"
    return UNRESOLVED, "unknown"


def _group_records(
    views: Sequence[RecordView], links: Sequence[MatchLink]
) -> list[list[RecordView]]:
    """Rows of the worksheet. Only confirmed links put two records in one row."""
    parent = {v.ref.key: v.ref.key for v in views}

    def root(key: str) -> str:
        while parent[key] != key:
            key = parent[key]
        return key

    for link in links:
        if link.status == "confirmed":
            parent[root(link.b.key)] = root(link.a.key)
    groups: dict[str, list[RecordView]] = {}
    for view in views:
        groups.setdefault(root(view.ref.key), []).append(view)
    for members in groups.values():
        members.sort(key=lambda v: v.is_bank)
    return list(groups.values())


def project_entries(
    views: Sequence[RecordView],
    links: Sequence[MatchLink],
    *,
    policy_id: str,
    routing_policy_id: str,
    config: ReconcileConfig,
    entry_ids: Mapping[frozenset[str], str] | None = None,
) -> list[ReviewEntry]:
    """One unreviewed worksheet entry per record, or per human-confirmed group."""
    analysis = analyse(
        views,
        policy_id=policy_id,
        config=config,
        locked=confirmed_records(links),
        excluded=rejected_pairs(links),
    )
    hashes = [v.document.extraction for v in views if not v.added]
    sources: dict[str, set[str]] = {}
    for extraction in hashes:
        sources.setdefault(extraction.content_sha256, set()).add(extraction.source_id)
    duplicated = frozenset(sha for sha, ids in sources.items() if len(ids) > 1)

    entries = []
    for members in _group_records(views, links):
        keys = frozenset(m.ref.key for m in members)
        touching = [link for link in links if link.pair & keys]
        flags: set[str] = set()
        routes = []
        for member in members:
            route, route_flags = _route(member, routing_policy_id)
            routes.append(route)
            flags |= route_flags | _source_flags(member, duplicated)
            flags |= set(analysis.record_flags[member.ref.key])
        statuses = {link.status for link in touching}
        if "proposed" in statuses:
            flags.add("PROPOSED_LINK")
        if "ambiguous" in statuses:
            flags.add("AMBIGUOUS_LINK")
        if statuses & PENDING_LINK_STATUSES:
            # Until a person decides the link, the row may be one of two rows for one
            # payment: never better than review, never posting-eligible.
            routes.append("review")
        if any(
            link.relation == "payment_of" and link.status in ("proposed", "ambiguous")
            for link in touching
        ):
            # A row summer would count the payment twice until a human confirms.
            flags.add("POSSIBLE_DOUBLE_COUNT")
        cells = project_cells(members)
        if len(members) == 1 and not statuses - {"rejected"}:
            view = members[0]
            scope = _scope(view)
            if scope.linkable and view.is_bank:
                flags.add("UNMATCHED_BANK_LINE")
            if scope.linkable and not view.is_bank and cells.payment_state == "paid":
                flags.add("UNMATCHED_PAYMENT")
        if len(members) == 1 and any(
            not m.is_bank and m.text("payment_state") == "paid" and not payment_established(m)
            for m in members
        ):
            # Said once on the row, so a reader of the export sees why it is not cash.
            flags.add("PAYMENT_NOT_ESTABLISHED")
        when, date_type = entry_date_of(cells)
        known = (entry_ids or {}).get(keys)
        entries.append(
            ReviewEntry(
                entry_id=known or stable_id("e", *sorted(keys)),
                source_records=[m.ref for m in members],
                link_ids=sorted(link.link_id for link in touching),
                transaction_kind=cells.transaction_kind,
                signed_amount=cells.amount.value,
                currency=cells.currency.value,
                entry_date=when.value,
                date_type=date_type,
                document_date=cells.document_date.value,
                posting_date=cells.posting_date.value,
                description=cells.description,
                payment_state=cells.payment_state,
                account_scope=cells.account_scope,
                route=_worst(routes),
                routing_policy_id=routing_policy_id,
                flags=sorted(flags),
            )
        )
    return entries


def double_entry_flags(links: Sequence[MatchLink]) -> list[Flag]:
    """Batch-level warnings. Record IDs repeat across sources, so keys go in the text."""
    return [
        Flag(
            code="POSSIBLE_DOUBLE_ENTRY",
            severity="review",
            explanation=(
                f"Link {link.link_id} ({link.status}): {link.a.key} and {link.b.key} may be "
                "the same payment. Both rows are kept until a human confirms the link."
            ),
        )
        for link in links
        if link.status in ("proposed", "ambiguous")
    ]


# --------------------------------------------------------------------------- batch


def _recordless(document: VerifiedDocument) -> RecordlessSource:
    extraction = document.extraction
    if extraction.errors:
        outcome = "failed"
        reason = ", ".join(sorted({e.code for e in extraction.errors}))
    else:
        outcome = "no_records"
        reason = None
        if extraction.records_complete != "complete":
            reason = f"records_complete={extraction.records_complete}"
    return RecordlessSource(
        source_id=extraction.source_id,
        run_id=extraction.run.run_id,
        outcome=outcome,
        reason=reason,
    )


def _batch_flags(documents: Sequence[VerifiedDocument]) -> list[Flag]:
    flags = []
    sources: dict[str, list[str]] = {}
    for document in documents:
        extraction = document.extraction
        sources.setdefault(extraction.content_sha256, []).append(extraction.source_id)
        if not extraction.records and extraction.records_complete != "complete":
            flags.append(
                Flag(
                    code="SOURCE_POSSIBLY_INCOMPLETE",
                    severity="review",
                    explanation=(
                        f"Source {extraction.source_id} produced no records and does not "
                        "claim that is complete."
                    ),
                )
            )
    for ids in sources.values():
        if len(ids) > 1:
            flags.append(
                Flag(
                    code="DUPLICATE_SOURCE_BYTES",
                    severity="review",
                    explanation=f"Identical file bytes in sources {', '.join(ids)}. All kept.",
                )
            )
    return sorted(flags, key=lambda f: (f.code, f.explanation))


def reconcile(
    verified_documents: Sequence[VerifiedDocument],
    *,
    policy_id: str,
    routing_policy_id: str,
    config: ReconcileConfig | None = None,
) -> ReconciliationResult:
    """Propose links across a batch and build its provisional worksheet."""
    config = config or ReconcileConfig()
    documents = sorted(
        verified_documents, key=lambda d: (d.extraction.source_id, d.extraction.run.run_id)
    )
    source_ids = [d.extraction.source_id for d in documents]
    repeated = sorted({s for s in source_ids if source_ids.count(s) > 1})
    if repeated:
        raise ValueError(f"a batch takes one verified document per source: {repeated}")

    views = build_views(documents)
    links = analyse(views, policy_id=policy_id, config=config).links
    identity = [f"{d.extraction.source_id}/{d.extraction.run.run_id}" for d in documents]
    return ReconciliationResult(
        batch_id=config.batch_id or stable_id("batch", *identity),
        policy_id=policy_id,
        policy_version=config.policy_version,
        inputs=[v.ref for v in views],
        recordless_sources=[_recordless(d) for d in documents if not d.extraction.records],
        links=links,
        entries=project_entries(
            views,
            links,
            policy_id=policy_id,
            routing_policy_id=routing_policy_id,
            config=config,
        ),
        flags=_batch_flags(documents) + double_entry_flags(links),
    )
