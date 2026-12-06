"""Evaluator-owned ground truth for protocol v0.1 draft."""

import re
import unicodedata
from datetime import date
from decimal import Decimal
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, model_validator

from intake_engine import schema
from intake_engine.schema import Ident, ObservationStatus, Sha256

LABEL_VERSION = "0.1.0-rc2"
ValueKind = Literal["text", "identifier", "currency", "date", "decimal", "enum"]
# Read the discriminated union and observation classes from the canonical schema.
_RECORD_MODELS = get_args(get_args(schema.SourceRecord)[0])
RecordType = Literal[tuple(model.model_fields["record_type"].default for model in _RECORD_MODELS)]
Relation = schema.MatchLink.model_fields["relation"].annotation

_OBSERVATION_KINDS: dict[type, ValueKind] = {
    schema.AmountObservation: "decimal",
    schema.CardLast4Observation: "identifier",
    schema.CurrencyObservation: "currency",
    schema.DateObservation: "date",
    schema.PaymentMethodObservation: "enum",
    schema.PaymentStateObservation: "enum",
    schema.TextObservation: "text",
}
_IDENTIFIER_FIELDS = {"document_ref", "reference"}


def _scalar_fields(model: type[BaseModel]) -> dict[str, ValueKind]:
    return {
        name: "identifier" if name in _IDENTIFIER_FIELDS else _OBSERVATION_KINDS[info.annotation]
        for name, info in model.model_fields.items()
        if isinstance(info.annotation, type) and issubclass(info.annotation, schema.Observation)
    }


RECORD_FIELDS: dict[RecordType, dict[str, ValueKind]] = {
    model.model_fields["record_type"].default: _scalar_fields(model) for model in _RECORD_MODELS
}
_CHILD_FIELDS = {
    "line_items": _scalar_fields(schema.LineItem),
    "adjustments": _scalar_fields(schema.Adjustment),
}
REQUIRED_FIELDS = {
    "receipt": frozenset({"merchant", "document_date", "total", "currency"}),
    "invoice": frozenset({"merchant", "document_date", "currency"}),
    "bank_line": frozenset({"posting_date", "description", "amount", "currency"}),
}
_ENUM_VALUES = {
    "payment_state": frozenset(get_args(schema.PaymentState)),
    "payment_method": frozenset(get_args(schema.PaymentMethod)),
}


def canonical_value(kind: ValueKind, value: str) -> str | Decimal:
    if kind == "decimal":
        if re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", value) is None:
            raise ValueError("expected a plain decimal")
        return Decimal(value)
    if kind == "date":
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError("expected YYYY-MM-DD")
        return value
    if kind == "currency":
        if re.fullmatch(r"[A-Za-z]{3}", value) is None:
            raise ValueError("expected a three-letter currency code")
        return value.upper()
    if kind == "text":
        value = " ".join(unicodedata.normalize("NFC", value).casefold().split())
    elif kind == "identifier":
        value = unicodedata.normalize("NFC", value).strip()
    if not value:
        raise ValueError("expected a nonempty value")
    return value


class LabelModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DerivedLabel(LabelModel):
    value: str
    formula_id: Ident


class FieldLabel(LabelModel):
    status: ObservationStatus
    value: str | None = None
    allow_null: bool = False
    material: bool = False
    raw_text: str | None = None
    ambiguity_candidates: tuple[str, ...] = ()
    derived: DerivedLabel | None = None

    @model_validator(mode="after")
    def _coherent_truth(self) -> "FieldLabel":
        if self.allow_null != (self.value is None):
            raise ValueError("labels must explicitly allow null, and only for a null value")
        if self.status != "read" and self.value is not None:
            raise ValueError("an unread field cannot have an observed value")
        if self.status == "read" and self.value is None and not self.raw_text:
            raise ValueError("a readable but unresolved field needs the source transcription")
        if self.ambiguity_candidates and (
            self.status != "read"
            or not self.allow_null
            or len(set(self.ambiguity_candidates)) != len(self.ambiguity_candidates)
            or len(self.ambiguity_candidates) < 2
        ):
            raise ValueError("ambiguity needs readable null truth and distinct candidates")
        if self.derived is not None and (self.status != "unreadable" or not self.allow_null):
            raise ValueError("the draft derivation allowlist requires an unreadable source field")
        return self


class CurrencyAssumptionLabel(LabelModel):
    value: str
    authority: Literal["batch_policy", "document_context"]
    policy_id: Ident

    @model_validator(mode="after")
    def _currency_code(self) -> "CurrencyAssumptionLabel":
        schema.CurrencyObservation(status="read", value=self.value)
        return self


class RecordLabel(LabelModel):
    record_id: Ident
    record_type: RecordType
    pages: tuple[int, ...] = ()
    fields: dict[str, FieldLabel]
    invoice_amount_role: Literal["total", "amount_due"] | None = None
    currency_assumption: CurrencyAssumptionLabel | None = None
    eligible: bool
    ineligibility_reason: str | None = None
    line_items: dict[Ident, dict[str, FieldLabel]] | None = None
    adjustments: dict[Ident, dict[str, FieldLabel]] | None = None

    @property
    def required_fields(self) -> frozenset[str]:
        base = REQUIRED_FIELDS[self.record_type]
        if self.invoice_amount_role is not None:
            return base | {self.invoice_amount_role}
        return base

    @model_validator(mode="after")
    def _record_truth(self) -> "RecordLabel":
        if (self.invoice_amount_role is not None) != (self.record_type == "invoice"):
            raise ValueError("exactly invoices need a primary amount role")
        if any(page < 1 for page in self.pages) or len(set(self.pages)) != len(self.pages):
            raise ValueError("pages must be positive and distinct")
        kinds = RECORD_FIELDS[self.record_type]
        if self.fields.keys() != kinds.keys():
            missing = sorted(kinds.keys() - self.fields.keys())
            unexpected = sorted(self.fields.keys() - kinds.keys())
            raise ValueError(f"scalar observation fields differ: {missing=}, {unexpected=}")
        for name, label in self.fields.items():
            values = label.ambiguity_candidates + (() if label.value is None else (label.value,))
            for value in values:
                canonical_value(kinds[name], value)
                if name in _ENUM_VALUES and value not in _ENUM_VALUES[name]:
                    raise ValueError(f"unknown {name}")
                if name == "card_last4":
                    schema.CardLast4Observation(status="read", value=value)
            if label.derived is not None:
                if name != "total" or self.record_type == "bank_line":
                    raise ValueError("only a sales record's grand total is derivable in v0.1")
                canonical_value("decimal", label.derived.value)
        for collection, child_kinds in _CHILD_FIELDS.items():
            children = getattr(self, collection)
            if children is None:
                continue
            if self.record_type == "bank_line":
                raise ValueError(f"{collection} does not apply to bank lines")
            for child_id, fields in children.items():
                if fields.keys() != child_kinds.keys():
                    raise ValueError(f"{collection}/{child_id} needs every scalar observation")
                for name, label in fields.items():
                    values = label.ambiguity_candidates
                    if label.value is not None:
                        values += (label.value,)
                    for value in values:
                        canonical_value(child_kinds[name], value)
                    if label.derived is not None:
                        raise ValueError("only a sales record's grand total is derivable in v0.1")
        if self.currency_assumption is not None:
            if self.record_type != "bank_line" or self.fields["currency"].status != "absent":
                raise ValueError("a bank currency assumption needs an absent line currency")
        if self.eligible == bool(self.ineligibility_reason):
            raise ValueError("ineligible records need a reason, eligible records have none")
        if self.eligible and any(
            label.allow_null
            for name, label in self.fields.items()
            if (name in self.required_fields or (label.material and label.status != "absent"))
            and (name != "currency" or self.currency_assumption is None)
        ):
            raise ValueError("eligible records need resolved required and present material fields")
        return self


class FixtureLabel(LabelModel):
    fixture_id: Ident
    source_id: Ident
    content_sha256: Sha256
    origin: Literal["original", "reconstructed", "synthetic"]
    transformation: tuple[str, ...] = ()
    parent_fixture_id: Ident | None = None
    document_group: Ident
    template_family: Ident
    vendor_group: Ident
    split_group: Ident
    split: Literal["development", "calibration", "holdout"]
    records: tuple[RecordLabel, ...] = ()
    expected_source_failure: bool = False

    @model_validator(mode="after")
    def _fixture_truth(self) -> "FixtureLabel":
        if self.parent_fixture_id is not None and (
            not self.transformation or self.parent_fixture_id == self.fixture_id
        ):
            raise ValueError("a parent requires a transformation and distinct fixture ID")
        if self.expected_source_failure and self.records:
            raise ValueError("an intentionally invalid source cannot assert readable records")
        if len({record.record_id for record in self.records}) != len(self.records):
            raise ValueError("labelled record IDs must be unique within a fixture")
        return self


class LabelRecordRef(LabelModel):
    fixture_id: Ident
    record_id: Ident

    @property
    def key(self) -> tuple[str, str]:
        return self.fixture_id, self.record_id


class ExpectedLink(LabelModel):
    a: LabelRecordRef
    b: LabelRecordRef
    relation: Relation

    @property
    def key(self) -> tuple[str, tuple[str, str], tuple[str, str]]:
        a, b = sorted((self.a.key, self.b.key))
        return self.relation, a, b


class LabelSet(LabelModel):
    schema_version: Literal[LABEL_VERSION] = LABEL_VERSION
    dataset_version: Ident
    fixtures: tuple[FixtureLabel, ...]
    expected_links: tuple[ExpectedLink, ...] | None = None

    @model_validator(mode="after")
    def _closed_manifest(self) -> "LabelSet":
        by_fixture = {fixture.fixture_id: fixture for fixture in self.fixtures}
        if len(by_fixture) != len(self.fixtures):
            raise ValueError("fixture IDs must be unique")
        if len({fixture.source_id for fixture in self.fixtures}) != len(self.fixtures):
            raise ValueError("source IDs must be unique within a scored manifest")
        groups: dict[tuple[str, str], tuple[str, str]] = {}
        records: dict[tuple[str, str], FixtureLabel] = {}
        for fixture in self.fixtures:
            for name in ("document_group", "template_family", "vendor_group", "split_group"):
                key = name, getattr(fixture, name)
                group = fixture.split, fixture.split_group
                if groups.setdefault(key, group) != group:
                    raise ValueError(f"{key} crosses split groups")
            parent = by_fixture.get(fixture.parent_fixture_id)
            if parent is not None and (
                parent.split_group != fixture.split_group or parent.origin != fixture.origin
            ):
                raise ValueError("parent and child must share split group and origin")
            records.update(
                {(fixture.fixture_id, record.record_id): fixture for record in fixture.records}
            )
        endpoints: set[tuple[str, str]] = set()
        for link in self.expected_links or ():
            if link.a.key == link.b.key or link.a.key not in records or link.b.key not in records:
                raise ValueError("a labelled link needs two distinct labelled records")
            if records[link.a.key].split_group != records[link.b.key].split_group:
                raise ValueError("linked records must share a split group")
            if endpoints.intersection((link.a.key, link.b.key)):
                raise ValueError("expected links must be one-to-one")
            endpoints.update((link.a.key, link.b.key))
        return self
