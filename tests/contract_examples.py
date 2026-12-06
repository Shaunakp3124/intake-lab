"""Synthetic example payloads for every contract layer.

Everything here is invented: merchants, amounts, dates, account numbers. Nothing
is taken from, or modelled on, a real document. The examples are exported to
``contracts/v0.1/examples`` by ``scripts/export_contracts.py``.

The scenario is one small batch:

* a photographed receipt whose total is smudged (OCR-first style, text spans)
* an invoice with an ambiguous date and a discount already inside the subtotal
  (direct-vision style, model-reported quotes with no geometry)
* a bank statement excerpt with three lines, two of them for the same amount
"""

import hashlib
from datetime import UTC, date, datetime

from intake_engine import schema as s

T0 = datetime(2026, 4, 2, 9, 0, 0, tzinfo=UTC)
T1 = datetime(2026, 4, 2, 9, 5, 0, tzinfo=UTC)
T2 = datetime(2026, 4, 2, 9, 30, 0, tzinfo=UTC)


def _sha(label: str) -> str:
    return hashlib.sha256(label.encode()).hexdigest()


def _text(value, refs=(), raw=None):
    return s.TextObservation(value=value, status="read", evidence_refs=list(refs), raw_text=raw)


def _amount(value, refs=(), raw=None, rule=None):
    norm = s.Normalization(outcome="normalized", rule_id=rule) if rule else None
    return s.AmountObservation(
        value=value, status="read", evidence_refs=list(refs), raw_text=raw, normalization=norm
    )


def _absent(cls=s.TextObservation):
    """The extractor looked and the field is not on the document."""
    return cls(value=None, status="absent")


def _no_amount():
    return _absent(s.AmountObservation)


def _currency(value, refs=()):
    return s.CurrencyObservation(value=value, status="read", evidence_refs=list(refs))


def _date(value, refs=(), raw=None):
    return s.DateObservation(value=value, status="read", evidence_refs=list(refs), raw_text=raw)


# --------------------------------------------------------------------------- #
# Receipt: OCR-first style
# --------------------------------------------------------------------------- #

RECEIPT_SOURCE_ID = "src-receipt-01"
RECEIPT_SHA = _sha("synthetic receipt photo 01")
OCR = s.Producer(kind="ocr", name="example-ocr", version="0.0")


def receipt_source() -> s.SourceDocument:
    return s.SourceDocument(
        source_id=RECEIPT_SOURCE_ID,
        content_sha256=RECEIPT_SHA,
        display_filename="receipt-photo.jpg",
        media_type="image/jpeg",
        byte_size=184_220,
        page_count=1,
        received_at=T0,
        original_ref="store://synthetic/src-receipt-01",
        representations=[
            s.PageRepresentation(
                representation_id="p1-original",
                page=1,
                kind="image",
                origin="original",
                width=1200,
                height=1600,
                unit="px",
                content_sha256=RECEIPT_SHA,
            ),
            s.PageRepresentation(
                representation_id="p1-deskewed",
                page=1,
                kind="image",
                origin="derived",
                width=1200,
                height=1600,
                unit="px",
                derived_from="p1-original",
                transforms=[s.Transform(op="deskew", params={"angle_degrees": "-2.5"})],
            ),
        ],
    )


def _span(evidence_id: str, line: int, text: str, y: float, confidence: float) -> s.TextSpan:
    return s.TextSpan(
        evidence_id=evidence_id,
        page=1,
        producer=OCR,
        engine_confidence=confidence,
        representation_id="p1-original",
        text=text,
        line=line,
        region=s.Region(
            representation_id="p1-original",
            bbox=s.BBox(x0=90, y0=y, x1=1100, y1=y + 48),
            precision="exact",
        ),
    )


def receipt_evidence() -> s.EvidenceBundle:
    return s.EvidenceBundle(
        source_id=RECEIPT_SOURCE_ID,
        content_sha256=RECEIPT_SHA,
        perception_run_id="ocr-run-01",
        items=[
            _span("ocr-run-01:l0", 0, "HARBOR LANE COFFEE", 120, 0.97),
            _span("ocr-run-01:l1", 1, "14 MAR 2026 10:42", 190, 0.95),
            _span("ocr-run-01:l2", 2, "House blend 1kg 24.00", 330, 0.96),
            _span("ocr-run-01:l3", 3, "Paper filters 9.25", 390, 0.94),
            _span("ocr-run-01:l4", 4, "SUBTOTAL 33.25", 480, 0.96),
            _span("ocr-run-01:l5", 5, "SALES TAX 2.62", 540, 0.93),
            _span("ocr-run-01:l6", 6, "TOTAL USD 3?.8?", 620, 0.41),
            _span("ocr-run-01:l7", 7, "VISA ****4417", 700, 0.92),
        ],
        gaps=[s.EvidenceGap(page=1, reason="lower right corner is smudged")],
    )


def receipt_extraction() -> s.ExtractionResult:
    record = s.ReceiptRecord(
        record_id="r1",
        pages=[1],
        currency=_currency("USD", ["ocr-run-01:l6"]),
        merchant=_text("Harbor Lane Coffee", ["ocr-run-01:l0"], raw="HARBOR LANE COFFEE"),
        document_date=_date(date(2026, 3, 14), ["ocr-run-01:l1"], raw="14 MAR 2026"),
        line_items=[
            s.LineItem(
                line_id="l1",
                description=_text("House blend 1kg", ["ocr-run-01:l2"]),
                amount=_amount("24.00", ["ocr-run-01:l2"]),
                quantity=_no_amount(),
                unit_price=_no_amount(),
            ),
            s.LineItem(
                line_id="l2",
                description=_text("Paper filters", ["ocr-run-01:l3"]),
                amount=_amount("9.25", ["ocr-run-01:l3"]),
                quantity=_no_amount(),
                unit_price=_no_amount(),
            ),
        ],
        document_ref=_absent(),
        items_complete="complete",
        subtotal=_amount("33.25", ["ocr-run-01:l4"]),
        adjustments=[
            s.Adjustment(
                adjustment_id="a1",
                kind="tax",
                label=_text("SALES TAX", ["ocr-run-01:l5"]),
                amount=_amount("2.62", ["ocr-run-01:l5"]),
                effect="adds",
                scope="document",
            )
        ],
        adjustments_complete="complete",
        total=s.AmountObservation(
            value=None, status="unreadable", evidence_refs=["ocr-run-01:l6"], raw_text="3?.8?"
        ),
        payment_state=s.PaymentStateObservation(value="paid", status="read"),
        payment_method=s.PaymentMethodObservation(
            value="card", status="read", evidence_refs=["ocr-run-01:l7"]
        ),
        card_last4=s.CardLast4Observation(
            value="4417", status="read", evidence_refs=["ocr-run-01:l7"]
        ),
        amount_paid=_no_amount(),
        tendered=_no_amount(),
        change=_no_amount(),
        payer=_absent(),
    )
    return s.ExtractionResult(
        source_id=RECEIPT_SOURCE_ID,
        content_sha256=RECEIPT_SHA,
        run=s.RunMeta(
            run_id="x-run-b-01",
            extractor_id="example.ocr_semantic",
            extractor_version="0.0",
            arm="B",
            mode="replay",
            replay_of="x-run-b-00",
            model=s.ModelRef(provider="example", model="example-model", version="0"),
            prompt_sha256=_sha("example prompt"),
            config_sha256=_sha("example config"),
            inputs_used=["ocr_text"],
            evidence_bundle_ids=["ocr-run-01"],
            started_at=T1,
            duration_ms=0,
            usage=s.Usage(calls=0),
        ),
        document_type="receipt",
        records_complete="complete",
        records=[record],
    )


def receipt_verified() -> s.VerifiedDocument:
    def observed(value: str, evidence: str) -> s.FieldVerdict:
        return s.FieldVerdict(
            support="anchored",
            support_rule_id="value_in_cited_span",
            supporting_evidence=[evidence],
            resolution=s.Resolution(value=value, origin="observed"),
        )

    return s.VerifiedDocument(
        extraction=receipt_extraction(),
        evidence_bundle_ids=["ocr-run-01"],
        rules_version="rules-0.0",
        field_verdicts={
            "records/r1/merchant": observed("Harbor Lane Coffee", "ocr-run-01:l0"),
            "records/r1/document_date": observed("2026-03-14", "ocr-run-01:l1"),
            "records/r1/subtotal": observed("33.25", "ocr-run-01:l4"),
            "records/r1/adjustments/a1/amount": observed("2.62", "ocr-run-01:l5"),
            "records/r1/total": s.FieldVerdict(
                support="not_applicable",
                resolution=s.Resolution(
                    value="35.87",
                    origin="derived",
                    formula_id="subtotal_plus_adjustments",
                    input_fields=["records/r1/subtotal", "records/r1/adjustments/a1/amount"],
                ),
            ),
        },
        checks=[
            s.CheckResult(
                check_id="LINE_SUM",
                rule_version="rules-0.0",
                record_id="r1",
                status="pass",
                inputs=[
                    "records/r1/line_items/l1/amount",
                    "records/r1/line_items/l2/amount",
                    "records/r1/subtotal",
                ],
                observed="33.25",
                expected="33.25",
                tolerance="0.01",
                severity="info",
                explanation="Line amounts sum to the stated subtotal.",
            ),
            s.CheckResult(
                check_id="TOTAL",
                rule_version="rules-0.0",
                record_id="r1",
                status="unverifiable",
                reason_code="total_not_observed",
                inputs=["records/r1/subtotal", "records/r1/adjustments/a1/amount"],
                expected="35.87",
                severity="review",
                explanation=(
                    "The stated total is unreadable, so subtotal plus tax cannot be compared "
                    "with it. The derived total does not verify itself."
                ),
            ),
        ],
        flags=[
            s.Flag(
                code="DERIVED_TOTAL",
                severity="review",
                record_ids=["r1"],
                fields=["records/r1/total"],
                evidence_refs=["ocr-run-01:l6"],
                explanation="Total was derived from subtotal and tax. Confirm against the source.",
            )
        ],
        routings=[
            s.RoutingDecision(
                record_id="r1",
                policy_id="strict_anchor",
                policy_version="0.0",
                route="review",
                reasons=["DERIVED_TOTAL", "TOTAL:unverifiable"],
            ),
            s.RoutingDecision(
                record_id="r1",
                policy_id="evidence_neutral",
                policy_version="0.0",
                route="review",
                reasons=["DERIVED_TOTAL", "TOTAL:unverifiable"],
            ),
        ],
    )


# --------------------------------------------------------------------------- #
# Invoice: direct-vision style, quotes without geometry
# --------------------------------------------------------------------------- #

INVOICE_SOURCE_ID = "src-invoice-01"
INVOICE_SHA = _sha("synthetic invoice pdf 01")
VLM = s.Producer(kind="vlm", name="example-model", version="0")


def _quote(evidence_id: str, text: str) -> s.ImageRegion:
    return s.ImageRegion(evidence_id=evidence_id, page=1, producer=VLM, reported_text=text)


def invoice_extraction() -> s.ExtractionResult:
    record = s.InvoiceRecord(
        record_id="r1",
        pages=[1],
        currency=_currency("USD", ["x-run-a-01:q5"]),
        merchant=_text("Brightwater Print Co", ["x-run-a-01:q0"]),
        document_date=s.DateObservation(
            value=None,
            status="read",
            evidence_refs=["x-run-a-01:q1"],
            raw_text="03/04/2026",
            normalization=s.Normalization(
                outcome="ambiguous",
                rule_id="day_month_order",
                candidates=["2026-03-04", "2026-04-03"],
            ),
        ),
        document_ref=_text("INV-2041", ["x-run-a-01:q2"]),
        line_items=[
            s.LineItem(
                line_id="l1",
                description=_text("Business cards, 250", ["x-run-a-01:q3"]),
                amount=_amount("12.00", ["x-run-a-01:q3"]),
                quantity=_amount("1"),
                unit_price=_amount("12.00"),
            )
        ],
        items_complete="complete",
        subtotal=_amount("10.00", ["x-run-a-01:q4"]),
        adjustments=[
            s.Adjustment(
                adjustment_id="a1",
                kind="discount",
                label=_text("New customer discount", ["x-run-a-01:q4"]),
                amount=_amount("2.00", ["x-run-a-01:q4"]),
                effect="included",
                scope="document",
            ),
            s.Adjustment(
                adjustment_id="a2",
                kind="tax",
                label=_text("Tax", ["x-run-a-01:q5"]),
                amount=_amount("1.00", ["x-run-a-01:q5"]),
                effect="adds",
                scope="document",
            ),
        ],
        adjustments_complete="complete",
        total=_amount("11.00", ["x-run-a-01:q5"]),
        payment_state=s.PaymentStateObservation(value="unpaid", status="read"),
        payment_method=_absent(s.PaymentMethodObservation),
        card_last4=_absent(s.CardLast4Observation),
        amount_paid=_no_amount(),
        terms=_text("Net 30", ["x-run-a-01:q6"]),
        due_date=_absent(s.DateObservation),
        amount_due=_amount("11.00", ["x-run-a-01:q5"]),
        bill_to=_text("Tidewater Studio LLC", ["x-run-a-01:q7"]),
    )
    return s.ExtractionResult(
        source_id=INVOICE_SOURCE_ID,
        content_sha256=INVOICE_SHA,
        run=s.RunMeta(
            run_id="x-run-a-01",
            extractor_id="example.direct",
            extractor_version="0.0",
            arm="A",
            mode="replay",
            replay_of="x-run-a-00",
            model=s.ModelRef(provider="example", model="example-model", version="0"),
            inputs_used=["page_image"],
            started_at=T1,
        ),
        document_type="invoice",
        records_complete="complete",
        records=[record],
        produced_evidence=[
            _quote("x-run-a-01:q0", "Brightwater Print Co"),
            _quote("x-run-a-01:q1", "Date: 03/04/2026"),
            _quote("x-run-a-01:q2", "Invoice INV-2041"),
            _quote("x-run-a-01:q3", "Business cards, 250    1    12.00    12.00"),
            _quote("x-run-a-01:q4", "New customer discount -2.00   Subtotal 10.00"),
            _quote("x-run-a-01:q5", "Tax 1.00   Total due USD 11.00"),
            _quote("x-run-a-01:q6", "Terms: Net 30"),
            _quote("x-run-a-01:q7", "Bill to: Tidewater Studio LLC"),
        ],
    )


def invoice_verified(corrected: bool = False) -> s.VerifiedDocument:
    if corrected:
        date_verdict = s.FieldVerdict(
            support="not_applicable",
            resolution=s.Resolution(
                value="2026-03-04", origin="human_corrected", correction_event_id="ev-2"
            ),
        )
        reasons = ["SUPPORT:model_reported"]
    else:
        date_verdict = s.FieldVerdict(
            support="model_reported", resolution=s.Resolution(value=None, origin="unresolved")
        )
        reasons = ["AMBIGUOUS_DATE", "SUPPORT:model_reported"]
    return s.VerifiedDocument(
        extraction=invoice_extraction(),
        rules_version="rules-0.0",
        field_verdicts={
            "records/r1/document_date": date_verdict,
            "records/r1/total": s.FieldVerdict(
                support="model_reported",
                support_rule_id="extractor_quote_only",
                supporting_evidence=["x-run-a-01:q5"],
                resolution=s.Resolution(value="11.00", origin="observed"),
            ),
        },
        checks=[
            s.CheckResult(
                check_id="TOTAL",
                rule_version="rules-0.0",
                record_id="r1",
                status="pass",
                inputs=[
                    "records/r1/subtotal",
                    "records/r1/adjustments/a2/amount",
                    "records/r1/total",
                ],
                observed="11.00",
                expected="11.00",
                tolerance="0.01",
                severity="info",
                explanation=(
                    "Subtotal 10.00 plus tax 1.00 equals the stated total. The discount is "
                    "marked as already included in the subtotal and is not subtracted again."
                ),
            )
        ],
        flags=(
            []
            if corrected
            else [
                s.Flag(
                    code="AMBIGUOUS_DATE",
                    severity="review",
                    record_ids=["r1"],
                    fields=["records/r1/document_date"],
                    evidence_refs=["x-run-a-01:q1"],
                    explanation="03/04/2026 could be 4 March or 3 April.",
                )
            ]
        ),
        routings=[
            s.RoutingDecision(
                record_id="r1",
                policy_id="strict_anchor",
                policy_version="0.0",
                route="review",
                reasons=reasons,
            ),
            s.RoutingDecision(
                record_id="r1",
                policy_id="evidence_neutral",
                policy_version="0.0",
                route="clean" if corrected else "review",
                reasons=[] if corrected else ["AMBIGUOUS_DATE"],
            ),
        ],
    )


# --------------------------------------------------------------------------- #
# Bank statement excerpt: table cells
# --------------------------------------------------------------------------- #

BANK_SOURCE_ID = "src-bank-01"
BANK_SHA = _sha("synthetic bank statement pdf 01")
PARSER = s.Producer(kind="parser", name="example-parser", version="0.0")

_BANK_ROWS = [
    ("b1", date(2026, 3, 16), "POS HARBOR LANE COF 4417", "35.87"),
    ("b2", date(2026, 3, 18), "ACH BRIGHTWATER PRINT INV-2041", "11.00"),
    ("b3", date(2026, 3, 20), "QUARTERLY PLATFORM FEE", "35.87"),
]


def bank_evidence() -> s.EvidenceBundle:
    items: list[s.EvidenceItem] = []
    for row, (_, posted, description, amount) in enumerate(_BANK_ROWS, start=1):
        for col, text in enumerate([posted.strftime("%m/%d"), description, amount]):
            items.append(
                s.TableCell(
                    evidence_id=f"parse-run-01:t1r{row}c{col}",
                    page=1,
                    producer=PARSER,
                    representation_id="p1-text",
                    table_id="t1",
                    row=row,
                    col=col,
                    text=text,
                )
            )
    return s.EvidenceBundle(
        source_id=BANK_SOURCE_ID,
        content_sha256=BANK_SHA,
        perception_run_id="parse-run-01",
        items=items,
    )


def bank_extraction() -> s.ExtractionResult:
    records = []
    for row, (record_id, posted, description, amount) in enumerate(_BANK_ROWS, start=1):
        cell = f"parse-run-01:t1r{row}"
        records.append(
            s.BankLineRecord(
                record_id=record_id,
                pages=[1],
                currency=_absent(s.CurrencyObservation),
                transaction_date=_absent(s.DateObservation),
                balance_after=_no_amount(),
                reference=_absent(),
                card_last4=_absent(s.CardLast4Observation),
                posting_date=_date(posted, [f"{cell}c0"], raw=posted.strftime("%m/%d")),
                description=_text(description, [f"{cell}c1"]),
                amount=_amount(f"-{amount}", [f"{cell}c2"], raw=amount, rule="debit_column"),
            )
        )
    return s.ExtractionResult(
        source_id=BANK_SOURCE_ID,
        content_sha256=BANK_SHA,
        run=s.RunMeta(
            run_id="x-run-b-02",
            extractor_id="example.ocr_semantic",
            extractor_version="0.0",
            arm="B",
            mode="replay",
            replay_of="x-run-b-00",
            inputs_used=["native_text", "table_structure"],
            evidence_bundle_ids=["parse-run-01"],
            started_at=T1,
        ),
        document_type="bank_statement",
        records_complete="complete",
        records=records,
        statement=s.StatementContext(
            account_id=s.MaskedAccountObservation(value="****8802", status="read"),
            account_owner=_absent(),
            currency=_absent(s.CurrencyObservation),
            period_start=_date(date(2026, 3, 1)),
            period_end=_date(date(2026, 3, 31)),
            opening_balance=_no_amount(),
            closing_balance=_no_amount(),
            lines_complete="partial",
        ),
    )


def bank_verified() -> s.VerifiedDocument:
    return s.VerifiedDocument(
        extraction=bank_extraction(),
        evidence_bundle_ids=["parse-run-01"],
        rules_version="rules-0.0",
        flags=[
            s.Flag(
                code="CURRENCY_ASSUMED_FROM_BATCH",
                severity="info",
                record_ids=["b1", "b2", "b3"],
                explanation="No currency is printed. The batch assumption (USD) is applied.",
            )
        ],
        assumptions=[
            s.AppliedAssumption(
                kind="currency",
                value="USD",
                authority="batch_policy",
                policy_id="batch-currency-usd",
                record_ids=["b1", "b2", "b3"],
                explanation="No currency is printed on the statement excerpt.",
            )
        ],
        routings=[
            s.RoutingDecision(
                record_id=record_id,
                policy_id="strict_anchor",
                policy_version="0.0",
                route="review",
                reasons=["NO_APPLICABLE_ARITHMETIC_CHECK"],
            )
            for record_id, *_ in _BANK_ROWS
        ],
    )


def failed_extraction() -> s.ExtractionResult:
    """A source that could not be processed. It is a typed result, not a missing file."""
    return s.ExtractionResult(
        source_id="src-corrupt-01",
        content_sha256=_sha("synthetic corrupt file 01"),
        run=s.RunMeta(
            run_id="x-run-a-03",
            extractor_id="example.direct",
            extractor_version="0.0",
            mode="live",
            started_at=T1,
        ),
        document_type="unknown",
        records_complete="unknown",
        errors=[s.ExtractionError(code="invalid_input", message="file is not a readable PDF")],
    )


def failed_extraction_verified() -> s.VerifiedDocument:
    return s.VerifiedDocument(
        extraction=failed_extraction(),
        rules_version="rules-0.0",
        routings=[
            s.RoutingDecision(
                record_id=None,
                policy_id="strict_anchor",
                policy_version="0.0",
                route="exception",
                reasons=["EXTRACTION_FAILED"],
            )
        ],
    )


# --------------------------------------------------------------------------- #
# Batch: links, worksheet, review
# --------------------------------------------------------------------------- #

RECEIPT_REF = s.RecordRef(source_id=RECEIPT_SOURCE_ID, run_id="x-run-b-01", record_id="r1")
INVOICE_REF = s.RecordRef(source_id=INVOICE_SOURCE_ID, run_id="x-run-a-01", record_id="r1")
BANK_REFS = {
    record_id: s.RecordRef(source_id=BANK_SOURCE_ID, run_id="x-run-b-02", record_id=record_id)
    for record_id, *_ in _BANK_ROWS
}
POLICY = {"policy_id": "one_to_one_conservative", "policy_version": "0.0"}


CORRUPT_SOURCE = s.RecordlessSource(
    source_id="src-corrupt-01", run_id="x-run-a-03", outcome="failed", reason="invalid_input"
)
# A bank line the extractor missed and a reviewer added by hand (see review_state).
ADDED_BANK_LINE = s.BankLineRecord(
    record_id="b4",
    pages=[1],
    currency=_absent(s.CurrencyObservation),
    posting_date=_date(date(2026, 3, 27)),
    transaction_date=_absent(s.DateObservation),
    description=_text("WIRE FEE"),
    amount=_amount("-15.00"),
    balance_after=_no_amount(),
    reference=_absent(),
    card_last4=_absent(s.CardLast4Observation),
)
ADDED_REF = s.RecordRef(
    source_id=BANK_SOURCE_ID, run_id="ev-4", record_id="b4", origin="human_added"
)


def _links(receipt_link_status: str) -> list[s.MatchLink]:
    return [
        s.MatchLink(
            link_id="lk-1",
            relation="payment_of",
            a=RECEIPT_REF,
            b=BANK_REFS["b1"],
            status=receipt_link_status,
            score="0.86",
            features={
                "amount": "exact",
                "merchant_similarity": "0.81",
                "card_last4": "match",
                "days_apart": "2",
            },
            competing=[
                s.CompetingCandidate(
                    record=BANK_REFS["b3"],
                    score="0.31",
                    reason="same amount, no merchant or card support",
                )
            ],
            explanation="Exact amount, similar merchant text and matching card suffix.",
            **POLICY,
        ),
        s.MatchLink(
            link_id="lk-2",
            relation="payment_of",
            a=INVOICE_REF,
            b=BANK_REFS["b2"],
            status="proposed",
            score="0.90",
            features={"amount": "exact", "reference": "INV-2041", "date": "invoice date ambiguous"},
            explanation="Exact amount and invoice reference in the bank description.",
            **POLICY,
        ),
    ]


def _bank_entry(record_id: str, link_ids: list[str]) -> s.ReviewEntry:
    _, posted, description, amount = next(r for r in _BANK_ROWS if r[0] == record_id)
    return s.ReviewEntry(
        entry_id=f"e-{record_id}",
        source_records=[BANK_REFS[record_id]],
        link_ids=link_ids,
        transaction_kind="outflow",
        signed_amount=f"-{amount}",
        currency="USD",
        entry_date=posted,
        date_type="posting",
        posting_date=posted,
        description=description,
        payment_state="paid",
        route="review",
        routing_policy_id="strict_anchor",
    )


def _invoice_entry() -> s.ReviewEntry:
    return s.ReviewEntry(
        entry_id="e-invoice",
        source_records=[INVOICE_REF],
        link_ids=["lk-2"],
        transaction_kind="obligation",
        signed_amount=None,
        currency="USD",
        description="Brightwater Print Co INV-2041",
        payment_state="unpaid",
        route="review",
        routing_policy_id="strict_anchor",
        flags=["AMBIGUOUS_DATE", "PROPOSED_LINK"],
    )


def reconciliation_proposed() -> s.ReconciliationResult:
    """Nothing is confirmed, so every record keeps its own row."""
    return s.ReconciliationResult(
        batch_id="batch-01",
        inputs=[RECEIPT_REF, INVOICE_REF, *BANK_REFS.values()],
        recordless_sources=[CORRUPT_SOURCE],
        links=_links("proposed"),
        entries=[
            s.ReviewEntry(
                entry_id="e-receipt",
                source_records=[RECEIPT_REF],
                link_ids=["lk-1"],
                transaction_kind="outflow",
                signed_amount="-35.87",
                currency="USD",
                entry_date=date(2026, 3, 14),
                date_type="document",
                document_date=date(2026, 3, 14),
                description="Harbor Lane Coffee",
                payment_state="paid",
                route="review",
                routing_policy_id="strict_anchor",
                flags=["DERIVED_TOTAL", "PROPOSED_LINK"],
            ),
            _invoice_entry(),
            _bank_entry("b1", ["lk-1"]),
            _bank_entry("b2", ["lk-2"]),
            _bank_entry("b3", []),
        ],
        flags=[
            s.Flag(
                code="POSSIBLE_DOUBLE_ENTRY",
                severity="review",
                explanation=(
                    "The receipt and bank line b1 may be the same payment. Both rows are kept "
                    "until the link is confirmed."
                ),
            )
        ],
        **POLICY,
    )


def reconciliation_confirmed(with_added_record: bool = False) -> s.ReconciliationResult:
    """After a human confirms lk-1, the receipt and bank line b1 share one row."""
    added_inputs = [ADDED_REF] if with_added_record else []
    added_entries = (
        [
            s.ReviewEntry(
                entry_id="e-b4",
                source_records=[ADDED_REF],
                transaction_kind="outflow",
                signed_amount="-15.00",
                currency="USD",
                entry_date=date(2026, 3, 27),
                date_type="posting",
                posting_date=date(2026, 3, 27),
                description="WIRE FEE",
                payment_state="paid",
                route="review",
                routing_policy_id="strict_anchor",
                flags=["HUMAN_ADDED_RECORD"],
            )
        ]
        if with_added_record
        else []
    )
    return s.ReconciliationResult(
        batch_id="batch-01",
        inputs=[RECEIPT_REF, INVOICE_REF, *BANK_REFS.values(), *added_inputs],
        recordless_sources=[CORRUPT_SOURCE],
        links=_links("confirmed"),
        entries=[
            s.ReviewEntry(
                entry_id="e-receipt-b1",
                source_records=[RECEIPT_REF, BANK_REFS["b1"]],
                link_ids=["lk-1"],
                transaction_kind="outflow",
                signed_amount="-35.87",
                currency="USD",
                entry_date=date(2026, 3, 16),
                date_type="posting",
                document_date=date(2026, 3, 14),
                posting_date=date(2026, 3, 16),
                description="Harbor Lane Coffee",
                payment_state="paid",
                route="review",
                routing_policy_id="strict_anchor",
                flags=["DERIVED_TOTAL"],
            ),
            _invoice_entry(),
            _bank_entry("b2", ["lk-2"]),
            _bank_entry("b3", []),
            *added_entries,
        ],
        **POLICY,
    )


def review_state() -> s.ReviewState:
    stale = s.CorrectionEvent(
        event_id="ev-3",
        record=INVOICE_REF,
        field="records/r1/document_date",
        expected_revision=0,
        old_value=None,
        new_value="2026-04-03",
        reason="Second reviewer read the date the other way round.",
        actor="reviewer-b",
        at=T2,
        policy_version="0.0",
    )
    return s.ReviewState(
        batch_id="batch-01",
        documents=[
            receipt_verified(),
            invoice_verified(corrected=True),
            bank_verified(),
            failed_extraction_verified(),
        ],
        reconciliation=reconciliation_confirmed(with_added_record=True),
        revisions=[
            s.RecordRevision(record=RECEIPT_REF, revision=0),
            s.RecordRevision(record=INVOICE_REF, revision=1),
            *[s.RecordRevision(record=ref, revision=0) for ref in BANK_REFS.values()],
            s.RecordRevision(record=ADDED_REF, revision=0),
        ],
        applied_events=[
            s.LinkDecisionEvent(
                event_id="ev-1",
                link_id="lk-1",
                decision="confirm",
                expected_revisions=[
                    s.RecordRevision(record=RECEIPT_REF, revision=0),
                    s.RecordRevision(record=BANK_REFS["b1"], revision=0),
                ],
                reason="Card suffix and merchant match.",
                actor="reviewer-a",
                at=T2,
                policy_version="0.0",
            ),
            s.CorrectionEvent(
                event_id="ev-2",
                record=INVOICE_REF,
                field="records/r1/document_date",
                expected_revision=0,
                old_value=None,
                new_value="2026-03-04",
                reason="Supplier confirmed US date order.",
                actor="reviewer-a",
                at=T2,
                policy_version="0.0",
            ),
            s.AddRecordEvent(
                event_id="ev-4",
                source_id=BANK_SOURCE_ID,
                record=ADDED_BANK_LINE,
                reason="The extractor missed the last line of the statement.",
                actor="reviewer-a",
                at=T2,
                policy_version="0.0",
            ),
        ],
        rejected_events=[
            s.RejectedEvent(
                event=stale,
                reason_code="stale_revision",
                detail="Record is at revision 1; the event expected revision 0.",
            )
        ],
    )


def all_examples() -> dict[str, tuple[str, s.Model]]:
    """Example name -> (contract kind, payload)."""
    return {
        "source_document.receipt": ("source_document", receipt_source()),
        "evidence_bundle.receipt_ocr": ("evidence_bundle", receipt_evidence()),
        "evidence_bundle.bank_table": ("evidence_bundle", bank_evidence()),
        "extraction_result.receipt_unreadable_total": ("extraction_result", receipt_extraction()),
        "extraction_result.invoice_model_reported": ("extraction_result", invoice_extraction()),
        "extraction_result.bank_three_lines": ("extraction_result", bank_extraction()),
        "extraction_result.failed_source": ("extraction_result", failed_extraction()),
        "verified_document.receipt_derived_total": ("verified_document", receipt_verified()),
        "verified_document.invoice_ambiguous_date": ("verified_document", invoice_verified()),
        "reconciliation_result.proposed_links": (
            "reconciliation_result",
            reconciliation_proposed(),
        ),
        "reconciliation_result.confirmed_link": (
            "reconciliation_result",
            reconciliation_confirmed(),
        ),
        "review_state.correction_and_stale_event": ("review_state", review_state()),
    }
