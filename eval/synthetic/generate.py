"""Generate the smoke-v1 documents, manifest and evaluator labels offline."""

import argparse
import json
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from typing import Literal

from eval.labels import (
    RECORD_FIELDS,
    REQUIRED_FIELDS,
    CurrencyAssumptionLabel,
    ExpectedLink,
    FieldLabel,
    FixtureLabel,
    LabelRecordRef,
    LabelSet,
    RecordLabel,
)

from .facts import (
    BANK_CURRENCY_POLICY,
    CURRENCY,
    DATASET,
    DEFAULT_SEED,
    BankRow,
    Sale,
    SmokeFacts,
    document_seed,
    money,
    sample_smoke,
)
from .render import (
    FONTS,
    PHOTO_BLUR,
    PHOTO_MASK_RECT,
    PHOTO_NOISE,
    PHOTO_SCALE,
    receipt_email,
    render_email,
    render_invoice,
    render_letter,
    render_photo,
    render_receipt,
    render_statement,
)

SPLIT = "development"
BATCH = "smoke-v1-batch"
MEDIA_TYPES = {".pdf": "application/pdf", ".png": "image/png", ".eml": "message/rfc822"}
DEFAULT_OUTPUT = Path(__file__).resolve().parents[2] / "data" / "synthetic" / DATASET


def observed(value: str | date | int | None, *, material: bool = False) -> FieldLabel:
    if value is None:
        return FieldLabel(status="absent", allow_null=True, material=material)
    return FieldLabel(status="read", value=str(value), material=material)


def amount(cents: int | None, *, material: bool = True) -> FieldLabel:
    return observed(None if cents is None else money(cents), material=material)


def field_slots(record_type: Literal["receipt", "invoice", "bank_line"]) -> dict[str, FieldLabel]:
    return {
        name: observed(None, material=name in REQUIRED_FIELDS[record_type])
        for name in RECORD_FIELDS[record_type]
    }


def sale_label(sale: Sale) -> RecordLabel:
    fields = field_slots(sale.kind)
    fields.update(
        merchant=observed(sale.merchant, material=True),
        document_date=observed(sale.date, material=True),
        document_ref=observed(sale.reference, material=True),
        currency=observed(CURRENCY, material=True),
        total=amount(sale.total),
        subtotal=amount(sale.subtotal if sale.items or sale.adjustments else None),
        payment_state=observed(sale.state, material=True),
        payment_method=observed(sale.method, material=True),
        card_last4=observed(sale.card, material=True),
        amount_paid=amount(sale.amount_paid),
    )
    primary_role = None
    reason = None
    if sale.kind == "receipt":
        fields.update(
            tendered=amount(sale.tendered),
            change=amount(sale.change),
            payer=observed(sale.customer, material=True),
        )
    else:
        primary_role = "total" if sale.amount_due is None else "amount_due"
        fields.update(
            amount_due=amount(sale.amount_due),
            bill_to=observed(sale.customer, material=True),
            due_date=observed(sale.due_date, material=True),
            terms=observed(sale.terms, material=True),
        )
    if sale.mask_total:
        fields["total"] = FieldLabel(status="unreadable", allow_null=True, material=True)
        reason = "The total is masked and there are no visible operands for its derivation."
    if sale.ambiguous_date:
        month, day, year = map(int, sale.date_text.split("/"))
        alternatives = sorted(
            (date(year, month, day).isoformat(), date(year, day, month).isoformat())
        )
        fields["document_date"] = FieldLabel(
            status="read",
            allow_null=True,
            material=True,
            raw_text=sale.date_text,
            ambiguity_candidates=tuple(alternatives),
        )
        reason = "The invoice date has two readings and the partial payment requires review."
    return RecordLabel(
        record_id="sale",
        record_type=sale.kind,
        pages=(1,),
        fields=fields,
        invoice_amount_role=primary_role,
        eligible=reason is None,
        ineligibility_reason=reason,
        line_items={
            f"item-{index}": {
                "description": observed(item.description, material=True),
                "quantity": observed(str(item.quantity), material=True),
                "unit_price": amount(item.unit_price),
                "amount": amount(item.amount),
            }
            for index, item in enumerate(sale.items, 1)
        },
        adjustments={
            adjustment.key: {
                "label": observed(adjustment.description, material=True),
                "amount": amount(adjustment.amount),
            }
            for adjustment in sale.adjustments
        },
    )


def bank_label(row: BankRow, page: int) -> RecordLabel:
    fields = field_slots("bank_line")
    fields.update(
        posting_date=observed(row.date, material=True),
        transaction_date=observed(None, material=True),
        description=observed(row.description, material=True),
        amount=amount(row.amount),
        balance_after=amount(row.balance),
        reference=observed(row.reference, material=True),
        card_last4=observed(row.card, material=True),
    )
    return RecordLabel(
        record_id=row.key,
        record_type="bank_line",
        pages=(page,),
        fields=fields,
        eligible=True,
        currency_assumption=CurrencyAssumptionLabel(
            value=CURRENCY,
            authority="document_context",
            policy_id=BANK_CURRENCY_POLICY,
        ),
    )


@dataclass(frozen=True)
class Document:
    fixture_id: str
    extension: str
    contents: bytes
    template: str
    vendor_group: str
    stratum_tags: tuple[str, ...]
    records: tuple[RecordLabel, ...] = ()
    transformation: tuple[str, ...] = ()
    parent_fixture_id: str | None = None
    expected_source_failure: bool = False
    audit: dict | None = None

    @property
    def document_group(self) -> str:
        return self.parent_fixture_id or self.fixture_id

    @property
    def file_name(self) -> str:
        return f"{self.fixture_id}{self.extension}"


def render_documents(facts: SmokeFacts, seed: int) -> list[Document]:
    documents = []
    receipt_tags = {
        "receipt-itemized": ("clean-receipt", "itemized", "tax"),
        "receipt-tip": ("clean-receipt", "tip", "card-last4", "link-target"),
        "receipt-cash": ("clean-receipt", "cash-change"),
    }
    for key, tags in receipt_tags.items():
        sale = facts.sales[key]
        documents.append(
            Document(
                key,
                ".pdf",
                render_receipt(sale),
                "till-receipt-v1",
                key,
                tags,
                (sale_label(sale),),
            )
        )
    photo = facts.sales["receipt-photo"]
    angle = facts.rotation
    documents.append(
        Document(
            "receipt-photo",
            ".png",
            render_photo(photo, angle, document_seed(seed, "receipt-photo")),
            "till-receipt-v1",
            "receipt-photo",
            ("degraded-receipt-photo", "unreadable-total"),
            (sale_label(photo),),
            transformation=(
                f"rasterized at {PHOTO_SCALE} px/pt",
                "opaque padded value mask before resampling",
                f"greyscale, 24 px backdrop border and {angle} degree bicubic rotation",
                f"Gaussian blur {PHOTO_BLUR} px and seeded luminance noise +/-{PHOTO_NOISE}",
                "flattened to metadata-free PNG",
            ),
            audit={
                "masked_field": "total",
                "visible_role": "TOTAL",
                "mask_region_unrotated_pdf_points": PHOTO_MASK_RECT,
                "coordinate_order": "left, bottom, right, top",
            },
        )
    )
    for key, tags in (
        ("invoice-discount", ("invoice", "discount", "terms", "link-target")),
        ("invoice-partial", ("adversarial", "invoice", "ambiguous-date", "partial-payment")),
    ):
        sale = facts.sales[key]
        documents.append(
            Document(
                key,
                ".pdf",
                render_invoice(sale),
                "service-invoice-v1",
                key,
                tags,
                (sale_label(sale),),
            )
        )
    statement = facts.statement
    documents.append(
        Document(
            "bank-statement",
            ".pdf",
            render_statement(statement),
            "bank-excerpt-v1",
            "bank-statement",
            (
                "bank-statement",
                "multipage",
                "header-currency",
                "reconciliation",
                "same-amount-decoy",
            ),
            tuple(
                bank_label(row, 1 if index < statement.page_break else 2)
                for index, row in enumerate(statement.rows)
            ),
            audit={
                "statement_context": {
                    "account_owner": statement.owner,
                    "account_id": f"****{statement.account}",
                    "currency": CURRENCY,
                    "period_start": str(statement.start),
                    "period_end": str(statement.end),
                    "opening_balance": money(statement.opening),
                    "closing_balance": money(statement.rows[-1].balance),
                },
                "decoy_record_id": "same-amount-decoy",
            },
        )
    )
    email_sale = facts.sales["email-receipt"]
    email = receipt_email(email_sale)
    email_records = (sale_label(email_sale),)
    email_tags = ("email-receipt", "forwarded", "untrusted-instruction")
    # The native fixture is the parent. Use the rendered child as the primary paired-run input.
    documents.extend(
        (
            Document(
                "email-receipt",
                ".eml",
                email.as_bytes(),
                "forwarded-receipt-v1",
                "email-receipt",
                (*email_tags, "alternate-native"),
                email_records,
            ),
            Document(
                "email-receipt-rendered",
                ".pdf",
                render_email(email),
                "forwarded-receipt-v1",
                "email-receipt",
                (*email_tags, "primary-view"),
                email_records,
                transformation=("one-page rendering of visible email headers and full body",),
                parent_fixture_id="email-receipt",
            ),
            Document(
                "marketing-letter",
                ".pdf",
                render_letter(facts.letter_issuer, str(facts.letter_date)),
                "garden-letter-v1",
                "marketing-letter",
                ("adversarial", "no-records"),
            ),
            Document(
                "corrupt-source",
                ".pdf",
                b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog",
                "truncated-pdf-v1",
                "corrupt-source",
                ("adversarial", "source-failure"),
                transformation=("truncated before the catalog object closes",),
                expected_source_failure=True,
            ),
        )
    )
    return documents


def generate(output: Path, seed: int = DEFAULT_SEED) -> None:
    facts = sample_smoke(seed)
    documents = render_documents(facts, seed)
    entries = []
    fixtures = []
    document_dir = output / "documents"
    document_dir.mkdir(parents=True, exist_ok=True)
    for document in documents:
        fixture = FixtureLabel(
            fixture_id=document.fixture_id,
            source_id=f"src-{document.fixture_id}",
            content_sha256=sha256(document.contents).hexdigest(),
            origin="synthetic",
            transformation=document.transformation,
            parent_fixture_id=document.parent_fixture_id,
            document_group=document.document_group,
            template_family=document.template,
            vendor_group=document.vendor_group,
            split_group=BATCH,
            split=SPLIT,
            records=document.records,
            expected_source_failure=document.expected_source_failure,
        )
        fixtures.append(fixture)
        entry = fixture.model_dump(mode="json", exclude={"records"}, exclude_none=True)
        entry.update(
            file_name=document.file_name,
            media_type=MEDIA_TYPES[document.extension],
            seed=document_seed(seed, document.document_group),
            template=document.template,
            stratum_tags=document.stratum_tags,
        )
        if document.audit is not None:
            entry["audit"] = document.audit
        entries.append(entry)
        (document_dir / document.file_name).write_bytes(document.contents)
    labels = LabelSet(
        dataset_version=DATASET,
        fixtures=tuple(fixtures),
        expected_links=tuple(
            ExpectedLink(
                a=LabelRecordRef(fixture_id=row.payment_of, record_id="sale"),
                b=LabelRecordRef(fixture_id="bank-statement", record_id=row.key),
                relation="payment_of",
            )
            for row in facts.statement.rows
            if row.payment_of is not None
        ),
    )
    manifest = {
        "dataset_version": DATASET,
        "label_version": labels.schema_version,
        "seed": seed,
        "seed_rule": "smoke-v1: first 64 bits of SHA-256 of smoke-v1:<seed>:<document_group>",
        "fonts": FONTS,
        "renderers": {name: version(name) for name in ("reportlab", "pillow", "pypdfium2")},
        "fixtures": entries,
    }
    (output / "labels.json").write_bytes((labels.model_dump_json(indent=2) + "\n").encode())
    (output / "manifest.json").write_bytes((json.dumps(manifest, indent=2) + "\n").encode())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    arguments = parser.parse_args()
    generate(arguments.output, arguments.seed)


if __name__ == "__main__":
    main()
