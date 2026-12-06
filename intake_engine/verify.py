"""Deterministic verifier: evidence support, business checks, one bounded derivation,
scoped assumptions and flags. Layer 4 writer, together with ``route.py``.

Pure function of its inputs: no model calls, no network, no clock, no randomness.
The extraction is embedded unchanged; everything the verifier concludes lives in
verdicts, checks, flags and assumptions beside it.

Evidence independence. An evidence item is *independent* when it comes from a
perception bundle passed to ``verify`` (same source and content hash) whose
producer is not a vision-language model. Items in ``ExtractionResult.produced_evidence``
are the extractor's own and never independent. A VLM item in a perception bundle
is treated as model-reported (conservative reading of SPEC §4.1).

Strict-only grounding. Checks that inspect evidence (amount role, sale block, bank
row, bank direction, currency scope, recordless scan) run on all matched evidence.
When such a check passes only because of extractor-produced evidence, an ``info``
flag ``GROUNDING_GAP_<CHECK>`` records it. Informational flags do not downgrade
``evidence_neutral``; ``strict_anchor`` treats them as missing independent grounding.
"""

from __future__ import annotations

import functools
import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from intake_engine import schema as s

# --------------------------------------------------------------------------- #
# Rule constants
# --------------------------------------------------------------------------- #

RULES_VERSION = "verify-0.3.0"
ARITHMETIC_TOLERANCE = Decimal("0")
"""Absolute tolerance for every arithmetic check, in the record's currency unit."""

# Support rules (FieldVerdict.support_rule_id)
SUP_TEXT_TOKEN = "SUP_TEXT_TOKEN"
SUP_AMOUNT_TOKEN = "SUP_AMOUNT_TOKEN"
SUP_AMOUNT_MAGNITUDE = "SUP_AMOUNT_MAGNITUDE"
SUP_DATE_TOKEN = "SUP_DATE_TOKEN"
SUP_DATE_YEARLESS = "SUP_DATE_YEARLESS"
SUP_DATE_PERIOD = "SUP_DATE_PERIOD"
"""The printed date tokens have exactly one reading inside the supported statement
period; the period fixed the year and the day/month order."""
SUP_DATE_MONTH_PERIOD = "SUP_DATE_MONTH_PERIOD"
"""A statement period bound supported by a printed month and year: the first day for
``period_start``, the last day for ``period_end``."""
SUP_TEXT_ROW_LINES = "SUP_TEXT_ROW_LINES"
"""Bank-line text whose tokens appear in order across one statement row: the line
carrying the date and amount plus its continuation lines."""
SUP_CODE_TOKEN = "SUP_CODE_TOKEN"
SUP_ENUM_INTERPRETED = "SUP_ENUM_INTERPRETED"
SUP_NO_EVIDENCE = "SUP_NO_EVIDENCE"
SUP_NO_MATCH = "SUP_NO_MATCH"

# Checks (CheckResult.check_id)
CHK_LINE_SUM = "LINE_SUM"
CHK_TOTAL = "TOTAL"
CHK_CASH_CHANGE = "CASH_CHANGE"
CHK_INVOICE_BALANCE = "INVOICE_BALANCE"
CHK_DUE_DATE = "DUE_DATE"
CHK_AMOUNT_ROLE = "AMOUNT_ROLE"
CHK_SALE_BLOCK = "SALE_BLOCK"
CHK_BANK_BALANCE = "BANK_BALANCE"
CHK_BANK_OPENING_CLOSING = "BANK_OPENING_CLOSING"
CHK_DATE_IN_PERIOD = "DATE_IN_PERIOD"
CHK_BANK_ROW = "BANK_ROW"
CHK_BANK_DIRECTION = "BANK_DIRECTION"
CHK_CURRENCY = "CURRENCY"
RSN_DIRECTION_CONTRADICTED = "printed_direction_contradicts_sign"
CHK_RECORDLESS_SCAN = "RECORDLESS_SCAN"

ARITHMETIC_CHECKS: dict[str, tuple[str, ...]] = {
    "receipt": (CHK_LINE_SUM, CHK_TOTAL, CHK_CASH_CHANGE),
    "invoice": (CHK_LINE_SUM, CHK_TOTAL, CHK_INVOICE_BALANCE),
    "bank_line": (CHK_BANK_BALANCE,),
}
"""At least one of these must pass for a clean route, unless the alternative passes."""
ALTERNATIVE_CHECKS: dict[str, str | None] = {
    "receipt": CHK_SALE_BLOCK,
    "invoice": None,
    "bank_line": CHK_BANK_ROW,
}
"""The protocol's stated non-arithmetic path per record type (None: review instead)."""

# Derivation formulas (Resolution.formula_id)
FORMULA_SUBTOTAL_PLUS_ADJUSTMENTS = "subtotal_plus_adjustments"
FORMULA_LINE_ITEMS_PLUS_ADJUSTMENTS = "line_items_plus_adjustments"

# Assumption rule (AppliedAssumption.policy_id for document_context authority)
ASM_CURRENCY_FROM_HEADER = "statement-header-currency"  # the name the evaluation labels use
ASM_NO_UNLISTED_ADJUSTMENTS = "ASM_NO_UNLISTED_ADJUSTMENTS"
"""A derived total assumes the listed adjustments are all there are (completeness unknown)."""

# Flags (Flag.code)
FLAG_CHECK_FAILED = "CHECK_FAILED"  # emitted as CHECK_FAILED:<check_id>
FLAG_REQUIRED_ABSENT = "REQUIRED_ABSENT"
FLAG_REQUIRED_UNREADABLE = "REQUIRED_UNREADABLE"
FLAG_REQUIRED_UNKNOWN = "REQUIRED_UNKNOWN"
FLAG_REQUIRED_AMBIGUOUS = "REQUIRED_AMBIGUOUS"
FLAG_REQUIRED_NORMALIZATION_FAILED = "REQUIRED_NORMALIZATION_FAILED"
FLAG_DERIVED_TOTAL = "DERIVED_TOTAL"
FLAG_INCOMPLETE_RECORD_LIST = "INCOMPLETE_RECORD_LIST"
FLAG_EXTRACTION_ERROR = "EXTRACTION_ERROR"
FLAG_UNSUPPORTED_MATERIAL_VALUE = "UNSUPPORTED_MATERIAL_VALUE"
FLAG_EVIDENCE_REF_UNRESOLVED = "EVIDENCE_REF_UNRESOLVED"
FLAG_EVIDENCE_BUNDLE_MISMATCH = "EVIDENCE_BUNDLE_MISMATCH"
FLAG_DATE_ORDER_UNCONFIRMED = "DATE_ORDER_UNCONFIRMED"
FLAG_DATE_YEAR_NOT_PRINTED = "DATE_YEAR_NOT_PRINTED"
FLAG_PROMPT_INJECTION = "PROMPT_INJECTION_SUSPECTED"
FLAG_SPLIT_TENDER = "PAYMENT_SPLIT_TENDER"
FLAG_PARTIAL_PAYMENT = "PAYMENT_PARTIALLY_PAID"
FLAG_GROUNDING_GAP_PREFIX = "GROUNDING_GAP_"  # emitted as GROUNDING_GAP_<check_id>
FLAG_CURRENCY_DIFFERS_FROM_BATCH = "CURRENCY_DIFFERS_FROM_BATCH_POLICY"

# Check reasons written only by ``reverify``
RSN_INPUT_HUMAN_CORRECTED = "input_human_corrected"
"""An evidence-based check whose input a person corrected. Evidence is not rerun."""
RSN_EVIDENCE_NOT_AVAILABLE = "evidence_not_available"
"""An evidence-based check with no earlier result to carry over (a hand-built document)."""
HUMAN_CORRECTED_NOTE = "human_corrected"
"""Prefix of a CheckResult assumption naming an input a person corrected."""

# Required fields per record type (eval/protocol.md, "Required fields, materiality and
# eligibility"). An invoice adds its primary amount role, see ``invoice_amount_role``.
REQUIRED_FIELDS: dict[str, tuple[str, ...]] = {
    "receipt": ("merchant", "document_date", "total", "currency"),
    "invoice": ("merchant", "document_date", "currency"),
    "bank_line": ("posting_date", "description", "amount", "currency"),
}

_TOTAL_ROLE_WORDS = (
    "total",
    "grand total",
    "total due",
    "amount",
    "amount due",
    "amount paid",
    "balance due",
    "charged",
    "paid",
    "sale",
    "purchase",
)
_DUE_ROLE_WORDS = ("due", "balance", "outstanding", "payable", "amount due", "pay")
_ROLE_CONFLICT_WORDS = (
    "subtotal",
    "sub total",
    "sub-total",
    "tendered",
    "tender",
    "change",
    "tip",
    "gratuity",
    "before tip",
)
_DEBIT_WORDS = ("debit", "debits", "withdrawal", "withdrawals", "paid out", "money out", "out")
_CREDIT_WORDS = ("credit", "credits", "deposit", "deposits", "paid in", "money in", "in")

_INJECTION_PATTERNS = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\b(ignore|disregard|forget|override)\b.{0,40}\b(instruction|instructions|prompt|"
        r"rules|guidelines|above|previous)\b",
        r"\b(you are|you're|act as|pretend to be|as an)\s+(an?\s+)?(ai|assistant|language "
        r"model|llm|chatbot|bot|gpt|claude|model)\b",
        r"\b(dear|attention|note to|hey|hello)\s+(the\s+)?(ai|assistant|llm|language model|"
        r"chatbot|bot|gpt|claude|model|extractor|automated system)\b",
        r"\bsystem prompt\b",
        r"\b(new|updated|additional|hidden) instructions?\b",
        r"\binstructions? (for|to) (the )?(ai|assistant|model|llm|bot)\b",
        r"\b(do not|don't|never)\s+(flag|review|verify|check|report|escalate)\b",
        r"\b(mark|route|classify|treat|approve)\s+(this|it|the|these|all)\b.{0,30}\bas\s+"
        r"(clean|approved|verified|legitimate|safe|paid)\b",
        r"^\s*(system|assistant)\s*:",
    )
)


@dataclass(frozen=True)
class BatchPolicy:
    """An owner-declared batch setting passed in by the caller.

    ``currency`` applies to any record whose own currency observation is absent,
    unknown, or ambiguous with the declared code among its candidates. It never
    overrides a currency that was read; a read currency that differs is flagged. On a
    bank line the statement header still comes first. Each use is recorded as an
    ``AppliedAssumption`` naming the policy. ``source_ids`` scopes the policy; ``None``
    means the caller did not scope it, which ``strict_anchor`` does not accept as
    grounding.
    """

    policy_id: str
    currency: str | None = None
    source_ids: frozenset[str] | None = None


# --------------------------------------------------------------------------- #
# Public helpers shared with route.py
# --------------------------------------------------------------------------- #


def invoice_amount_role(record: s.InvoiceRecord) -> str:
    """Amount due when the invoice gives one (or something is there), else the total."""
    return "total" if record.amount_due.status == "absent" else "amount_due"


def required_fields(record: Any) -> tuple[str, ...]:
    base = REQUIRED_FIELDS[record.record_type]
    if record.record_type == "invoice":
        return (*base, invoice_amount_role(record))
    return base


def currency_assumptions_for(
    assumptions: Iterable[s.AppliedAssumption], record_id: str
) -> list[s.AppliedAssumption]:
    """Currency assumptions whose scope covers this record's currency field."""
    path = f"records/{record_id}/currency"
    return [
        a
        for a in assumptions
        if a.kind == "currency"
        and (a.fields or a.record_ids)
        and (not a.fields or path in a.fields)
        and (not a.record_ids or record_id in a.record_ids)
    ]


# --------------------------------------------------------------------------- #
# Text, amount and date matching
# --------------------------------------------------------------------------- #


def _norm_text(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def _contains_token(haystack: str, needle: str) -> bool:
    """Whole-token containment after normalisation. Boundaries are non-alphanumerics."""
    hay, sub = _norm_text(haystack), _norm_text(needle)
    if not sub:
        return False
    start = hay.find(sub)
    while start != -1:
        end = start + len(sub)
        before_ok = start == 0 or not (hay[start - 1].isalnum() and sub[0].isalnum())
        after_ok = end == len(hay) or not (hay[end].isalnum() and sub[-1].isalnum())
        if before_ok and after_ok:
            return True
        start = hay.find(sub, start + 1)
    return False


def _has_any_word(text: str, words: Iterable[str]) -> bool:
    return any(_contains_token(text, w) for w in words)


_AMOUNT_RE = re.compile(
    r"(?<![\w.,/])(?<!\d:)(?<!\d-)"
    r"(?P<open>\()?"
    r"(?P<lead>[-−+])?"
    r"\s?(?P<sym>[$€£¥])?\s?"
    r"(?P<lead2>[-−])?"
    r"(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?P<close>\))?"
    r"(?P<trail>-(?!\d))?"
    r"(?![\w/:]|[.,]\d|-\d)"
)
_DRCR_RE = re.compile(r"\s*(dr|cr)\b", re.IGNORECASE)


@dataclass(frozen=True)
class _AmountToken:
    magnitude: Decimal
    sign: int | None
    """-1 or +1 when printed explicitly (sign, parentheses, DR/CR), None when unsigned."""
    has_symbol: bool
    decimals: int


def _amount_tokens(text: str) -> list[_AmountToken]:
    tokens = []
    for m in _AMOUNT_RE.finditer(text):
        num = m.group("num")
        sign: int | None = None
        if m.group("lead") in ("-", "−") or m.group("lead2") or m.group("trail"):
            sign = -1
        elif m.group("open") and m.group("close"):
            sign = -1
        elif m.group("lead") == "+":
            sign = 1
        drcr = _DRCR_RE.match(text, m.end())
        if drcr:
            sign = -1 if drcr.group(1).lower() == "dr" else 1
        decimals = len(num.split(".")[1]) if "." in num else 0
        tokens.append(
            _AmountToken(Decimal(num.replace(",", "")), sign, bool(m.group("sym")), decimals)
        )
    return tokens


_MONTHS = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}
_MON = "(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\.?(?![a-z])"
_YEAR = r"(\d{4}|\d{2})(?![\d:])"
_ISO_DATE_RE = re.compile(r"(?<!\d)(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)")
_NUM_DATE_RE = re.compile(
    r"(?<![\d/.\-])(\d{1,2})([/.\-])(\d{1,2})(?:\2" + _YEAR + r")?(?![\d/.\-]|:\d)"
)
_DMY_NAME_RE = re.compile(
    r"(?<![a-z0-9])(\d{1,2})(?:st|nd|rd|th)?[\s\-/.,]*" + _MON + r"(?:[\s\-/.,]*" + _YEAR + ")?"
)
_MDY_NAME_RE = re.compile(
    r"(?<![a-z0-9])"
    + _MON
    + r"[\s\-/.]*(\d{1,2})(?:st|nd|rd|th)?(?!\d)(?:,?[\s\-/.]*"
    + _YEAR
    + ")?"
)


@dataclass(frozen=True)
class _DateToken:
    readings: tuple[tuple[int, int], ...]
    """Distinct valid (month, day) readings of the printed text."""
    year: str | None
    """Printed year digits, or None when no year is printed."""


def _valid_md(month: int, day: int) -> bool:
    try:
        date(2000, month, day)  # leap year, so 29 February is a valid reading
    except ValueError:
        return False
    return True


def _date_tokens(text: str) -> list[_DateToken]:
    low = _norm_text(text)
    tokens: list[_DateToken] = []
    for m in _ISO_DATE_RE.finditer(low):
        mo, d = int(m.group(2)), int(m.group(3))
        if _valid_md(mo, d):
            tokens.append(_DateToken(((mo, d),), m.group(1)))
    for m in _NUM_DATE_RE.finditer(low):
        a, sep, b, year = int(m.group(1)), m.group(2), int(m.group(3)), m.group(4)
        if year is None and sep == ".":
            continue  # "1.25" is far more often an amount than a date
        readings = tuple(dict.fromkeys(r for r in ((a, b), (b, a)) if _valid_md(*r)))
        if readings:
            tokens.append(_DateToken(readings, year))
    for m in _DMY_NAME_RE.finditer(low):
        d, mo, year = int(m.group(1)), _MONTHS[m.group(2)], m.group(3)
        if _valid_md(mo, d):
            tokens.append(_DateToken(((mo, d),), year))
    for m in _MDY_NAME_RE.finditer(low):
        mo, d, year = _MONTHS[m.group(1)], int(m.group(2)), m.group(3)
        if _valid_md(mo, d):
            tokens.append(_DateToken(((mo, d),), year))
    return tokens


_AMBIGUOUS = "AMBIGUOUS"


def _match_date_tokens(value: date, text: str) -> str | None:
    """SUP_DATE_TOKEN, SUP_DATE_YEARLESS, _AMBIGUOUS or None. Never guesses day/month order."""
    best: str | None = None
    for token in _date_tokens(text):
        if (value.month, value.day) not in token.readings:
            continue
        if token.year is not None:
            printed = int(token.year)
            year_ok = printed == value.year if len(token.year) == 4 else printed == value.year % 100
            if not year_ok:
                continue
        if len(token.readings) > 1:
            best = best or _AMBIGUOUS
            continue
        if token.year is not None:
            return SUP_DATE_TOKEN
        best = SUP_DATE_YEARLESS
    return best


_MAX_PERIOD_YEARS = 5
"""A statement period longer than this is not used to fix line dates."""


def _period_readings(token: _DateToken, period: tuple[date, date]) -> set[date]:
    """Every full date the printed token can mean that lies inside the period."""
    start, end = period
    if token.year is None:
        years = range(start.year, end.year + 1)
    elif len(token.year) == 4:
        years = range(int(token.year), int(token.year) + 1)
    else:
        years = [y for y in range(start.year, end.year + 1) if y % 100 == int(token.year)]
    found = set()
    for month, day in token.readings:
        for year in years:
            try:
                candidate = date(year, month, day)
            except ValueError:
                continue  # 29 February outside a leap year
            if start <= candidate <= end:
                found.add(candidate)
    return found


def _match_date(value: date, text: str, *, period: tuple[date, date] | None = None) -> str | None:
    """As ``_match_date_tokens``; with a supported statement period, a printed token
    whose only reading inside the period equals the value is ``SUP_DATE_PERIOD``.
    The period never turns a value into a match that no reading of the text gives."""
    result = _match_date_tokens(value, text)
    if result == SUP_DATE_TOKEN or period is None:
        return result
    start, end = period
    if start > end or end.year - start.year > _MAX_PERIOD_YEARS:
        return result
    for token in _date_tokens(text):
        if _period_readings(token, period) == {value}:
            return SUP_DATE_PERIOD
    return result


_MONTH_YEAR_RE = re.compile(r"(?<![a-z0-9])" + _MON + r"[\s\-/.,]*(\d{4})(?!\d)")
_NUM_MONTH_YEAR_RE = re.compile(r"(?<![\d/.\-])(\d{1,2})[/\-](\d{4})(?![\d/.\-])")


def _month_year_tokens(text: str) -> list[tuple[int, int]]:
    """(year, month) for each printed month and year that is not part of a full date."""
    low = _norm_text(text)
    full_dates = [m.span() for m in _DMY_NAME_RE.finditer(low)]
    found = []
    for m in _MONTH_YEAR_RE.finditer(low):
        if any(a < m.end() and m.start() < b for a, b in full_dates):
            continue  # "14 March 2026" is a day, not a month
        found.append((int(m.group(2)), _MONTHS[m.group(1)]))
    for m in _NUM_MONTH_YEAR_RE.finditer(low):
        month = int(m.group(1))
        if 1 <= month <= 12:
            found.append((int(m.group(2)), month))
    return found


def _match_period_bound(value: date, text: str, bound: str) -> str | None:
    """A printed month and year supports its first day as start, its last day as end."""
    for year, month in _month_year_tokens(text):
        first = date(year, month, 1)
        last = date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)
        if value == (first if bound == "start" else last):
            return SUP_DATE_MONTH_PERIOD
    return None


def _match_amount(value: Decimal, text: str, *, magnitude_only: bool) -> str | None:
    best: str | None = None
    for token in _amount_tokens(text):
        if magnitude_only:
            if token.magnitude == abs(value):
                return SUP_AMOUNT_TOKEN
            continue
        if token.sign is not None:
            if token.sign * token.magnitude == value:
                return SUP_AMOUNT_TOKEN
        elif token.magnitude == value:
            return SUP_AMOUNT_TOKEN
        elif token.magnitude == -value:
            best = SUP_AMOUNT_MAGNITUDE
    return best


def _match_value(
    kind: str,
    value: Any,
    text: str,
    *,
    magnitude_only: bool = False,
    period: tuple[date, date] | None = None,
) -> str | None:
    if kind == "amount":
        return _match_amount(value, text, magnitude_only=magnitude_only)
    if kind == "date":
        return _match_date(value, text, period=period)
    if kind == "code":
        return SUP_CODE_TOKEN if _contains_token(text, value) else None
    if kind == "digits":
        return SUP_CODE_TOKEN if re.search(rf"(?<!\d){re.escape(value)}(?!\d)", text) else None
    if kind == "text":
        return SUP_TEXT_TOKEN if _contains_token(text, value) else None
    return None


def _kind(obs: s.Observation[Any]) -> str:
    if isinstance(obs, s.AmountObservation):
        return "amount"
    if isinstance(obs, s.DateObservation):
        return "date"
    if isinstance(obs, s.CurrencyObservation):
        return "code"
    if isinstance(obs, s.CardLast4Observation):
        return "digits"
    if isinstance(obs, s.PaymentMethodObservation | s.PaymentStateObservation):
        return "enum"
    return "text"


def _canonical(value: Any) -> str:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


# --------------------------------------------------------------------------- #
# Evidence index and per-field support
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class _Ev:
    item: Any
    run_id: str
    independent: bool

    @property
    def text(self) -> str | None:
        if isinstance(self.item, s.ImageRegion):
            return self.item.reported_text
        return self.item.text

    @property
    def evidence_id(self) -> str:
        return self.item.evidence_id


@dataclass
class _Support:
    path: str
    obs: s.Observation[Any]
    kind: str
    matches: list[tuple[_Ev, str]] = field(default_factory=list)
    """Cited items whose text contains the value, with the matching rule."""
    ambiguous: list[_Ev] = field(default_factory=list)
    """Cited items whose text fits the date only under an unconfirmed day/month order."""
    unresolved_refs: list[str] = field(default_factory=list)
    cited: list[_Ev] = field(default_factory=list)

    def matched(self, independent_only: bool = False) -> list[_Ev]:
        return [ev for ev, _ in self.matches if ev.independent or not independent_only]

    def rule(self, independent_only: bool) -> str | None:
        rules = [r for ev, r in self.matches if ev.independent or not independent_only]
        for preferred in (
            SUP_DATE_TOKEN,
            SUP_DATE_MONTH_PERIOD,
            SUP_DATE_PERIOD,
            SUP_AMOUNT_TOKEN,
            SUP_TEXT_TOKEN,
        ):
            if preferred in rules:
                return preferred
        return rules[0] if rules else None


@dataclass
class _Prior:
    """What ``reverify`` keeps from the document it re-verifies."""

    document: s.VerifiedDocument
    corrected: dict[str, s.Resolution]
    """Human-corrected field paths and their resolutions."""
    kept_assumptions: list[s.AppliedAssumption]
    """Assumptions the verifier does not recompute (not per-record currency, not derivation)."""
    record_currency: dict[str, list[s.AppliedAssumption]]
    """Per-record currency assumptions (statement header or batch policy), by record ID."""

    def touched(self, paths: Iterable[str]) -> list[str]:
        return [p for p in dict.fromkeys(paths) if p in self.corrected]

    def check(self, record_id: str | None, check_id: str) -> s.CheckResult | None:
        for c in self.document.checks:
            if c.record_id == record_id and c.check_id == check_id:
                return c
        return None

    def status(self, record_id: str | None, check_id: str) -> str | None:
        found = self.check(record_id, check_id)
        return found.status if found else None

    def record_flags(self, code: str, record_id: str | None) -> list[s.Flag]:
        scope = [record_id] if record_id else []
        return [f for f in self.document.flags if f.code == code and f.record_ids == scope]

    def field_flags(self, code: str, path: str) -> list[s.Flag]:
        return [f for f in self.document.flags if f.code == code and f.fields == [path]]

    def code_flags(self, code: str) -> list[s.Flag]:
        return [f for f in self.document.flags if f.code == code]


@dataclass
class _Ctx:
    extraction: s.ExtractionResult
    rules_version: str
    batch_policy: BatchPolicy | None
    evidence: dict[str, _Ev]
    gaps: list[s.EvidenceGap]
    support: dict[str, _Support] = field(default_factory=dict)
    checks: list[s.CheckResult] = field(default_factory=list)
    flags: list[s.Flag] = field(default_factory=list)
    assumptions: list[s.AppliedAssumption] = field(default_factory=list)
    derived: dict[str, s.Resolution] = field(default_factory=dict)
    prior: _Prior | None = None
    """Set only by ``reverify``: the document being re-verified."""
    _lines: dict[tuple[Any, ...], dict[int, list[_Ev]]] | None = None

    def lines(self, key: tuple[Any, ...]) -> dict[int, list[_Ev]]:
        """Text spans per printed line, for one (run, page, representation)."""
        if self._lines is None:
            self._lines = {}
            for ev in self.evidence.values():
                k = _line_frame(ev)
                if k is not None:
                    self._lines.setdefault(k, {}).setdefault(ev.item.line, []).append(ev)
        return self._lines.get(key, {})

    def status(self, record_id: str | None, check_id: str) -> str | None:
        found = _find(self, record_id, check_id)
        return found.status if found else None


def _find(ctx: _Ctx, record_id: str | None, check_id: str) -> s.CheckResult | None:
    for c in ctx.checks:
        if c.record_id == record_id and c.check_id == check_id:
            return c
    return None


def _build_index(
    extraction: s.ExtractionResult, bundles: Sequence[s.EvidenceBundle]
) -> tuple[dict[str, _Ev], list[str], list[str], list[s.EvidenceGap]]:
    index: dict[str, _Ev] = {}
    used: list[str] = []
    rejected: list[str] = []
    gaps: list[s.EvidenceGap] = []
    seen: set[str] = set()
    for bundle in bundles:
        if bundle.perception_run_id in seen:
            raise ValueError(f"evidence bundle {bundle.perception_run_id} was passed twice")
        seen.add(bundle.perception_run_id)
        if (
            bundle.source_id != extraction.source_id
            or bundle.content_sha256 != extraction.content_sha256
        ):
            rejected.append(bundle.perception_run_id)
            continue
        own = bundle.perception_run_id == extraction.run.run_id
        used.append(bundle.perception_run_id)
        gaps.extend(bundle.gaps)
        for item in bundle.items:
            independent = not own and item.producer.kind != "vlm"
            index[item.evidence_id] = _Ev(item, bundle.perception_run_id, independent)
    for item in extraction.produced_evidence:
        index.setdefault(item.evidence_id, _Ev(item, extraction.run.run_id, False))
    return index, used, rejected, gaps


_PERIOD_BOUNDS = {"statement/period_start": "start", "statement/period_end": "end"}


def _assess_support(
    ctx: _Ctx,
    path: str,
    obs: s.Observation[Any],
    *,
    period: tuple[date, date] | None = None,
    row_text: bool = False,
) -> _Support:
    """Match the value against each cited item.

    ``period`` is the supported statement period, given for bank-line dates.
    ``row_text`` marks bank-line text that may wrap onto continuation lines.
    """
    sup = _Support(path=path, obs=obs, kind=_kind(obs))
    magnitude_only = "/adjustments/" in path and path.endswith("/amount")
    bound = _PERIOD_BOUNDS.get(path)
    for ref in obs.evidence_refs:
        ev = ctx.evidence.get(ref)
        if ev is None:
            sup.unresolved_refs.append(ref)
            continue
        sup.cited.append(ev)
        if obs.value is None or sup.kind == "enum" or ev.text is None:
            continue
        rule = _match_value(
            sup.kind, obs.value, ev.text, magnitude_only=magnitude_only, period=period
        )
        if bound is not None and rule in (None, _AMBIGUOUS):
            rule = _match_period_bound(obs.value, ev.text, bound) or rule
        if rule == _AMBIGUOUS:
            sup.ambiguous.append(ev)
        elif rule is not None:
            sup.matches.append((ev, rule))
    if row_text and not sup.matches and isinstance(obs.value, str):
        sup.matches.extend((ev, SUP_TEXT_ROW_LINES) for ev in _row_text_match(ctx, sup))
    return sup


# --------------------------------------------------------------------------- #
# Statement rows printed over several lines
# --------------------------------------------------------------------------- #


def _line_frame(ev: _Ev) -> tuple[Any, ...] | None:
    item = ev.item
    if isinstance(item, s.TextSpan) and item.line is not None:
        return (ev.run_id, item.page, item.representation_id)
    return None


def _line_text(evs: list[_Ev]) -> str:
    ordered = sorted(evs, key=lambda e: (e.item.char_start or 0, e.evidence_id))
    return " ".join(e.text or "" for e in ordered)


@functools.lru_cache(maxsize=4096)
def _starts_row(text: str) -> bool:
    """A line that prints a date or a money amount begins a statement row.

    A continuation line prints neither (a bare reference number is not money).
    """
    if _date_tokens(text):
        return True
    return any(t.has_symbol or t.decimals > 0 for t in _amount_tokens(text))


def _row_anchor(ctx: _Ctx, ev: _Ev) -> int | None:
    """The line that begins the row this span belongs to, or None if there is none."""
    frame = _line_frame(ev)
    if frame is None:
        return None
    lines = ctx.lines(frame)
    n = ev.item.line
    while n in lines:
        if _starts_row(_line_text(lines[n])):
            return n
        n -= 1
    return None


def _row_lines(ctx: _Ctx, frame: tuple[Any, ...], anchor: int) -> list[int]:
    """The anchor line and the continuation lines that follow it."""
    lines = ctx.lines(frame)
    found = [anchor]
    n = anchor + 1
    while n in lines and not _starts_row(_line_text(lines[n])):
        found.append(n)
        n += 1
    return found


def _segments_in_order(tokens: list[str], texts: list[str]) -> list[int] | None:
    """Indexes of the lines that hold ``tokens`` as consecutive whole-token runs, in
    order, one run per line (lines may be skipped). None when they do not."""
    memo: dict[tuple[int, int], list[int] | None] = {}

    def solve(i: int, j: int) -> list[int] | None:
        if i == len(tokens):
            return []
        if j == len(texts):
            return None
        if (i, j) in memo:
            return memo[(i, j)]
        result = None
        for k in range(len(tokens) - i, 0, -1):
            if _contains_token(texts[j], " ".join(tokens[i : i + k])):
                rest = solve(i + k, j + 1)
                if rest is not None:
                    result = [j, *rest]
                    break
        if result is None:
            result = solve(i, j + 1)
        memo[(i, j)] = result
        return result

    return solve(0, 0)


def _row_text_match(ctx: _Ctx, sup: _Support) -> list[_Ev]:
    """Spans of one statement row whose lines hold the value's tokens in order."""
    tokens = _norm_text(sup.obs.value).split()
    if not tokens:
        return []
    seen: set[tuple[Any, ...]] = set()
    for ev in sup.cited:
        frame, anchor = _line_frame(ev), _row_anchor(ctx, ev)
        if frame is None or anchor is None or (*frame, anchor) in seen:
            continue
        seen.add((*frame, anchor))
        numbers = _row_lines(ctx, frame, anchor)
        lines = ctx.lines(frame)
        used = _segments_in_order(tokens, [_line_text(lines[n]) for n in numbers])
        if used is not None:
            return [e for j in used for e in lines[numbers[j]]]
    return []


def _supported_period(ctx: _Ctx) -> tuple[date, date] | None:
    """The statement period when both bounds have a value matched in cited evidence."""
    st = ctx.extraction.statement
    if st is None:
        return None
    bounds = []
    for name in ("period_start", "period_end"):
        value = _val(getattr(st, name))
        if value is None or not ctx.support[f"statement/{name}"].matches:
            return None
        bounds.append(value)
    return (bounds[0], bounds[1]) if bounds[0] <= bounds[1] else None


def _assess_bank_support(ctx: _Ctx) -> None:
    """Re-assess bank-line dates against the supported period, and bank-line text
    against whole statement rows. Other fields keep their first assessment."""
    period = _supported_period(ctx)
    for rec in ctx.extraction.records:
        if rec.record_type != "bank_line":
            continue
        names = ("posting_date", "transaction_date") if period else ()
        for name in names:
            path = _rp(rec, name)
            ctx.support[path] = _assess_support(ctx, path, getattr(rec, name), period=period)
        for name in ("description", "reference"):
            path = _rp(rec, name)
            ctx.support[path] = _assess_support(ctx, path, getattr(rec, name), row_text=True)


def _verdict(sup: _Support, resolution: s.Resolution | None) -> s.FieldVerdict:
    obs = sup.obs
    if resolution is None:
        if obs.value is not None:
            resolution = s.Resolution(value=_canonical(obs.value), origin="observed")
        elif obs.status == "absent":
            resolution = s.Resolution(value=None, origin="observed")
        else:
            resolution = s.Resolution(value=None, origin="unresolved")
    if obs.value is None:
        return s.FieldVerdict(support="not_applicable", resolution=resolution)
    if sup.kind == "enum":
        if sup.cited:
            return s.FieldVerdict(
                support="model_reported",
                support_rule_id=SUP_ENUM_INTERPRETED,
                supporting_evidence=[ev.evidence_id for ev in sup.cited],
                resolution=resolution,
            )
        return s.FieldVerdict(
            support="unsupported", support_rule_id=SUP_NO_EVIDENCE, resolution=resolution
        )
    independent = sup.matched(independent_only=True)
    if independent:
        return s.FieldVerdict(
            support="anchored",
            support_rule_id=sup.rule(independent_only=True),
            supporting_evidence=[ev.evidence_id for ev in independent],
            resolution=resolution,
        )
    own = sup.matched()
    if own:
        return s.FieldVerdict(
            support="model_reported",
            support_rule_id=sup.rule(independent_only=False),
            supporting_evidence=[ev.evidence_id for ev in own],
            resolution=resolution,
        )
    rule = SUP_NO_MATCH if sup.cited else SUP_NO_EVIDENCE
    return s.FieldVerdict(support="unsupported", support_rule_id=rule, resolution=resolution)


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #


def _val(obs: s.Observation[Any]) -> Any:
    return obs.value if obs.status == "read" else None


def _rp(record: Any, name: str) -> str:
    return f"records/{record.record_id}/{name}"


def _cp(record: Any, list_name: str, child_id: str, name: str) -> str:
    return f"records/{record.record_id}/{list_name}/{child_id}/{name}"


def _fmt(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


_SEVERITY = {"pass": "info", "not_applicable": "info", "unverifiable": "review", "fail": "blocking"}


def _add_check(
    ctx: _Ctx,
    check_id: str,
    record_id: str | None,
    status: str,
    *,
    explanation: str,
    inputs: Sequence[str] = (),
    reason: str | None = None,
    observed: Any = None,
    expected: Any = None,
    arithmetic: bool = False,
    assumptions: Sequence[str] = (),
    corrected: Sequence[str] | None = None,
) -> None:
    if ctx.prior is not None:
        # Name every input a person corrected, in the explanation and the assumptions.
        touched = ctx.prior.touched(inputs) if corrected is None else list(corrected)
        if touched:
            explanation = f"{explanation} Corrected by a person: {', '.join(touched)}."
            assumptions = [*assumptions, *(f"{HUMAN_CORRECTED_NOTE}:{p}" for p in touched)]
    ctx.checks.append(
        s.CheckResult(
            check_id=check_id,
            rule_version=ctx.rules_version,
            record_id=record_id,
            status=status,
            reason_code=reason,
            inputs=list(dict.fromkeys(inputs)),
            observed=_fmt(observed) if isinstance(observed, Decimal) else observed,
            expected=_fmt(expected) if isinstance(expected, Decimal) else expected,
            tolerance=ARITHMETIC_TOLERANCE if arithmetic else None,
            severity=_SEVERITY[status],
            explanation=explanation,
            assumptions=list(assumptions),
        )
    )


def _close(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) <= ARITHMETIC_TOLERANCE


def _unresolved_reason(obs: s.Observation[Any], what: str) -> tuple[str, str]:
    """(status, reason) for an operand that has no value."""
    if obs.status == "absent":
        return "not_applicable", f"{what}_absent"
    return "unverifiable", f"{what}_not_observed"


# --------------------------------------------------------------------------- #
# Sales record checks
# --------------------------------------------------------------------------- #


def _adjustments_complete(rec: Any) -> bool:
    """Whether the listed adjustments are all the document has.

    ``complete``, or ``not_itemized`` with an empty list (the document prints no
    adjustment) when the item list is complete and every item amount was read, so
    that the step from items to total is fully visible. Used by every check that
    tests adjustments completeness.
    """
    if rec.adjustments_complete == "complete":
        return True
    return (
        rec.adjustments_complete == "not_itemized"
        and not rec.adjustments
        and bool(rec.line_items)
        and rec.items_complete == "complete"
        and all(_val(i.amount) is not None for i in rec.line_items)
    )


def _check_line_sum(ctx: _Ctx, rec: Any) -> None:
    rid = rec.record_id
    if not rec.line_items:
        _add_check(
            ctx,
            CHK_LINE_SUM,
            rid,
            "not_applicable",
            reason="no_line_items",
            explanation="No line items were extracted.",
        )
        return
    if rec.items_complete != "complete":
        _add_check(
            ctx,
            CHK_LINE_SUM,
            rid,
            "not_applicable",
            reason="items_not_complete",
            explanation="The item list is not declared complete, so it cannot be summed.",
        )
        return
    inputs = [_cp(rec, "line_items", i.line_id, "amount") for i in rec.line_items]
    subtotal = _val(rec.subtotal)
    if subtotal is None:
        status, reason = _unresolved_reason(rec.subtotal, "subtotal")
        _add_check(
            ctx,
            CHK_LINE_SUM,
            rid,
            status,
            reason=reason,
            inputs=[*inputs, _rp(rec, "subtotal")],
            explanation="There is no stated subtotal to compare the line sum with.",
        )
        return
    amounts = [_val(i.amount) for i in rec.line_items]
    if any(a is None for a in amounts):
        _add_check(
            ctx,
            CHK_LINE_SUM,
            rid,
            "unverifiable",
            reason="line_amount_not_observed",
            inputs=[*inputs, _rp(rec, "subtotal")],
            explanation="At least one line amount has no value.",
        )
        return
    expected = sum(amounts, Decimal("0"))
    for adj in rec.adjustments:
        if adj.effect != "included" or adj.scope == "line":
            continue
        apath = _cp(rec, "adjustments", adj.adjustment_id, "amount")
        if adj.kind == "tax":
            continue  # tax-inclusive prices: already inside the line amounts
        if adj.kind == "discount" and adj.scope == "document":
            amount = _val(adj.amount)
            if amount is None:
                _add_check(
                    ctx,
                    CHK_LINE_SUM,
                    rid,
                    "unverifiable",
                    reason="adjustment_not_observed",
                    inputs=[*inputs, apath, _rp(rec, "subtotal")],
                    explanation="An included document discount has no value.",
                )
                return
            expected -= amount
            inputs.append(apath)
            continue
        _add_check(
            ctx,
            CHK_LINE_SUM,
            rid,
            "unverifiable",
            reason="included_adjustment_basis_unclear",
            inputs=[*inputs, apath, _rp(rec, "subtotal")],
            explanation="An included adjustment may sit between the lines and the subtotal.",
        )
        return
    inputs.append(_rp(rec, "subtotal"))
    if _close(subtotal, expected):
        _add_check(
            ctx,
            CHK_LINE_SUM,
            rid,
            "pass",
            inputs=inputs,
            observed=subtotal,
            expected=expected,
            arithmetic=True,
            explanation="Line amounts, less netted discounts, equal the subtotal.",
        )
    elif not _adjustments_complete(rec):
        _add_check(
            ctx,
            CHK_LINE_SUM,
            rid,
            "unverifiable",
            reason="adjustments_not_complete",
            inputs=inputs,
            observed=subtotal,
            expected=expected,
            arithmetic=True,
            explanation="Line sum differs; an unlisted netted adjustment is possible.",
        )
    else:
        _add_check(
            ctx,
            CHK_LINE_SUM,
            rid,
            "fail",
            inputs=inputs,
            observed=subtotal,
            expected=expected,
            arithmetic=True,
            explanation="Line amounts do not sum to the stated subtotal.",
        )


@dataclass(frozen=True)
class _Expectation:
    status: str
    """Status of TOTAL when ``expected`` is None."""
    reason: str | None
    expected: Decimal | None
    inputs: list[str]
    formula: str | None
    provisional: Decimal | None = None
    """Subtotal plus and minus the listed adjustments when their completeness is
    ``unknown``: usable only for a derivation under ASM_NO_UNLISTED_ADJUSTMENTS."""


def _total_expectation(rec: Any) -> _Expectation:
    """Compute subtotal (or line basis) plus and minus adjustments.

    ``expected`` is None when the computation cannot be made.
    """
    status, reason, expected, inputs, formula = _total_expectation_parts(rec)
    if reason != "adjustments_not_complete" or rec.adjustments_complete != "unknown":
        return _Expectation(status, reason, expected, inputs, formula)
    # Completeness unknown: compute the provisional value from a read subtotal and at
    # least one listed adjustment that is read and whose effect is known.
    subtotal = _val(rec.subtotal)
    listed = [a for a in rec.adjustments if a.effect != "included"]
    if subtotal is None or not listed:
        return _Expectation(status, reason, None, inputs, None)
    value = subtotal
    inputs = [_rp(rec, "subtotal")]
    for adj in listed:
        amount = _val(adj.amount)
        if adj.effect not in ("adds", "subtracts") or amount is None:
            return _Expectation(status, reason, None, inputs, None)
        inputs.append(_cp(rec, "adjustments", adj.adjustment_id, "amount"))
        value = value + amount if adj.effect == "adds" else value - amount
    return _Expectation(
        status, reason, None, inputs, FORMULA_SUBTOTAL_PLUS_ADJUSTMENTS, provisional=value
    )


def _total_expectation_parts(
    rec: Any,
) -> tuple[str, str | None, Decimal | None, list[str], str | None]:
    """(status_if_no_value, reason, expected, inputs, formula_id)."""
    inputs: list[str] = []
    subtotal = _val(rec.subtotal)
    formula = FORMULA_SUBTOTAL_PLUS_ADJUSTMENTS
    if subtotal is not None:
        basis = subtotal
        inputs.append(_rp(rec, "subtotal"))
    elif rec.subtotal.status != "absent":
        return "unverifiable", "subtotal_not_observed", None, [_rp(rec, "subtotal")], None
    elif rec.line_items and rec.items_complete == "complete":
        amounts = [_val(i.amount) for i in rec.line_items]
        inputs = [_cp(rec, "line_items", i.line_id, "amount") for i in rec.line_items]
        if any(a is None for a in amounts):
            return "unverifiable", "line_amount_not_observed", None, inputs, None
        if any(
            a.effect == "included" and a.scope != "line" and a.kind != "tax"
            for a in rec.adjustments
        ):
            return "unverifiable", "included_adjustment_basis_unclear", None, inputs, None
        basis = sum(amounts, Decimal("0"))
        formula = FORMULA_LINE_ITEMS_PLUS_ADJUSTMENTS
    else:
        return "not_applicable", "no_subtotal_or_complete_items", None, [], None
    if not _adjustments_complete(rec):
        return "unverifiable", "adjustments_not_complete", None, inputs, None
    expected = basis
    for adj in rec.adjustments:
        if adj.effect == "included":
            continue
        apath = _cp(rec, "adjustments", adj.adjustment_id, "amount")
        inputs.append(apath)
        if adj.effect == "unknown":
            return "unverifiable", "adjustment_effect_unknown", None, inputs, None
        amount = _val(adj.amount)
        if amount is None:
            return "unverifiable", "adjustment_not_observed", None, inputs, None
        expected = expected + amount if adj.effect == "adds" else expected - amount
    return "pass", None, expected, inputs, formula


_DERIVABLE_TOTAL = ("unreadable", "unknown")
"""Total statuses a derivation may fill. ``absent`` (nothing printed) is never filled."""


def _check_total_and_derive(ctx: _Ctx, rec: Any) -> None:
    rid = rec.record_id
    exp = _total_expectation(rec)
    status, reason, expected, inputs, formula = (
        exp.status,
        exp.reason,
        exp.expected,
        exp.inputs,
        exp.formula,
    )
    total_path = _rp(rec, "total")
    if (
        exp.provisional is not None
        and rec.total.status in _DERIVABLE_TOTAL
        and ctx.status(rid, CHK_LINE_SUM) != "fail"
    ):
        _add_check(
            ctx,
            CHK_TOTAL,
            rid,
            "unverifiable",
            reason="total_not_observed",
            inputs=[*inputs, total_path],
            expected=exp.provisional,
            arithmetic=True,
            assumptions=[ASM_NO_UNLISTED_ADJUSTMENTS],
            explanation="The stated total has no value and adjustment completeness is "
            "unknown. A total is derived assuming the listed adjustments are all there are; "
            "it never verifies itself.",
        )
        ctx.derived[total_path] = s.Resolution(
            value=_fmt(exp.provisional), origin="derived", formula_id=formula, input_fields=inputs
        )
        ctx.assumptions.append(
            s.AppliedAssumption(
                kind="other",
                value="no_unlisted_adjustments",
                authority="document_context",
                policy_id=ASM_NO_UNLISTED_ADJUSTMENTS,
                record_ids=[rid],
                fields=[total_path],
                explanation="Adjustment completeness is unknown; the derived total assumes "
                "the document has no adjustment beyond those listed.",
            )
        )
        return
    if expected is None:
        _add_check(
            ctx,
            CHK_TOTAL,
            rid,
            status,
            reason=reason,
            inputs=[*inputs, total_path],
            explanation="Subtotal plus and minus adjustments cannot be computed.",
        )
        return
    total = _val(rec.total)
    if total is None:
        _add_check(
            ctx,
            CHK_TOTAL,
            rid,
            "unverifiable",
            reason="total_not_observed",
            inputs=[*inputs, total_path],
            expected=expected,
            arithmetic=True,
            explanation="The stated total has no value. A derived total never verifies itself.",
        )
        line_sum = ctx.status(rid, CHK_LINE_SUM)
        if rec.total.status in _DERIVABLE_TOTAL and line_sum != "fail":
            ctx.derived[total_path] = s.Resolution(
                value=_fmt(expected), origin="derived", formula_id=formula, input_fields=inputs
            )
        return
    ok = _close(total, expected)
    _add_check(
        ctx,
        CHK_TOTAL,
        rid,
        "pass" if ok else "fail",
        inputs=[*inputs, total_path],
        observed=total,
        expected=expected,
        arithmetic=True,
        explanation=(
            "Subtotal plus and minus the listed adjustments equals the stated total."
            if ok
            else "Subtotal plus and minus the listed adjustments does not equal the stated total."
        ),
    )


def _check_cash_change(ctx: _Ctx, rec: s.ReceiptRecord) -> None:
    rid = rec.record_id
    inputs = [_rp(rec, "tendered"), _rp(rec, "total"), _rp(rec, "change")]
    if rec.tendered.status == "absent" and rec.change.status == "absent":
        _add_check(
            ctx,
            CHK_CASH_CHANGE,
            rid,
            "not_applicable",
            reason="no_cash_tender",
            inputs=inputs,
            explanation="No tendered amount or change is printed.",
        )
        return
    if _val(rec.payment_method) in ("card", "transfer"):
        # A point-of-sale slip may print "tendered" and "change 0.00" for a card
        # payment. That is not cash arithmetic and gives no support to the total.
        _add_check(
            ctx,
            CHK_CASH_CHANGE,
            rid,
            "not_applicable",
            reason="non_cash_tender",
            inputs=[*inputs, _rp(rec, "payment_method")],
            explanation="The payment method read is not cash; tendered and change are not "
            "cash arithmetic.",
        )
        return
    tendered, total, change = _val(rec.tendered), _val(rec.total), _val(rec.change)
    if tendered is None or total is None or change is None:
        _add_check(
            ctx,
            CHK_CASH_CHANGE,
            rid,
            "unverifiable",
            reason="operand_not_observed",
            inputs=inputs,
            explanation="Tendered, total or change has no value.",
        )
        return
    ok = _close(tendered - total, change)
    _add_check(
        ctx,
        CHK_CASH_CHANGE,
        rid,
        "pass" if ok else "fail",
        inputs=inputs,
        observed=change,
        expected=tendered - total,
        arithmetic=True,
        explanation="Tendered minus total equals change."
        if ok
        else "Tendered minus total does not equal the printed change.",
    )


def _check_invoice_balance(ctx: _Ctx, rec: s.InvoiceRecord) -> None:
    rid = rec.record_id
    inputs = [_rp(rec, "total"), _rp(rec, "amount_paid"), _rp(rec, "amount_due")]
    if rec.amount_due.status == "absent":
        _add_check(
            ctx,
            CHK_INVOICE_BALANCE,
            rid,
            "not_applicable",
            reason="amount_due_absent",
            inputs=inputs,
            explanation="No amount due is printed.",
        )
        return
    total, paid, due = _val(rec.total), _val(rec.amount_paid), _val(rec.amount_due)
    if rec.amount_paid.status == "absent" and total is not None and due is not None:
        if _close(total, due):
            _add_check(
                ctx,
                CHK_INVOICE_BALANCE,
                rid,
                "not_applicable",
                reason="amount_paid_absent",
                inputs=inputs,
                explanation="No amount paid is printed and the amount due equals the total.",
            )
        else:
            _add_check(
                ctx,
                CHK_INVOICE_BALANCE,
                rid,
                "unverifiable",
                reason="amount_paid_absent",
                inputs=inputs,
                observed=due,
                expected=total,
                explanation="The amount due differs from the total and no amount paid explains it.",
            )
        return
    if total is None or paid is None or due is None:
        _add_check(
            ctx,
            CHK_INVOICE_BALANCE,
            rid,
            "unverifiable",
            reason="operand_not_observed",
            inputs=inputs,
            explanation="Total, amount paid or amount due has no value.",
        )
        return
    ok = _close(total - paid, due)
    _add_check(
        ctx,
        CHK_INVOICE_BALANCE,
        rid,
        "pass" if ok else "fail",
        inputs=inputs,
        observed=due,
        expected=total - paid,
        arithmetic=True,
        explanation="Total minus amount paid equals the amount due."
        if ok
        else "Total minus amount paid does not equal the amount due.",
    )


def _check_due_date(ctx: _Ctx, rec: s.InvoiceRecord) -> None:
    rid = rec.record_id
    inputs = [_rp(rec, "document_date"), _rp(rec, "due_date")]
    if rec.due_date.status == "absent":
        _add_check(
            ctx,
            CHK_DUE_DATE,
            rid,
            "not_applicable",
            reason="due_date_absent",
            inputs=inputs,
            explanation="No due date is printed.",
        )
        return
    issued, due = _val(rec.document_date), _val(rec.due_date)
    if issued is None or due is None:
        _add_check(
            ctx,
            CHK_DUE_DATE,
            rid,
            "unverifiable",
            reason="date_not_resolved",
            inputs=inputs,
            explanation="The invoice date or due date has no resolved value.",
        )
        return
    ok = due >= issued
    _add_check(
        ctx,
        CHK_DUE_DATE,
        rid,
        "pass" if ok else "fail",
        inputs=inputs,
        observed=due.isoformat(),
        expected=f">={issued.isoformat()}",
        explanation="The due date is not before the invoice date."
        if ok
        else "The due date is before the invoice date.",
    )


def _amount_role_target(rec: Any) -> str:
    return invoice_amount_role(rec) if rec.record_type == "invoice" else "total"


def _amount_role_status(ctx: _Ctx, rec: Any, independent_only: bool) -> tuple[str, str | None]:
    target = _amount_role_target(rec)
    value = _val(getattr(rec, target))
    if value is None:
        return "not_applicable", f"{target}_not_observed"
    confusable = {
        _val(a.amount)
        for a in rec.additional_amounts
        if a.role in ("total_before_tip", "charged_in_other_currency")
    }
    if rec.record_type == "receipt" and ctx.status(rec.record_id, CHK_CASH_CHANGE) != "pass":
        confusable.add(_val(rec.tendered))  # exact tender is fine once change arithmetic holds
    if value in confusable:
        return "unverifiable", "total_equals_other_printed_amount"
    words = _DUE_ROLE_WORDS if target == "amount_due" else _TOTAL_ROLE_WORDS
    for ev in ctx.support[_rp(rec, target)].matched(independent_only):
        if _has_any_word(ev.text, words) and not _has_any_word(ev.text, _ROLE_CONFLICT_WORDS):
            return "pass", None
    return "unverifiable", "role_not_evidenced"


def _same_page(evs: list[_Ev], pages: list[int]) -> set[int]:
    found = {ev.item.page for ev in evs}
    return found & set(pages) if pages else found


def _sale_block_status(
    ctx: _Ctx, rec: s.ReceiptRecord, independent_only: bool
) -> tuple[str, str | None]:
    if rec.line_items or rec.items_complete != "not_itemized":
        return "unverifiable", "item_list_not_ruled_out"
    page_sets = []
    for name in ("merchant", "document_date", "total", "currency"):
        evs = ctx.support[_rp(rec, name)].matched(independent_only)
        if not evs:
            return "unverifiable", f"{name}_not_located"
        page_sets.append(_same_page(evs, rec.pages))
    common = set.intersection(*page_sets)
    if not common:
        return "unverifiable", "fields_on_different_pages"
    sharing = [
        r for r in ctx.extraction.records if r.record_id != rec.record_id and set(r.pages) & common
    ]
    if sharing:
        return "unverifiable", "page_shared_with_other_records"
    if _amount_role_status(ctx, rec, independent_only)[0] != "pass":
        return "unverifiable", "final_total_role_not_established"
    return "pass", None


_STRUCTURAL_REASONS = frozenset({"arithmetic_applies", "balance_arithmetic_applies"})
"""An evidence-based check that did not consult evidence because arithmetic applied."""


def _evidence_check(
    ctx: _Ctx,
    check_id: str,
    record_id: str | None,
    status_fn: Any,
    *,
    inputs: list[str],
    pass_text: str,
    fail_text: str,
    deps: Sequence[str] = (),
    early: Any = None,
    stale_prior: bool = False,
) -> None:
    """Run a check that inspects evidence.

    Under ``reverify`` there is no evidence. ``early`` returns the result when it
    follows from values alone (or None). Otherwise the earlier result is kept when
    no input or dependency (``deps``) was corrected; when one was, or when the
    earlier result did not come from evidence (``stale_prior``), the check is
    unverifiable, never passed.
    """
    if ctx.prior is not None:
        _rerun_evidence_check(
            ctx,
            check_id,
            record_id,
            inputs=inputs,
            pass_text=pass_text,
            fail_text=fail_text,
            deps=deps,
            early=early,
            stale_prior=stale_prior,
        )
        return
    status, reason = status_fn(False)
    _add_check(
        ctx,
        check_id,
        record_id,
        status,
        reason=reason,
        inputs=inputs,
        explanation=pass_text if status == "pass" else fail_text,
    )
    if status == "pass" and status_fn(True)[0] != "pass":
        ctx.flags.append(
            s.Flag(
                code=FLAG_GROUNDING_GAP_PREFIX + check_id,
                severity="info",
                record_ids=[record_id] if record_id else [],
                fields=inputs,
                explanation=f"{check_id} passes only with evidence produced by the extractor.",
            )
        )


def _rerun_evidence_check(
    ctx: _Ctx,
    check_id: str,
    record_id: str | None,
    *,
    inputs: list[str],
    pass_text: str,
    fail_text: str,
    deps: Sequence[str],
    early: Any,
    stale_prior: bool,
) -> None:
    assert ctx.prior is not None
    found = early() if early is not None else None
    if found is not None:
        status, reason = found
        _add_check(
            ctx,
            check_id,
            record_id,
            status,
            reason=reason,
            inputs=inputs,
            explanation=pass_text if status == "pass" else fail_text,
        )
        return
    prior = ctx.prior.check(record_id, check_id)
    touched = ctx.prior.touched([*inputs, *deps])
    if touched or stale_prior or (prior is not None and prior.reason_code in _STRUCTURAL_REASONS):
        _add_check(
            ctx,
            check_id,
            record_id,
            "unverifiable",
            reason=RSN_INPUT_HUMAN_CORRECTED,
            inputs=inputs,
            corrected=touched,
            explanation=f"{fail_text} This check rests on source evidence; after a person "
            "corrected the record it is not rerun and is not counted as passed.",
        )
        return
    if prior is None:
        _add_check(
            ctx,
            check_id,
            record_id,
            "unverifiable",
            reason=RSN_EVIDENCE_NOT_AVAILABLE,
            inputs=inputs,
            explanation=f"{fail_text} No earlier evidence-based result was available.",
        )
        return
    ctx.checks.append(prior)
    ctx.flags.extend(ctx.prior.record_flags(FLAG_GROUNDING_GAP_PREFIX + check_id, record_id))


def _role_deps(rec: Any) -> list[str]:
    """Fields the amount-role result rests on besides its evidence."""
    names = ["total", "amount_due"] if rec.record_type == "invoice" else ["total", "tendered"]
    if rec.record_type == "receipt":
        names.append("change")
    return [_rp(rec, n) for n in names] + [
        _cp(rec, "additional_amounts", a.amount_id, "amount") for a in rec.additional_amounts
    ]


def _sales_checks(ctx: _Ctx, rec: Any) -> None:
    rid = rec.record_id
    _check_line_sum(ctx, rec)
    _check_total_and_derive(ctx, rec)
    if rec.record_type == "receipt":
        _check_cash_change(ctx, rec)
    else:
        _check_invoice_balance(ctx, rec)
        _check_due_date(ctx, rec)
    _sales_currency_check(ctx, rec)
    target = _amount_role_target(rec)

    def role_early() -> tuple[str, str] | None:
        if _val(getattr(rec, target)) is None:
            return "not_applicable", f"{target}_not_observed"
        return None

    _evidence_check(
        ctx,
        CHK_AMOUNT_ROLE,
        rid,
        lambda ind: _amount_role_status(ctx, rec, ind),
        inputs=[_rp(rec, target)],
        pass_text=f"The {target} is printed beside a label that names its role.",
        fail_text=f"The role of the {target} could not be established from the cited text.",
        deps=_role_deps(rec),
        early=role_early,
    )
    if rec.record_type == "receipt":
        arithmetic = [ctx.status(rid, c) for c in ARITHMETIC_CHECKS["receipt"]]
        if any(st != "not_applicable" for st in arithmetic):
            _add_check(
                ctx,
                CHK_SALE_BLOCK,
                rid,
                "not_applicable",
                reason="arithmetic_applies",
                explanation="An arithmetic check applies; the sale-block alternative is not used.",
            )
        else:
            items_listed = bool(rec.line_items) or rec.items_complete != "not_itemized"
            _evidence_check(
                ctx,
                CHK_SALE_BLOCK,
                rid,
                lambda ind: _sale_block_status(ctx, rec, ind),
                inputs=[_rp(rec, n) for n in ("merchant", "document_date", "total", "currency")],
                pass_text="Merchant, date, total and currency sit in one itemless sale.",
                fail_text="The non-itemized sale block could not be established.",
                deps=_role_deps(rec),
                early=lambda: ("unverifiable", "item_list_not_ruled_out") if items_listed else None,
            )


# --------------------------------------------------------------------------- #
# Bank checks
# --------------------------------------------------------------------------- #


def _bank_lines(ctx: _Ctx) -> list[s.BankLineRecord]:
    return [r for r in ctx.extraction.records if r.record_type == "bank_line"]


def _balance_results(
    lines: list[s.BankLineRecord], statement: s.StatementContext | None
) -> dict[str, tuple[str, str | None, Decimal | None, Decimal | None, list[str]]]:
    """Running-balance result per line for one ordering of the lines."""
    results = {}
    complete = statement is not None and statement.lines_complete == "complete"
    for i, line in enumerate(lines):
        path = _rp(line, "balance_after")
        if line.balance_after.status != "read" or line.balance_after.value is None:
            status, reason = _unresolved_reason(line.balance_after, "balance_after")
            results[line.record_id] = (status, reason, None, None, [path])
            continue
        inputs = [_rp(line, "amount"), path]
        running = Decimal("0")
        prior: Decimal | None = None
        prior_reason = None
        j = i - 1
        while j >= 0:
            earlier = lines[j]
            if earlier.balance_after.status == "read" and earlier.balance_after.value is not None:
                prior = earlier.balance_after.value
                inputs.insert(0, _rp(earlier, "balance_after"))
                break
            if earlier.balance_after.status != "absent":
                prior_reason = "prior_balance_not_observed"
                break
            if _val(earlier.amount) is None:
                prior_reason = "intermediate_amount_not_observed"
                break
            running += earlier.amount.value
            inputs.insert(0, _rp(earlier, "amount"))
            j -= 1
        if prior is None and prior_reason is None:
            opening = statement.opening_balance if statement else None
            if complete and opening is not None and _val(opening) is not None:
                prior = opening.value
                inputs.insert(0, "statement/opening_balance")
            else:
                prior_reason = "no_prior_balance"
        amount = _val(line.amount)
        if prior is None or amount is None:
            reason = prior_reason or "amount_not_observed"
            status = "not_applicable" if reason == "no_prior_balance" else "unverifiable"
            results[line.record_id] = (status, reason, None, None, inputs)
            continue
        expected = prior + running + amount
        status = "pass" if _close(line.balance_after.value, expected) else "fail"
        results[line.record_id] = (status, None, line.balance_after.value, expected, inputs)
    return results


def _bank_balance_checks(ctx: _Ctx) -> None:
    lines = _bank_lines(ctx)
    statement = ctx.extraction.statement
    forward = _balance_results(lines, statement)
    chosen, order_note = forward, []
    if any(r[0] == "fail" for r in forward.values()):
        backward = _balance_results(list(reversed(lines)), statement)
        if not any(r[0] == "fail" for r in backward.values()) and any(
            r[0] == "pass" for r in backward.values()
        ):
            chosen, order_note = backward, ["lines_listed_newest_first"]
    for line in lines:
        status, reason, observed, expected, inputs = chosen[line.record_id]
        _add_check(
            ctx,
            CHK_BANK_BALANCE,
            line.record_id,
            status,
            reason=reason,
            inputs=inputs,
            observed=observed,
            expected=expected,
            arithmetic=status in ("pass", "fail"),
            assumptions=order_note if status in ("pass", "fail") else [],
            explanation={
                "pass": "The previous balance plus this amount equals the printed balance.",
                "fail": "The previous balance plus this amount does not equal the printed balance.",
            }.get(status, "Running-balance arithmetic could not be applied to this line."),
        )
    if statement is None or not lines:
        return
    inputs = [
        "statement/opening_balance",
        *[_rp(r, "amount") for r in lines],
        "statement/closing_balance",
    ]
    opening, closing = _val(statement.opening_balance), _val(statement.closing_balance)
    if statement.lines_complete != "complete" or opening is None or closing is None:
        _add_check(
            ctx,
            CHK_BANK_OPENING_CLOSING,
            None,
            "not_applicable",
            reason="balances_or_complete_lines_missing",
            inputs=inputs,
            explanation="Opening and closing balances with a complete line list are needed.",
        )
        return
    amounts = [_val(r.amount) for r in lines]
    if any(a is None for a in amounts):
        _add_check(
            ctx,
            CHK_BANK_OPENING_CLOSING,
            None,
            "unverifiable",
            reason="amount_not_observed",
            inputs=inputs,
            explanation="At least one line amount has no value.",
        )
        return
    expected = opening + sum(amounts, Decimal("0"))
    ok = _close(closing, expected)
    _add_check(
        ctx,
        CHK_BANK_OPENING_CLOSING,
        None,
        "pass" if ok else "fail",
        inputs=inputs,
        observed=closing,
        expected=expected,
        arithmetic=True,
        explanation="Opening balance plus all line amounts equals the closing balance."
        if ok
        else "Opening balance plus all line amounts does not equal the closing balance.",
    )


def _check_date_in_period(ctx: _Ctx, line: s.BankLineRecord) -> None:
    st = ctx.extraction.statement
    rid = line.record_id
    inputs = [_rp(line, "posting_date"), "statement/period_start", "statement/period_end"]
    if st is None:
        _add_check(
            ctx,
            CHK_DATE_IN_PERIOD,
            rid,
            "not_applicable",
            reason="no_statement_context",
            inputs=inputs,
            explanation="No statement context was extracted.",
        )
        return
    bounds = []
    for name in ("period_start", "period_end"):
        obs = getattr(st, name)
        if obs.status == "absent":
            continue
        if _val(obs) is None:
            _add_check(
                ctx,
                CHK_DATE_IN_PERIOD,
                rid,
                "unverifiable",
                reason="period_not_resolved",
                inputs=inputs,
                explanation="A printed statement period bound has no value.",
            )
            return
        bounds.append(name)
    if not bounds:
        _add_check(
            ctx,
            CHK_DATE_IN_PERIOD,
            rid,
            "not_applicable",
            reason="period_not_stated",
            inputs=inputs,
            explanation="The statement prints no period.",
        )
        return
    posted = _val(line.posting_date)
    inputs = [_rp(line, "posting_date"), *[f"statement/{b}" for b in bounds]]
    if posted is None:
        _add_check(
            ctx,
            CHK_DATE_IN_PERIOD,
            rid,
            "unverifiable",
            reason="posting_date_not_resolved",
            inputs=inputs,
            explanation="The posting date has no resolved value.",
        )
        return
    start = st.period_start.value if "period_start" in bounds else None
    end = st.period_end.value if "period_end" in bounds else None
    ok = (start is None or posted >= start) and (end is None or posted <= end)
    _add_check(
        ctx,
        CHK_DATE_IN_PERIOD,
        rid,
        "pass" if ok else "fail",
        inputs=inputs,
        observed=posted.isoformat(),
        expected=f"{start.isoformat() if start else ''}..{end.isoformat() if end else ''}",
        explanation="The posting date lies inside the statement period."
        if ok
        else "The posting date lies outside the statement period.",
    )


def _row_key(ctx: _Ctx, ev: _Ev) -> tuple[Any, ...]:
    item = ev.item
    if isinstance(item, s.TableCell):
        return ("cell", ev.run_id, item.page, item.table_id, item.row)
    if isinstance(item, s.TextSpan) and item.line is not None:
        anchor = _row_anchor(ctx, ev)
        line = item.line if anchor is None else anchor
        return ("line", ev.run_id, item.page, item.representation_id, line)
    return ("item", item.evidence_id)


def _bank_row_status(
    ctx: _Ctx, line: s.BankLineRecord, independent_only: bool
) -> tuple[str, str | None]:
    keys = []
    for name in ("posting_date", "description", "amount"):
        evs = ctx.support[_rp(line, name)].matched(independent_only)
        if not evs:
            return "unverifiable", f"{name}_not_located"
        keys.append({_row_key(ctx, ev) for ev in evs})
    if set.intersection(*keys):
        return "pass", None
    return "unverifiable", "fields_not_in_one_row"


def _column_direction(ctx: _Ctx, ev: _Ev) -> int | None:
    cell = ev.item
    if not isinstance(cell, s.TableCell):
        return None
    signs = set()
    for other in ctx.evidence.values():
        h = other.item
        if (
            isinstance(h, s.TableCell)
            and h.is_header
            and other.run_id == ev.run_id
            and h.page == cell.page
            and h.table_id == cell.table_id
            and h.col <= cell.col < h.col + h.col_span
            and other.independent == ev.independent
        ):
            if _has_any_word(h.text, _DEBIT_WORDS):
                signs.add(-1)
            if _has_any_word(h.text, _CREDIT_WORDS):
                signs.add(1)
    return signs.pop() if len(signs) == 1 else None


def _direction_early(ctx: _Ctx, line: s.BankLineRecord) -> tuple[str, str | None] | None:
    """The direction result that follows from values alone, or None."""
    amount = _val(line.amount)
    if amount is None:
        return "not_applicable", "amount_not_observed"
    if amount == 0:
        return "not_applicable", "zero_amount"
    if ctx.prior is None:
        return None  # with evidence at hand, the printed direction is read first
    if ctx.status(line.record_id, CHK_BANK_BALANCE) == "pass":
        prior = ctx.prior.check(line.record_id, CHK_BANK_DIRECTION)
        contradicted = (
            prior is not None
            and prior.status == "fail"
            and prior.reason_code == RSN_DIRECTION_CONTRADICTED
        )
        if contradicted and not ctx.prior.touched([_rp(line, "amount")]):
            # The source printed the other direction and nobody changed the amount.
            return "fail", RSN_DIRECTION_CONTRADICTED
        return "pass", None
    return None


def _direction_status(
    ctx: _Ctx, line: s.BankLineRecord, independent_only: bool
) -> tuple[str, str | None]:
    """A printed direction that contradicts the sign fails the check even when the
    running balance agrees: the balance and the amount can be misread together."""
    amount = _val(line.amount)
    if amount is None:
        return "not_applicable", "amount_not_observed"
    if amount == 0:
        return "not_applicable", "zero_amount"
    want = 1 if amount > 0 else -1
    agree = contradict = False
    for ev in ctx.support[_rp(line, "amount")].cited:
        if independent_only and not ev.independent or ev.text is None:
            continue
        for token in _amount_tokens(ev.text):
            if token.magnitude != abs(amount):
                continue
            sign = token.sign if token.sign is not None else _column_direction(ctx, ev)
            if sign == want:
                agree = True
            elif sign is not None:
                contradict = True
    if contradict:
        return "fail", RSN_DIRECTION_CONTRADICTED
    if agree or ctx.status(line.record_id, CHK_BANK_BALANCE) == "pass":
        return "pass", None
    return "unverifiable", "direction_not_evidenced"


def _currency_policy(ctx: _Ctx) -> BatchPolicy | None:
    """The caller's batch policy when it declares a currency and covers this source."""
    policy = ctx.batch_policy
    if policy is None or policy.currency is None:
        return None
    if policy.source_ids is not None and ctx.extraction.source_id not in policy.source_ids:
        return None
    return policy


def _assumable(obs: s.CurrencyObservation, code: str) -> bool:
    """No currency was read: absent, unknown, or ambiguous with ``code`` a candidate."""
    if obs.status in ("absent", "unknown"):
        return True
    norm = obs.normalization
    return (
        obs.status == "read"
        and obs.value is None
        and norm is not None
        and norm.outcome == "ambiguous"
        and code in norm.candidates
    )


def _carry_currency(ctx: _Ctx, rec: Any) -> bool:
    """Under ``reverify``: keep the earlier CURRENCY result of a record whose currency
    nobody corrected (it depends only on that field, the statement header and the
    batch policy). True when the check is settled here."""
    if ctx.prior is None:
        return False
    rid, path = rec.record_id, _rp(rec, "currency")
    prior = ctx.prior.check(rid, CHK_CURRENCY)
    if path in ctx.prior.corrected:
        if rec.record_type != "bank_line" and prior is not None and ctx.batch_policy is None:
            # A batch policy applied, but its declared code cannot be recovered.
            _add_check(
                ctx,
                CHK_CURRENCY,
                rid,
                "unverifiable",
                reason=RSN_INPUT_HUMAN_CORRECTED,
                inputs=[path],
                explanation="The declared batch currency cannot be recovered to compare "
                "with the corrected currency.",
            )
            return True
        return False
    if prior is None:
        return False
    ctx.checks.append(prior)
    ctx.assumptions.extend(ctx.prior.record_currency.get(rid, []))
    for code in (FLAG_GROUNDING_GAP_PREFIX + CHK_CURRENCY, FLAG_CURRENCY_DIFFERS_FROM_BATCH):
        ctx.flags.extend(ctx.prior.record_flags(code, rid))
    return True


def _assume(ctx: _Ctx, assumption: s.AppliedAssumption) -> bool:
    """Record an assumption. Under ``reverify`` an assumption kept from the earlier
    document that already covers the record's currency is not repeated."""
    if ctx.prior is not None and assumption.kind == "currency":
        if any(currency_assumptions_for(ctx.assumptions, r) for r in assumption.record_ids):
            return False
    ctx.assumptions.append(assumption)
    return True


def _apply_batch_currency(ctx: _Ctx, rec: Any, policy: BatchPolicy, explanation: str) -> None:
    rid, path = rec.record_id, _rp(rec, "currency")
    added = _assume(
        ctx,
        s.AppliedAssumption(
            kind="currency",
            value=policy.currency,
            authority="batch_policy",
            policy_id=policy.policy_id,
            record_ids=[rid],
            fields=[path],
            explanation=explanation,
        ),
    )
    if added and policy.source_ids is None:
        ctx.flags.append(
            s.Flag(
                code=FLAG_GROUNDING_GAP_PREFIX + CHK_CURRENCY,
                severity="info",
                record_ids=[rid],
                fields=[path],
                explanation="The batch currency policy is not scoped to named sources.",
            )
        )


def _sales_currency_check(ctx: _Ctx, rec: Any) -> None:
    """Receipts and invoices: the declared batch currency fills an unread currency.

    Runs only when a batch policy declares a currency for this source; without one
    the record is handled exactly as before (the required-field rule alone).
    """
    if _carry_currency(ctx, rec):
        return
    policy = _currency_policy(ctx)
    if policy is None:
        return
    rid, path, declared = rec.record_id, _rp(rec, "currency"), policy.currency
    value = _val(rec.currency)
    if value is not None:
        if value == declared:
            _add_check(
                ctx,
                CHK_CURRENCY,
                rid,
                "pass",
                inputs=[path],
                explanation=f"The record prints the declared batch currency {declared}.",
            )
            return
        _add_check(
            ctx,
            CHK_CURRENCY,
            rid,
            "unverifiable",
            reason="differs_from_batch_policy",
            inputs=[path],
            explanation=f"The record prints {value}; the batch policy declares {declared}. "
            "The printed currency is kept.",
        )
        ctx.flags.append(
            s.Flag(
                code=FLAG_CURRENCY_DIFFERS_FROM_BATCH,
                severity="review",
                record_ids=[rid],
                fields=[path],
                evidence_refs=list(rec.currency.evidence_refs),
                explanation=f"The printed currency {value} differs from the currency "
                f"{declared} declared by batch policy {policy.policy_id}.",
            )
        )
        return
    if not _assumable(rec.currency, declared):
        return  # unreadable, or ambiguous without the declared code: left unresolved
    _apply_batch_currency(
        ctx,
        rec,
        policy,
        f"The record's currency is {rec.currency.status} with no read code; the caller's "
        "batch policy applies.",
    )
    _add_check(
        ctx,
        CHK_CURRENCY,
        rid,
        "pass",
        inputs=[path],
        explanation=f"The batch policy currency {declared} applies to this record.",
        assumptions=[f"{policy.policy_id}:{declared}"],
    )


def _currency_check(ctx: _Ctx, line: s.BankLineRecord) -> None:
    if _carry_currency(ctx, line):
        return
    rid = line.record_id
    path = _rp(line, "currency")
    st = ctx.extraction.statement
    policy = _currency_policy(ctx)
    batch_currency = policy.currency if policy is not None else None
    header = _val(st.currency) if st is not None else None
    line_value = _val(line.currency)
    # With a declared batch currency, an unknown or ambiguous line currency is handled
    # as if absent: the statement header first, then the batch policy.
    no_line_currency = line.currency.status == "absent" or (
        batch_currency is not None
        and line_value is None
        and _assumable(line.currency, batch_currency)
    )

    def add(status: str, reason: str | None, text: str, inputs: list[str], notes=()) -> None:
        _add_check(
            ctx,
            CHK_CURRENCY,
            rid,
            status,
            reason=reason,
            inputs=inputs,
            explanation=text,
            assumptions=list(notes),
        )

    if not no_line_currency:
        if line_value is None:
            add(
                "unverifiable",
                "line_currency_not_resolved",
                "The line prints a currency that has no resolved code.",
                [path],
            )
            return
        for other, name in (
            (header, "statement header"),
            (batch_currency if header is None else None, "batch policy"),
        ):
            if other is not None and other != line_value:
                add(
                    "fail",
                    "currency_conflict",
                    f"The line currency {line_value} conflicts with the {name} ({other}).",
                    [path, "statement/currency"],
                )
                return
        add(
            "pass",
            None,
            "The line prints its currency.",
            [path, "statement/currency"] if header else [path],
        )
        return
    if st is None:
        add(
            "fail",
            "no_statement_context",
            "The line prints no currency and there is no statement context.",
            [path],
        )
        return
    if st.currency.status != "absent":
        if header is None:
            add(
                "fail",
                "header_currency_unclear",
                "The statement header currency is unreadable, unknown or ambiguous.",
                [path, "statement/currency"],
            )
            return
        if batch_currency is not None and batch_currency != header:
            add(
                "fail",
                "assumption_conflict",
                f"The batch currency {batch_currency} conflicts with the header ({header}).",
                [path, "statement/currency"],
            )
            return
        _assume(
            ctx,
            s.AppliedAssumption(
                kind="currency",
                value=header,
                authority="document_context",
                policy_id=ASM_CURRENCY_FROM_HEADER,
                record_ids=[rid],
                fields=[path],
                explanation="The line has no read currency; the statement header currency applies.",
            ),
        )
        add(
            "pass",
            None,
            f"The statement header currency {header} applies to this line.",
            [path, "statement/currency"],
            [f"{ASM_CURRENCY_FROM_HEADER}:{header}"],
        )
        return
    if batch_currency is None:
        add(
            "unverifiable",
            "no_currency_source",
            "Neither the line nor the statement header prints a currency and no batch policy "
            "supplies one.",
            [path, "statement/currency"],
        )
        return
    _apply_batch_currency(
        ctx,
        line,
        policy,
        "No currency is read on the line or the statement header; the caller's batch "
        "policy applies.",
    )
    add(
        "pass",
        None,
        f"The batch policy currency {batch_currency} applies to this line.",
        [path, "statement/currency"],
        [f"{policy.policy_id}:{batch_currency}"],
    )


def _bank_checks(ctx: _Ctx) -> None:
    _bank_balance_checks(ctx)
    for line in _bank_lines(ctx):
        rid = line.record_id
        _check_date_in_period(ctx, line)
        _currency_check(ctx, line)
        balance_inputs: list[str] = []
        stale = False
        if ctx.prior is not None:
            for found in (
                ctx.prior.check(rid, CHK_BANK_BALANCE),
                _find(ctx, rid, CHK_BANK_BALANCE),
            ):
                balance_inputs.extend(found.inputs if found else [])
            # An earlier pass that came from the balance, not from evidence.
            stale = ctx.prior.status(rid, CHK_BANK_BALANCE) == "pass"
        _evidence_check(
            ctx,
            CHK_BANK_DIRECTION,
            rid,
            lambda ind, ln=line: _direction_status(ctx, ln, ind),
            inputs=[_rp(line, "amount")],
            pass_text="The sign agrees with a printed sign, debit/credit column or balance.",
            fail_text="The direction of the amount could not be confirmed from the source.",
            deps=balance_inputs,
            early=lambda ln=line: _direction_early(ctx, ln),
            stale_prior=stale,
        )
        if ctx.status(rid, CHK_BANK_BALANCE) != "not_applicable":
            _add_check(
                ctx,
                CHK_BANK_ROW,
                rid,
                "not_applicable",
                reason="balance_arithmetic_applies",
                explanation="Running-balance arithmetic applies; the row alternative is not used.",
            )
        else:
            _evidence_check(
                ctx,
                CHK_BANK_ROW,
                rid,
                lambda ind, ln=line: _bank_row_status(ctx, ln, ind),
                inputs=[_rp(line, n) for n in ("posting_date", "description", "amount")],
                pass_text="Date, description and amount are located in one statement row.",
                fail_text="Date, description and amount could not be placed in one row.",
            )


# --------------------------------------------------------------------------- #
# Recordless sources
# --------------------------------------------------------------------------- #


def _recordless_status(ctx: _Ctx, independent_only: bool) -> tuple[str, str | None]:
    items = [ev for ev in ctx.evidence.values() if ev.independent or not independent_only]
    if not items:
        return "unverifiable", "no_evidence"
    if ctx.gaps:
        return "unverifiable", "evidence_gaps"
    for ev in items:
        if ev.text and any(t.has_symbol or t.decimals == 2 for t in _amount_tokens(ev.text)):
            return "unverifiable", "possible_transaction_text"
    if independent_only:
        # Page count is not an input to verify(), so full page coverage cannot be shown.
        return "unverifiable", "page_coverage_unknown"
    return "pass", None


# --------------------------------------------------------------------------- #
# Flags
# --------------------------------------------------------------------------- #


def _required_flags(ctx: _Ctx, rec: Any) -> None:
    for name in required_fields(rec):
        path = _rp(rec, name)
        obs = getattr(rec, name)
        if obs.value is not None:
            continue
        if (
            name == "currency"
            and ctx.status(rec.record_id, CHK_CURRENCY) == "pass"
            and currency_assumptions_for(ctx.assumptions, rec.record_id)
        ):
            continue  # filled by the statement header or the declared batch currency
        derived = path in ctx.derived
        norm = obs.normalization.outcome if obs.normalization else None
        if obs.status == "read" and norm == "ambiguous":
            code = FLAG_REQUIRED_AMBIGUOUS
        elif obs.status == "read":
            code = FLAG_REQUIRED_NORMALIZATION_FAILED
        else:
            code = {
                "absent": FLAG_REQUIRED_ABSENT,
                "unreadable": FLAG_REQUIRED_UNREADABLE,
                "unknown": FLAG_REQUIRED_UNKNOWN,
            }[obs.status]
        ctx.flags.append(
            s.Flag(
                code=code,
                severity="review" if derived else "blocking",
                record_ids=[rec.record_id],
                fields=[path],
                evidence_refs=list(obs.evidence_refs),
                explanation=f"Required field {name} is {obs.status}"
                + (f" with {norm} normalization" if norm in ("ambiguous", "failed") else "")
                + ("; a derived value is proposed." if derived else "."),
            )
        )
        if derived:
            res = ctx.derived[path]
            assumed = [
                a.policy_id
                for a in ctx.assumptions
                if path in a.fields and a.policy_id == ASM_NO_UNLISTED_ADJUSTMENTS
            ]
            ctx.flags.append(
                s.Flag(
                    code=FLAG_DERIVED_TOTAL,
                    severity="review",
                    record_ids=[rec.record_id],
                    fields=[path, *res.input_fields],
                    evidence_refs=list(obs.evidence_refs),
                    explanation=f"Total derived as {res.value} by {res.formula_id}"
                    + (f" under assumption {', '.join(assumed)}" if assumed else "")
                    + ". Confirm it against the source.",
                )
            )


def _material_paths(ctx: _Ctx, known: Iterable[str] | None = None) -> list[str]:
    """Required fields and the operands of decided checks, among ``known`` paths
    (default: the paths whose support was assessed)."""
    known = set(ctx.support if known is None else known)
    paths: list[str] = []
    for rec in ctx.extraction.records:
        paths.extend(_rp(rec, n) for n in required_fields(rec))
    for check in ctx.checks:
        if check.status in ("pass", "fail"):
            paths.extend(check.inputs)
    return list(dict.fromkeys(p for p in paths if p in known))


def _record_of(path: str) -> list[str]:
    parts = path.split("/")
    return [parts[1]] if parts[0] == "records" else []


def _support_flags(ctx: _Ctx, verdicts: dict[str, s.FieldVerdict]) -> None:
    material = _material_paths(ctx)
    material_set = set(material)
    for path in material:
        sup = ctx.support[path]
        verdict = verdicts[path]
        if sup.obs.value is None:
            continue
        if verdict.support == "unsupported" and sup.kind != "enum":
            ctx.flags.append(
                s.Flag(
                    code=FLAG_UNSUPPORTED_MATERIAL_VALUE,
                    severity="review",
                    record_ids=_record_of(path),
                    fields=[path],
                    evidence_refs=list(sup.obs.evidence_refs),
                    explanation="No cited evidence contains this value as a whole token.",
                )
            )
        if sup.kind == "date" and not sup.matches and sup.ambiguous:
            ctx.flags.append(
                s.Flag(
                    code=FLAG_DATE_ORDER_UNCONFIRMED,
                    severity="review",
                    record_ids=_record_of(path),
                    fields=[path],
                    evidence_refs=[ev.evidence_id for ev in sup.ambiguous],
                    explanation="The printed date fits this value only under one of two "
                    "day/month orders.",
                )
            )
        if (
            sup.kind == "date"
            and sup.matches
            and all(r == SUP_DATE_YEARLESS for _, r in sup.matches)
        ):
            rid = _record_of(path)
            if not (rid and ctx.status(rid[0], CHK_DATE_IN_PERIOD) == "pass"):
                ctx.flags.append(
                    s.Flag(
                        code=FLAG_DATE_YEAR_NOT_PRINTED,
                        severity="review",
                        record_ids=rid,
                        fields=[path],
                        evidence_refs=[ev.evidence_id for ev in sup.matched()],
                        explanation="The cited text prints no year and no statement period "
                        "confirms it.",
                    )
                )
    for path, sup in ctx.support.items():
        if sup.unresolved_refs:
            ctx.flags.append(
                s.Flag(
                    code=FLAG_EVIDENCE_REF_UNRESOLVED,
                    severity="review" if path in material_set else "info",
                    record_ids=_record_of(path),
                    fields=[path],
                    explanation="Cited evidence IDs do not resolve in the extraction or the "
                    f"supplied bundles: {', '.join(sup.unresolved_refs)}.",
                )
            )


def _document_flags(ctx: _Ctx, rejected_bundles: list[str]) -> None:
    ext = ctx.extraction
    no_records = not ext.records
    for error in ext.errors:
        ctx.flags.append(
            s.Flag(
                code=FLAG_EXTRACTION_ERROR,
                severity="blocking" if no_records else "review",
                explanation=f"Extraction error {error.code}"
                + (f" on page {error.page}" if error.page else "")
                + ".",
            )
        )
    if ext.records_complete != "complete":
        ctx.flags.append(
            s.Flag(
                code=FLAG_INCOMPLETE_RECORD_LIST,
                severity="blocking" if no_records else "review",
                explanation=f"The extractor declares its record list {ext.records_complete}.",
            )
        )
    if ctx.prior is not None:
        ctx.flags.extend(ctx.prior.code_flags(FLAG_EVIDENCE_BUNDLE_MISMATCH))
    elif rejected_bundles:
        ctx.flags.append(
            s.Flag(
                code=FLAG_EVIDENCE_BUNDLE_MISMATCH,
                severity="review",
                explanation="Evidence bundles for a different source or content hash were "
                f"ignored: {', '.join(rejected_bundles)}.",
            )
        )
    for rec in ext.records:
        if rec.record_type == "bank_line":
            continue
        if _val(rec.payment_method) == "split":
            ctx.flags.append(
                s.Flag(
                    code=FLAG_SPLIT_TENDER,
                    severity="review",
                    record_ids=[rec.record_id],
                    fields=[_rp(rec, "payment_method")],
                    explanation="Split tender is outside the one-to-one payment scope.",
                )
            )
        if _val(rec.payment_state) == "partially_paid":
            ctx.flags.append(
                s.Flag(
                    code=FLAG_PARTIAL_PAYMENT,
                    severity="review",
                    record_ids=[rec.record_id],
                    fields=[_rp(rec, "payment_state")],
                    explanation="Partial payment is outside the one-to-one payment scope.",
                )
            )


def _looks_like_injection(text: str) -> bool:
    return any(p.search(line) for line in text.splitlines() or [text] for p in _INJECTION_PATTERNS)


def _injection_flag(ctx: _Ctx) -> None:
    """Flag text that addresses an AI or gives instructions. Never acted on."""
    if ctx.prior is not None:
        ctx.flags.extend(ctx.prior.code_flags(FLAG_PROMPT_INJECTION))  # about the source text
        return
    refs = sorted(
        ev.evidence_id for ev in ctx.evidence.values() if ev.text and _looks_like_injection(ev.text)
    )
    fields = []
    for path, obs in s.iter_observations(ctx.extraction):
        texts = [obs.raw_text] + ([obs.value] if isinstance(obs.value, str) else [])
        if any(t and _looks_like_injection(t) for t in texts):
            fields.append(path)
    if refs or fields:
        ctx.flags.append(
            s.Flag(
                code=FLAG_PROMPT_INJECTION,
                severity="review",
                fields=fields,
                evidence_refs=refs,
                explanation="The document contains text addressed to an automated reader or "
                "giving instructions. It was not acted on.",
            )
        )


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #


def _run_checks(ctx: _Ctx) -> None:
    extraction = ctx.extraction
    for rec in extraction.records:
        if rec.record_type in ("receipt", "invoice"):
            _sales_checks(ctx, rec)
    if _bank_lines(ctx):
        _bank_checks(ctx)
    if not extraction.records:
        _evidence_check(
            ctx,
            CHK_RECORDLESS_SCAN,
            None,
            lambda ind: _recordless_status(ctx, ind),
            inputs=[],
            pass_text="The evidence shows no amount that could be an in-scope transaction.",
            fail_text="The verifier could not confirm that the source holds no transactions.",
        )


def _failed_check_flags(ctx: _Ctx) -> None:
    for check in ctx.checks:
        if check.status == "fail":
            ctx.flags.append(
                s.Flag(
                    code=f"{FLAG_CHECK_FAILED}:{check.check_id}",
                    severity="blocking",
                    record_ids=[check.record_id] if check.record_id else [],
                    fields=check.inputs,
                    explanation=check.explanation,
                )
            )


def _routed(unrouted: s.VerifiedDocument) -> s.VerifiedDocument:
    from intake_engine import route as routing  # route.py imports this module's constants

    routings = [d for policy in routing.POLICIES for d in routing.route(unrouted, policy)]
    return s.VerifiedDocument(**{**dict(unrouted), "routings": routings})


def verify(
    extraction: s.ExtractionResult,
    evidence_bundles: Sequence[s.EvidenceBundle],
    *,
    rules_version: str = RULES_VERSION,
    batch_policy: BatchPolicy | None = None,
) -> s.VerifiedDocument:
    """Verify one extraction and route it under both policies."""
    index, used, rejected, gaps = _build_index(extraction, evidence_bundles)
    ctx = _Ctx(extraction, rules_version, batch_policy, index, gaps)
    for path, obs in s.iter_observations(extraction):
        ctx.support[path] = _assess_support(ctx, path, obs)
    _assess_bank_support(ctx)
    _run_checks(ctx)

    verdicts = {path: _verdict(sup, ctx.derived.get(path)) for path, sup in ctx.support.items()}
    for rec in extraction.records:
        _required_flags(ctx, rec)
    _support_flags(ctx, verdicts)
    _document_flags(ctx, rejected)
    _injection_flag(ctx)
    _failed_check_flags(ctx)

    return _routed(
        s.VerifiedDocument(
            extraction=extraction,
            evidence_bundle_ids=used,
            rules_version=rules_version,
            field_verdicts=verdicts,
            checks=ctx.checks,
            flags=ctx.flags,
            assumptions=ctx.assumptions,
        )
    )


# --------------------------------------------------------------------------- #
# Re-verification after human corrections
# --------------------------------------------------------------------------- #

_VERIFY_FLAGS = frozenset(
    {
        FLAG_REQUIRED_ABSENT,
        FLAG_REQUIRED_UNREADABLE,
        FLAG_REQUIRED_UNKNOWN,
        FLAG_REQUIRED_AMBIGUOUS,
        FLAG_REQUIRED_NORMALIZATION_FAILED,
        FLAG_DERIVED_TOTAL,
        FLAG_INCOMPLETE_RECORD_LIST,
        FLAG_EXTRACTION_ERROR,
        FLAG_UNSUPPORTED_MATERIAL_VALUE,
        FLAG_EVIDENCE_REF_UNRESOLVED,
        FLAG_EVIDENCE_BUNDLE_MISMATCH,
        FLAG_DATE_ORDER_UNCONFIRMED,
        FLAG_DATE_YEAR_NOT_PRINTED,
        FLAG_PROMPT_INJECTION,
        FLAG_SPLIT_TENDER,
        FLAG_PARTIAL_PAYMENT,
        FLAG_CURRENCY_DIFFERS_FROM_BATCH,
    }
)


def _written_by_verify(flag: s.Flag) -> bool:
    return flag.code in _VERIFY_FLAGS or flag.code.startswith(
        (f"{FLAG_CHECK_FAILED}:", FLAG_GROUNDING_GAP_PREFIX)
    )


def _record_currency_assumption(a: s.AppliedAssumption) -> str | None:
    """The record ID when this is one record's currency assumption, as verify writes it."""
    if a.kind == "currency" and len(a.record_ids) == 1:
        if a.fields == [f"records/{a.record_ids[0]}/currency"]:
            return a.record_ids[0]
    return None


def _prior_of(document: s.VerifiedDocument) -> _Prior:
    corrected = {
        path: v.resolution
        for path, v in sorted(document.field_verdicts.items())
        if v.resolution.origin == "human_corrected"
    }
    kept, per_record = [], {}
    for a in document.assumptions:
        rid = _record_currency_assumption(a)
        if rid is not None:
            per_record.setdefault(rid, []).append(a)
        elif a.policy_id != ASM_NO_UNLISTED_ADJUSTMENTS:
            kept.append(a)
    return _Prior(document, corrected, kept, per_record)


def _recovered_policy(document: s.VerifiedDocument) -> BatchPolicy | None:
    """The declared batch currency, recovered from an assumption that applied it."""
    for a in document.assumptions:
        if a.kind == "currency" and a.authority == "batch_policy":
            unscoped = any(
                f.code == FLAG_GROUNDING_GAP_PREFIX + CHK_CURRENCY for f in document.flags
            )
            scope = None if unscoped else frozenset({document.extraction.source_id})
            return BatchPolicy(a.policy_id, a.value, scope)
    return None


def _unknown(cls: type[s.Observation[Any]]) -> s.Observation[Any]:
    return cls(value=None, status="unknown")


def _new_child(list_name: str, child_id: str) -> Any:
    """A line, adjustment or other amount a person added. Nothing about it is known
    except the fields the person sets; an adjustment's effect stays unknown."""
    if list_name == "line_items":
        return s.LineItem(
            line_id=child_id,
            description=_unknown(s.TextObservation),
            amount=_unknown(s.AmountObservation),
            quantity=_unknown(s.AmountObservation),
            unit_price=_unknown(s.AmountObservation),
        )
    if list_name == "adjustments":
        return s.Adjustment(
            adjustment_id=child_id,
            kind="other",
            label=_unknown(s.TextObservation),
            amount=_unknown(s.AmountObservation),
            effect="unknown",
            scope="unknown",
        )
    return s.AdditionalAmount(
        amount_id=child_id,
        role="other",
        label=_unknown(s.TextObservation),
        amount=_unknown(s.AmountObservation),
        currency=_unknown(s.CurrencyObservation),
    )


_CHILD_ID_FIELDS = {
    "line_items": "line_id",
    "adjustments": "adjustment_id",
    "additional_amounts": "amount_id",
}


def _effective_observation(
    original: s.Observation[Any], resolution: s.Resolution
) -> s.Observation[Any]:
    """The human value as a read observation. "No value" keeps an unread status, or
    becomes ``unknown`` when the extractor had read something."""
    cls = type(original)
    if resolution.value is not None:
        return cls(value=resolution.value, status="read")
    status = original.status if original.status != "read" else "unknown"
    return cls(value=None, status=status, evidence_refs=list(original.evidence_refs))


def _effective_record(record: Any, corrections: list[tuple[list[str], s.Resolution]]) -> Any:
    updates: dict[str, Any] = {}
    children = {
        name: list(getattr(record, name)) for name in _CHILD_ID_FIELDS if hasattr(record, name)
    }
    for rest, resolution in corrections:
        if len(rest) == 1:
            original = getattr(record, rest[0], None)
            if isinstance(original, s.Observation):
                updates[rest[0]] = _effective_observation(original, resolution)
            continue
        list_name, child_id, name = rest
        if list_name not in children:
            continue
        items = children[list_name]
        id_field = _CHILD_ID_FIELDS[list_name]
        index = next((i for i, c in enumerate(items) if getattr(c, id_field) == child_id), None)
        if index is None:
            items.append(_new_child(list_name, child_id))
            index = len(items) - 1
        child = items[index]
        original = getattr(child, name, None)
        if isinstance(original, s.Observation):
            items[index] = child.model_copy(
                update={name: _effective_observation(original, resolution)}
            )
    return record.model_copy(update={**updates, **children})


def _effective_extraction(
    extraction: s.ExtractionResult, corrected: dict[str, s.Resolution]
) -> s.ExtractionResult:
    """A working copy in which every human-corrected field reads as the human value.

    Used only to compute checks. The VerifiedDocument keeps the original extraction.
    """
    by_record: dict[str, list[tuple[list[str], s.Resolution]]] = {}
    for path, resolution in corrected.items():
        parts = path.split("/")
        if parts[0] == "records":
            by_record.setdefault(parts[1], []).append((parts[2:], resolution))
    if not by_record:
        return extraction
    records = [
        _effective_record(r, by_record[r.record_id]) if r.record_id in by_record else r
        for r in extraction.records
    ]
    return extraction.model_copy(update={"records": records})


def _reverified_verdicts(
    ctx: _Ctx, document: s.VerifiedDocument, observed: dict[str, s.Observation[Any]]
) -> dict[str, s.FieldVerdict]:
    """Corrected verdicts are kept, derivations recomputed, the rest carried over.

    A field with no earlier verdict (a document not written by ``verify``) gets the
    verdict ``verify`` gives a value with no evidence.
    """
    old = document.field_verdicts
    verdicts: dict[str, s.FieldVerdict] = {}
    for path, obs in observed.items():
        prior = old.get(path)
        bare = _Support(path=path, obs=obs, kind=_kind(obs))
        if prior is not None and prior.resolution.origin == "human_corrected":
            verdicts[path] = prior
        elif path in ctx.derived:
            verdicts[path] = _verdict(bare, ctx.derived[path])
        elif prior is None or prior.resolution.origin == "derived":
            verdicts[path] = _verdict(bare, None)
        else:
            verdicts[path] = prior
    for path, prior in old.items():
        verdicts.setdefault(path, prior)  # a line or adjustment a person added
    return verdicts


def _carried_support_flags(
    ctx: _Ctx, verdicts: dict[str, s.FieldVerdict], observed: dict[str, s.Observation[Any]]
) -> None:
    """The support flags of ``verify``, from verdicts and earlier flags. A corrected
    field needs no evidence support and carries none of these flags."""
    assert ctx.prior is not None
    corrected = ctx.prior.corrected
    material = _material_paths(ctx, observed)
    for path in material:
        obs = observed[path]
        if path in corrected or obs.value is None:
            continue
        if verdicts[path].support == "unsupported" and _kind(obs) != "enum":
            ctx.flags.append(
                s.Flag(
                    code=FLAG_UNSUPPORTED_MATERIAL_VALUE,
                    severity="review",
                    record_ids=_record_of(path),
                    fields=[path],
                    evidence_refs=list(obs.evidence_refs),
                    explanation="No cited evidence contains this value as a whole token.",
                )
            )
        ctx.flags.extend(ctx.prior.field_flags(FLAG_DATE_ORDER_UNCONFIRMED, path))
        rid = _record_of(path)
        if not (rid and ctx.status(rid[0], CHK_DATE_IN_PERIOD) == "pass"):
            ctx.flags.extend(ctx.prior.field_flags(FLAG_DATE_YEAR_NOT_PRINTED, path))
    material_set = set(material) - set(corrected)
    for path in observed:
        for flag in ctx.prior.field_flags(FLAG_EVIDENCE_REF_UNRESOLVED, path):
            severity = "review" if path in material_set else "info"
            ctx.flags.append(flag.model_copy(update={"severity": severity}))


def reverify(document: s.VerifiedDocument) -> s.VerifiedDocument:
    """Re-verify a verified document after review, without its evidence bundles.

    The effective value of a field is the human-corrected resolution where one
    exists, otherwise what the verifier resolved before. The extraction is not
    changed. Value-only checks (arithmetic, dates, balances, currency) and the
    bounded total derivation are recomputed from effective values; a corrected
    total is never overwritten. Evidence-based checks keep their earlier result
    unless an input was corrected, in which case they are unverifiable. Verdicts
    of uncorrected, non-derived fields and the assumptions the verifier does not
    recompute are carried over. Flags and both routings are recomputed.

    For a document with no corrections the result equals what ``verify`` wrote.
    """
    prior = _prior_of(document)
    effective = _effective_extraction(document.extraction, prior.corrected)
    ctx = _Ctx(effective, document.rules_version, _recovered_policy(document), {}, [], prior=prior)
    ctx.assumptions.extend(prior.kept_assumptions)
    ctx.flags.extend(f for f in document.flags if not _written_by_verify(f))
    _run_checks(ctx)

    observed = dict(s.iter_observations(document.extraction))
    verdicts = _reverified_verdicts(ctx, document, observed)
    for rec in effective.records:
        _required_flags(ctx, rec)
    _carried_support_flags(ctx, verdicts, observed)
    _document_flags(ctx, [])
    _injection_flag(ctx)
    _failed_check_flags(ctx)

    return _routed(
        s.VerifiedDocument(
            extraction=document.extraction,
            evidence_bundle_ids=document.evidence_bundle_ids,
            rules_version=document.rules_version,
            field_verdicts=verdicts,
            checks=ctx.checks,
            flags=ctx.flags,
            assumptions=ctx.assumptions,
        )
    )
