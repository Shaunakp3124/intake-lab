"""Independent application-layer review findings for the local reviewer app."""

import csv
import io
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from intake_engine.api import CLIENT_HEADER, create_app
from intake_engine.llm import FakeModelClient
from intake_engine.runtime import ModelRequest, TextPart
from intake_engine.service import Settings

HEADERS = {CLIENT_HEADER: "1"}


def _f(value=None, status="read", raw=None, refs=(), candidates=()):
    return {
        "status": status,
        "value": value,
        "raw_text": raw if raw is not None else value,
        "candidates": list(candidates),
        "refs": list(refs),
    }


_ABSENT = _f(status="absent")


def _line(description, amount, quantity, unit):
    return {
        "description": _f(description),
        "amount": _f(amount),
        "quantity": _f(quantity),
        "unit_price": _f(unit),
    }


def _invoice_payload(*, currency=None, amount_due=None):
    return {
        "document_type": "invoice",
        "records_complete": "complete",
        "statement": None,
        "quotes": [],
        "records": [
            {
                "record_type": "invoice",
                "pages": [1],
                "currency": currency or _f("USD"),
                "merchant": _f("Copperleaf Bindery"),
                "document_date": _f("2026-08-04"),
                "document_ref": _f("CB-8812"),
                "line_items": [
                    _line("Linen thread", "16.67", "1", "16.67"),
                    _line("Bookcloth roll", "110.00", "2", "55.00"),
                ],
                "items_complete": "complete",
                "subtotal": _f("126.67"),
                "adjustments": [],
                "adjustments_complete": "complete",
                "total": _f("126.67"),
                "additional_amounts": [],
                "amount_paid": _f("126.67"),
                "payment_state": _f("paid"),
                "payment_method": _f("transfer"),
                "card_last4": _ABSENT,
                "due_date": _f("2026-09-03"),
                "terms": _f("Net 30"),
                "amount_due": amount_due or _ABSENT,
                "bill_to": _f("Alderbrook Archive"),
            }
        ],
    }


def _bank_payload():
    return {
        "document_type": "bank_statement",
        "records_complete": "complete",
        "quotes": [],
        "statement": {
            "account_id": _f("****4419"),
            "account_owner": _f("Alderbrook Archive"),
            "currency": _f("USD"),
            "period_start": _f("2026-08-01"),
            "period_end": _f("2026-08-31"),
            "opening_balance": _f("900.00"),
            "closing_balance": _f("773.33"),
            "lines_complete": "complete",
        },
        "records": [
            {
                "record_type": "bank_line",
                "pages": [1],
                "currency": _ABSENT,
                "posting_date": _f("2026-08-07"),
                "transaction_date": _ABSENT,
                "description": _f("Copperleaf Bindery CB-8812"),
                "amount": _f("-126.67"),
                "amount_sign_rule": "printed_sign",
                "balance_after": _f("773.33"),
                "reference": _f("CB-8812"),
                "card_last4": _ABSENT,
            }
        ],
    }


@pytest.fixture
def app_settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "var",
        ledger=tmp_path / "ledger.jsonl",
        env_file=tmp_path / "missing.env",
        demo_replay=tmp_path / "replay",
        workers=2,
    )


def _client(settings: Settings, handler) -> TestClient:
    app = create_app(settings, client_factory=lambda _k, _s: FakeModelClient(handler))
    return TestClient(app, base_url="http://127.0.0.1")


def _wait_ready(client: TestClient, batch_id: str, timeout: float = 30.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status = client.get(f"/api/batches/{batch_id}/status").json()
        if status["status"] not in ("queued", "processing"):
            return status
        time.sleep(0.05)
    raise AssertionError("batch did not finish")


def _upload_texts(client: TestClient, files: list[tuple[str, bytes]]) -> str:
    payload = [("files", (name, data, "text/plain")) for name, data in files]
    response = client.post("/api/batches", files=payload, data={"name": "Review"}, headers=HEADERS)
    assert response.status_code == 202, response.text
    return response.json()["batch_id"]


def test_app_finding_01_ambiguous_currency_hides_declared_value(app_settings: Settings):
    """Show the declared batch currency in the document view when '$' is disambiguated.

    When an ambiguous currency symbol ('$' with candidates USD/CAD) is resolved by a
    declared batch currency, ``_field_row`` marks ``kind`` as ``ambiguous`` before
    checking ``assumed``. The Documents view then renders 'No single value' while the
    worksheet and CSV export use and export USD.
    """
    ambiguous_currency = _f(
        value=None,
        status="ambiguous",
        raw="$",
        candidates=["USD", "CAD"],
    )
    invoice = _invoice_payload(currency=ambiguous_currency)
    client = _client(app_settings, lambda _req: invoice)
    batch_id = _upload_texts(
        client, [("invoice.txt", b"Copperleaf Bindery Invoice CB-8812 Total $126.67")]
    )
    assert _wait_ready(client, batch_id)["status"] == "ready"

    updated = client.put(
        f"/api/batches/{batch_id}/settings",
        json={"currency": "USD", "declared_by": "Reviewer"},
        headers=HEADERS,
    )
    assert updated.status_code == 200, updated.text

    state = client.get(f"/api/batches/{batch_id}/state").json()
    csv_text = client.get(f"/api/batches/{batch_id}/export.csv").text
    csv_rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert csv_rows[0]["currency"] == "USD"
    assert csv_rows[0]["currency_origin"] == "assumed"

    currency_field = next(
        f for f in state["documents"][0]["records"][0]["fields"] if f["name"] == "currency"
    )
    assert currency_field["current"] == {"value": "USD", "origin": "assumed"}
    assert currency_field["kind"] == "assumed"


def test_app_finding_02_paid_invoice_link_summary_shows_zero_amount_due(app_settings: Settings):
    """Display the matched invoice amount rather than a 0.00 balance due on link cards.

    ``_record_summary`` delegates invoice amount selection to ``invoice_amount_role``,
    which returns ``amount_due`` whenever that field is not absent. For a paid invoice
    printing both total 126.67 and amount due 0.00, the Relationships view shows 0.00
    beside a -126.67 bank line even though reconciliation matched on total 126.67.
    """
    invoice = _invoice_payload(amount_due=_f("0.00"))
    bank = _bank_payload()

    def handler(req: ModelRequest) -> dict:
        text = "\n".join(p.text for p in req.parts if isinstance(p, TextPart))
        return invoice if "Copperleaf Bindery Invoice" in text else bank

    client = _client(app_settings, handler)
    batch_id = _upload_texts(
        client,
        [
            (
                "invoice.txt",
                b"Copperleaf Bindery Invoice CB-8812 Total 126.67 Paid 126.67 Due 0.00",
            ),
            ("bank.txt", b"Alderbrook Archive Statement USD 2026-08-07 Copperleaf Bindery -126.67"),
        ],
    )
    assert _wait_ready(client, batch_id)["status"] == "ready"

    state = client.get(f"/api/batches/{batch_id}/state").json()
    assert len(state["links"]) == 1
    link = state["links"][0]
    assert link["features"]["amount_basis"] == "total"
    assert link["a_summary"]["amount_field"] in ("total", "amount_paid")
    assert link["a_summary"]["amount"] == "126.67"


def test_app_finding_03_cross_origin_state_change_accepted(app_settings: Settings):
    """Reject state-changing requests whose Origin header differs from the target host.

    The API guard checks ``X-Intake-Client: 1`` and ``TrustedHostMiddleware`` checks
    ``Host``, but neither inspects ``Origin``. Any state-changing request arriving with
    a third-party ``Origin`` and the client header is accepted instead of rejected.
    """
    client = _client(app_settings, lambda _req: _invoice_payload())
    batch_id = _upload_texts(client, [("invoice.txt", b"Copperleaf Bindery Invoice CB-8812")])
    assert _wait_ready(client, batch_id)["status"] == "ready"

    response = client.put(
        f"/api/batches/{batch_id}/settings",
        json={"currency": "USD", "declared_by": "Reviewer"},
        headers={**HEADERS, "Origin": "http://evil.example"},
    )
    assert response.status_code == 403


def test_app_finding_04_interrupted_batch_with_state_looks_ready_but_rejects_edits(
    app_settings: Settings,
):
    """Keep state_view ready status consistent with meta status after an interrupted finish.

    ``_run`` writes ``state.json`` before updating ``meta.json`` to ``ready``, while
    ``state_view`` sets ``ready`` from ``state is not None`` alone. If the process stops
    in that window and restarts, ``_recover`` marks the batch interrupted, yet the UI
    still receives ``ready=True`` while every review action fails with 409 not_ready.
    """
    client = _client(app_settings, lambda _req: _invoice_payload())
    batch_id = _upload_texts(client, [("invoice.txt", b"Copperleaf Bindery Invoice CB-8812")])
    assert _wait_ready(client, batch_id)["status"] == "ready"

    meta_path = app_settings.data_dir / "batches" / batch_id / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["status"] = "processing"
    meta_path.write_text(json.dumps(meta), encoding="utf-8")

    restarted = _client(app_settings, lambda _req: _invoice_payload())
    state = restarted.get(f"/api/batches/{batch_id}/state").json()
    assert state["batch"]["status"] == "interrupted"

    review_resp = restarted.put(
        f"/api/batches/{batch_id}/settings",
        json={"currency": "USD", "declared_by": "Reviewer"},
        headers=HEADERS,
    )
    assert review_resp.status_code == 409
    assert state["ready"] is False


def test_app_finding_05_child_field_correction_displays_unnormalized_value(
    app_settings: Settings,
):
    """Read corrected child field values from verified verdicts rather than raw event text.

    For line items, adjustments, and additional amounts, ``_record_view`` returns the
    unnormalized ``CorrectionEvent.new_value`` instead of ``field_verdicts``. Entering a
    non-canonical decimal such as ``016.70`` makes ``state_view`` show ``016.70`` while
    the JSON export and re-verifier hold ``16.70``.
    """
    client = _client(app_settings, lambda _req: _invoice_payload())
    batch_id = _upload_texts(client, [("invoice.txt", b"Copperleaf Bindery Invoice CB-8812")])
    assert _wait_ready(client, batch_id)["status"] == "ready"

    state = client.get(f"/api/batches/{batch_id}/state").json()
    record = state["documents"][0]["records"][0]
    amount_field = next(f for f in record["children"][0]["fields"] if f["name"] == "amount")

    resp = client.post(
        f"/api/batches/{batch_id}/events",
        json={
            "type": "correction",
            "actor": "Reviewer",
            "reason": "Fix line amount",
            "record": record["ref"],
            "field": amount_field["path"],
            "expected_revision": record["revision"],
            "old_value": amount_field["current"]["value"],
            "new_value": "016.70",
        },
        headers=HEADERS,
    )
    assert resp.status_code == 200, resp.text

    updated = client.get(f"/api/batches/{batch_id}/state").json()
    exported = json.loads(client.get(f"/api/batches/{batch_id}/export.json").text)
    verdict_value = exported["documents"][0]["field_verdicts"][amount_field["path"]]["resolution"][
        "value"
    ]
    shown = next(
        f
        for f in updated["documents"][0]["records"][0]["children"][0]["fields"]
        if f["name"] == "amount"
    )
    assert verdict_value == "16.70"
    assert shown["current"]["value"] == verdict_value
