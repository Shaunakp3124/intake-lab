"""Model JSON (shaped by ``model_schema``) to contract objects.

No business logic: nothing here checks arithmetic, assigns support, derives a
value or routes a record. The mapping only:

* converts strings to contract types (Decimal from string, strict ISO dates,
  ISO currency codes, enum members, four-digit card suffixes);
* turns the model's five statuses into the contract's four plus a normalization
  (``ambiguous`` becomes ``read`` with no value, the raw text and candidates);
* masks account and card digits so no run of five or more digits is stored;
* resolves cited evidence: span IDs must exist in the bundles the model was shown,
  quote IDs must name a quote the model returned in an arm that permits quotes.
  Anything else is dropped and counted, never passed through;
* gives records and their children IDs from their position.

A value the contract rejects degrades that one field to ``read`` with no value,
the raw text kept and a ``failed`` normalization. A record that still cannot be
built raises ``MappingError`` and the adapter fails the whole document.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from pydantic import ValidationError

from intake_engine import schema as s

_DECIMAL_RE = re.compile(r"-?\d+(\.\d+)?")
_ISO_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_CURRENCY_RE = re.compile(r"[A-Z]{3}")
_LONG_DIGITS_RE = re.compile(r"\d{5,}")
_GROUPED_NUMBER_RE = re.compile(r"\d(?:[ -]?\d){11,18}")
"""A card-like number written in groups, such as ``4111 1111 1111 4417``."""
_CARD_CHARS_RE = re.compile(r"[\d\s*xX•.\-]+")
_PAYMENT_METHODS = ("cash", "card", "transfer", "split", "other")
_PAYMENT_STATES = ("paid", "unpaid", "partially_paid")
_MAX_LISTED_PATHS = 20


class MappingError(Exception):
    """The model output cannot be expressed in the contract at all."""


@dataclass(frozen=True)
class MappingContext:
    run_id: str
    page_count: int
    known_span_ids: frozenset[str]
    """IDs of the evidence items rendered into the request. Nothing else may be cited."""
    allow_quotes: bool
    quote_producer: s.Producer


@dataclass
class Mapped:
    document_type: str
    records_complete: str
    records: list[Any]
    statement: s.StatementContext | None
    produced_evidence: list[s.ImageRegion]
    diagnostics: list[str]


@dataclass
class _Diag:
    paths: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    counts: dict[str, int] = field(default_factory=lambda: defaultdict(int))

    def note(self, key: str, path: str, n: int = 1) -> None:
        self.counts[key] += n
        if path not in self.paths[key]:
            self.paths[key].append(path)

    def lines(self) -> list[str]:
        out = []
        for key in sorted(self.counts):
            paths = [p for p in self.paths[key] if p]
            shown = ", ".join(paths[:_MAX_LISTED_PATHS])
            more = " ..." if len(paths) > _MAX_LISTED_PATHS else ""
            out.append(f"{key}={self.counts[key]}" + (f": {shown}{more}" if shown else ""))
        return out


def _mask(text: str | None) -> tuple[str | None, bool]:
    """Replace all but the last four digits of any run of five or more digits with ``*``."""
    if text is None:
        return None, False

    def keep_last_four(match: re.Match) -> str:
        chars = list(match.group())
        digit_positions = [i for i, c in enumerate(chars) if c.isdigit()]
        for i in digit_positions[:-4]:
            chars[i] = "*"
        return "".join(chars)

    masked = _LONG_DIGITS_RE.sub(keep_last_four, _GROUPED_NUMBER_RE.sub(keep_last_four, text))
    return masked, masked != text


# Each parser returns (contract value, normalization or None, problem or None).
def _parse_text(value: str):
    return value, None, None


# A model sometimes returns the printed form instead of the plain decimal it was
# asked for. Two printed forms have only one reading and are accepted: a leading
# plus sign, and comma thousands groups in front of a dot decimal part.
_PRINTED_DECIMAL_RE = re.compile(r"([+-]?)(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?")


def _parse_amount(value: str):
    if _DECIMAL_RE.fullmatch(value):
        return value, None, None
    printed = _PRINTED_DECIMAL_RE.fullmatch(value)
    if printed and ("," not in value or printed.group(3)):
        sign = "-" if printed.group(1) == "-" else ""
        return sign + printed.group(2).replace(",", "") + (printed.group(3) or ""), None, None
    return None, None, "not a plain decimal string"


_PRINTED_AMOUNT_TOKEN_RE = re.compile(r"(?<![\d.,])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![\d.,])")


def _contradicts_printed(value: str | None, raw_text: str | None) -> bool:
    """True when the printed text holds exactly one amount with one reading and the
    normalised value has a different magnitude. The sign is not compared: a bank
    amount takes its sign from a column or marker, not from the digits."""
    if value is None or raw_text is None:
        return False
    tokens = _PRINTED_AMOUNT_TOKEN_RE.findall(raw_text)
    if len(tokens) != 1:
        return False
    try:
        printed = Decimal(tokens[0].replace(",", ""))
        return abs(Decimal(value)) != printed
    except ArithmeticError:
        return False


def _parse_date(value: str):
    if _ISO_DATE_RE.fullmatch(value):
        try:
            return date.fromisoformat(value), None, None
        except ValueError:
            pass
    return None, None, "not a valid ISO date"


def _parse_currency(value: str):
    if _CURRENCY_RE.fullmatch(value):
        return value, None, None
    return None, None, "not a three-letter ISO 4217 code"


def _parse_card(value: str):
    if re.fullmatch(r"\d{4}", value):
        return value, None, None
    digits = re.sub(r"\D", "", value)
    if _CARD_CHARS_RE.fullmatch(value) and len(digits) >= 4:
        norm = s.Normalization(outcome="normalized", rule_id="last_four_digits")
        return digits[-4:], norm, None
    return None, None, "not a four-digit card suffix"


def _parse_enum(allowed: tuple[str, ...]):
    def parse(value: str):
        if value in allowed:
            return value, None, None
        return None, None, "not an allowed value"

    return parse


_PARSERS = {
    "text": _parse_text,
    "amount": _parse_amount,
    "date": _parse_date,
    "currency": _parse_currency,
    "card": _parse_card,
    "account": _parse_text,
    "payment_method": _parse_enum(_PAYMENT_METHODS),
    "payment_state": _parse_enum(_PAYMENT_STATES),
}


class _Mapper:
    def __init__(self, ctx: MappingContext):
        self.ctx = ctx
        self.diag = _Diag()
        self.quote_ids: dict[str, str] = {}
        self.evidence: list[s.ImageRegion] = []

    # ---------------------------------------------------------------- evidence

    def quotes(self, raw_quotes: list[dict]) -> None:
        if raw_quotes and not self.ctx.allow_quotes:
            self.diag.note("quotes_not_permitted_dropped", "", len(raw_quotes))
            return
        for index, quote in enumerate(raw_quotes, start=1):
            local = quote["id"].strip()
            text = quote["text"].strip()
            page = quote["page"]
            if not local or local in self.quote_ids:
                self.diag.note("quotes_invalid_dropped", f"quotes/{index}:id")
                continue
            if not text:
                self.diag.note("quotes_invalid_dropped", f"quotes/{index}:text")
                continue
            if not 1 <= page <= self.ctx.page_count:
                self.diag.note("quotes_invalid_dropped", f"quotes/{index}:page")
                continue
            evidence_id = f"{self.ctx.run_id}:q{index}"
            self.quote_ids[local] = evidence_id
            self.evidence.append(
                s.ImageRegion(
                    evidence_id=evidence_id,
                    page=page,
                    producer=self.ctx.quote_producer,
                    reported_text=text,
                )
            )

    def refs(self, raw_refs: list[str], path: str) -> list[str]:
        out: list[str] = []
        for ref in raw_refs:
            ref = ref.strip()
            if ref in self.ctx.known_span_ids:
                resolved = ref
            elif ref in self.quote_ids:
                resolved = self.quote_ids[ref]
            else:
                self.diag.note("unknown_refs_dropped", path)
                continue
            if resolved not in out:
                out.append(resolved)
        return out

    # ---------------------------------------------------------------- fields

    def obs(self, raw: dict, cls: type, kind: str, path: str, rule_id: str | None = None):
        status = raw["status"]
        value = raw["value"]
        raw_text = raw["raw_text"]
        candidates = list(raw["candidates"])
        refs = self.refs(raw["refs"], path)
        if kind in ("account", "card"):
            masked_any = False
            value, changed = _mask(value) if kind == "account" else (value, False)
            masked_any |= changed
            raw_text, changed = _mask(raw_text)
            masked_any |= changed
            masked_candidates = []
            for candidate in candidates:
                candidate, changed = _mask(candidate)
                masked_any |= changed
                masked_candidates.append(candidate)
            candidates = masked_candidates
            if masked_any:
                self.diag.note("digits_masked", path)
        if status != "ambiguous" and candidates:
            self.diag.note("candidates_ignored", path)
        if value == "":
            value = None
        if raw_text == "":
            raw_text = None
        try:
            return self._build(cls, kind, path, status, value, raw_text, candidates, refs, rule_id)
        except ValidationError:
            self.diag.note("fields_rejected", path)
            return cls(value=None, status="unknown", evidence_refs=refs)

    def _build(self, cls, kind, path, status, value, raw_text, candidates, refs, rule_id):
        if status == "ambiguous":
            if value is not None:
                self.diag.note("values_dropped_for_status", path)
            text = raw_text or value
            if not text:
                self.diag.note("ambiguous_without_text", path)
                return cls(value=None, status="unknown", evidence_refs=refs)
            norm = s.Normalization(outcome="ambiguous", rule_id=rule_id, candidates=candidates)
            return cls(
                value=None, status="read", evidence_refs=refs, raw_text=text, normalization=norm
            )
        if status == "read":
            if value is None:
                if raw_text is None:
                    self.diag.note("read_without_text", path)
                    return cls(value=None, status="unknown", evidence_refs=refs)
                self.diag.note("fields_degraded", path)
                norm = s.Normalization(outcome="failed", note="no normalised value given")
                return cls(
                    value=None,
                    status="read",
                    evidence_refs=refs,
                    raw_text=raw_text,
                    normalization=norm,
                )
            parsed, norm, problem = _PARSERS[kind](value)
            if problem is None and kind == "amount" and _contradicts_printed(parsed, raw_text):
                problem = "normalised value differs from the printed amount"
            if problem is not None:
                self.diag.note("fields_degraded", path)
                failed = s.Normalization(outcome="failed", rule_id=rule_id, note=problem)
                text = raw_text if raw_text is not None else _mask(value)[0]
                return cls(
                    value=None,
                    status="read",
                    evidence_refs=refs,
                    raw_text=text,
                    normalization=failed,
                )
            if rule_id is not None:
                norm = s.Normalization(outcome="normalized", rule_id=rule_id)
            return cls(
                value=parsed,
                status="read",
                evidence_refs=refs,
                raw_text=raw_text,
                normalization=norm,
            )
        if value is not None:
            self.diag.note("values_dropped_for_status", path)
        return cls(value=None, status=status, evidence_refs=refs, raw_text=raw_text)

    def text(self, raw, path):
        return self.obs(raw, s.TextObservation, "text", path)

    def amount(self, raw, path, rule_id=None):
        return self.obs(raw, s.AmountObservation, "amount", path, rule_id)

    def date(self, raw, path):
        return self.obs(raw, s.DateObservation, "date", path)

    def currency(self, raw, path):
        return self.obs(raw, s.CurrencyObservation, "currency", path)

    def card(self, raw, path):
        return self.obs(raw, s.CardLast4Observation, "card", path)

    # ---------------------------------------------------------------- records

    def pages(self, raw_pages: list[int], path: str) -> list[int]:
        valid = sorted({p for p in raw_pages if 1 <= p <= self.ctx.page_count})
        dropped = len([p for p in raw_pages if not 1 <= p <= self.ctx.page_count])
        if dropped:
            self.diag.note("pages_out_of_range_dropped", path, dropped)
        return valid

    def record(self, raw: dict, index: int):
        rid = f"r{index}"
        base = f"records/{rid}"
        common = {
            "record_id": rid,
            "pages": self.pages(raw["pages"], f"{base}/pages"),
            "currency": self.currency(raw["currency"], f"{base}/currency"),
        }
        if raw["record_type"] == "bank_line":
            return s.BankLineRecord(
                **common,
                posting_date=self.date(raw["posting_date"], f"{base}/posting_date"),
                transaction_date=self.date(raw["transaction_date"], f"{base}/transaction_date"),
                description=self.text(raw["description"], f"{base}/description"),
                amount=self.amount(raw["amount"], f"{base}/amount", raw["amount_sign_rule"]),
                balance_after=self.amount(raw["balance_after"], f"{base}/balance_after"),
                reference=self.text(raw["reference"], f"{base}/reference"),
                card_last4=self.card(raw["card_last4"], f"{base}/card_last4"),
            )
        line_items = [
            s.LineItem(
                line_id=f"l{n}",
                description=self.text(item["description"], f"{base}/line_items/l{n}/description"),
                amount=self.amount(item["amount"], f"{base}/line_items/l{n}/amount"),
                quantity=self.amount(item["quantity"], f"{base}/line_items/l{n}/quantity"),
                unit_price=self.amount(item["unit_price"], f"{base}/line_items/l{n}/unit_price"),
            )
            for n, item in enumerate(raw["line_items"], start=1)
        ]
        adjustments = []
        for n, adj in enumerate(raw["adjustments"], start=1):
            path = f"{base}/adjustments/a{n}"
            line_ids = []
            for position in adj["line_indexes"]:
                if 1 <= position <= len(line_items) and f"l{position}" not in line_ids:
                    line_ids.append(f"l{position}")
                else:
                    self.diag.note("line_indexes_dropped", f"{path}/line_ids")
            adjustments.append(
                s.Adjustment(
                    adjustment_id=f"a{n}",
                    kind=adj["kind"],
                    label=self.text(adj["label"], f"{path}/label"),
                    amount=self.amount(adj["amount"], f"{path}/amount"),
                    effect=adj["effect"],
                    scope=adj["scope"],
                    line_ids=line_ids,
                )
            )
        additional = [
            s.AdditionalAmount(
                amount_id=f"x{n}",
                role=extra["role"],
                label=self.text(extra["label"], f"{base}/additional_amounts/x{n}/label"),
                amount=self.amount(extra["amount"], f"{base}/additional_amounts/x{n}/amount"),
                currency=self.currency(
                    extra["currency"], f"{base}/additional_amounts/x{n}/currency"
                ),
            )
            for n, extra in enumerate(raw["additional_amounts"], start=1)
        ]
        sales = {
            **common,
            "merchant": self.text(raw["merchant"], f"{base}/merchant"),
            "document_date": self.date(raw["document_date"], f"{base}/document_date"),
            "document_ref": self.text(raw["document_ref"], f"{base}/document_ref"),
            "line_items": line_items,
            "items_complete": raw["items_complete"],
            "subtotal": self.amount(raw["subtotal"], f"{base}/subtotal"),
            "adjustments": adjustments,
            "adjustments_complete": raw["adjustments_complete"],
            "total": self.amount(raw["total"], f"{base}/total"),
            "additional_amounts": additional,
            "amount_paid": self.amount(raw["amount_paid"], f"{base}/amount_paid"),
            "payment_state": self.obs(
                raw["payment_state"],
                s.PaymentStateObservation,
                "payment_state",
                f"{base}/payment_state",
            ),
            "payment_method": self.obs(
                raw["payment_method"],
                s.PaymentMethodObservation,
                "payment_method",
                f"{base}/payment_method",
            ),
            "card_last4": self.card(raw["card_last4"], f"{base}/card_last4"),
        }
        if raw["record_type"] == "receipt":
            return s.ReceiptRecord(
                **sales,
                tendered=self.amount(raw["tendered"], f"{base}/tendered"),
                change=self.amount(raw["change"], f"{base}/change"),
                payer=self.text(raw["payer"], f"{base}/payer"),
            )
        return s.InvoiceRecord(
            **sales,
            due_date=self.date(raw["due_date"], f"{base}/due_date"),
            terms=self.text(raw["terms"], f"{base}/terms"),
            amount_due=self.amount(raw["amount_due"], f"{base}/amount_due"),
            bill_to=self.text(raw["bill_to"], f"{base}/bill_to"),
        )

    def statement(self, raw: dict | None) -> s.StatementContext | None:
        if raw is None:
            return None
        return s.StatementContext(
            account_id=self.obs(
                raw["account_id"], s.MaskedAccountObservation, "account", "statement/account_id"
            ),
            account_owner=self.text(raw["account_owner"], "statement/account_owner"),
            currency=self.currency(raw["currency"], "statement/currency"),
            period_start=self.date(raw["period_start"], "statement/period_start"),
            period_end=self.date(raw["period_end"], "statement/period_end"),
            opening_balance=self.amount(raw["opening_balance"], "statement/opening_balance"),
            closing_balance=self.amount(raw["closing_balance"], "statement/closing_balance"),
            lines_complete=raw["lines_complete"],
        )


def map_output(data: dict, ctx: MappingContext) -> Mapped:
    """Convert schema-valid model output into contract objects.

    ``data`` must already satisfy ``model_schema.MODEL_SCHEMA``.
    """
    mapper = _Mapper(ctx)
    mapper.quotes(data["quotes"])
    try:
        statement = mapper.statement(data["statement"])
        records = [mapper.record(raw, n) for n, raw in enumerate(data["records"], start=1)]
    except ValidationError as exc:
        location = "/".join(str(part) for part in exc.errors()[0]["loc"]) if exc.errors() else ""
        raise MappingError(f"contract rejected a record or statement at {location}") from exc
    return Mapped(
        document_type=data["document_type"],
        records_complete=data["records_complete"],
        records=records,
        statement=statement,
        produced_evidence=mapper.evidence,
        diagnostics=mapper.diag.lines(),
    )
