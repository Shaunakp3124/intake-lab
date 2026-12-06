"""The reviewer API end to end, with a fake model client. No network, no paid calls.

Documents come from the synthetic smoke set; model outputs are hand-written here
and satisfy ``intake_engine.backends.model_schema``.
"""

import csv
import io
import json
import time
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from intake_engine.api import CLIENT_HEADER, create_app
from intake_engine.backends import model_schema
from intake_engine.llm import FakeModelClient
from intake_engine.runtime import ModelRequest, TextPart
from intake_engine.service import Settings

DOCS = Path(__file__).resolve().parent.parent / "data" / "synthetic" / "smoke-v1" / "documents"
HEADERS = {CLIENT_HEADER: "1"}
SCRIPT = "<script>alert(1)</script>"


def f(value=None, status="read", raw=None, refs=()):
    return {
        "status": status,
        "value": value,
        "raw_text": raw if raw is not None else value,
        "candidates": [],
        "refs": list(refs),
    }


ABSENT = f(status="absent")


def line(description, amount, quantity, unit):
    return {
        "description": f(description),
        "amount": f(amount),
        "quantity": f(quantity),
        "unit_price": f(unit),
    }


INVOICE = {
    "document_type": "invoice",
    "records_complete": "complete",
    "statement": None,
    "quotes": [],
    "records": [
        {
            "record_type": "invoice",
            "pages": [1],
            "currency": f("USD"),
            "merchant": f("Loomvetch Printworks"),
            "document_date": f("2026-09-06"),
            "document_ref": f("IV-5524"),
            "line_items": [
                line(SCRIPT, "16.67", "1", "16.67"),
                line("Proof set", "115.48", "2", "57.74"),
                line("Mounting strips", "154.08", "3", "51.36"),
            ],
            "items_complete": "complete",
            "subtotal": f("286.23"),
            "adjustments": [
                {
                    "kind": "discount",
                    "label": f("Volume discount"),
                    "amount": f("42.93"),
                    "effect": "subtracts",
                    "scope": "document",
                    "line_indexes": [],
                }
            ],
            "adjustments_complete": "complete",
            "total": f("243.30"),
            "additional_amounts": [],
            "amount_paid": f("243.30"),
            "payment_state": f("paid"),
            "payment_method": f("transfer"),
            "card_last4": ABSENT,
            "due_date": f("2026-10-06"),
            "terms": f("Net 30"),
            "amount_due": ABSENT,
            "bill_to": f("Thimblefern Studio"),
        }
    ],
}


def bank_line(day, description, amount, reference, balance):
    return {
        "record_type": "bank_line",
        "pages": [1],
        "currency": ABSENT,
        "posting_date": f(day),
        "transaction_date": ABSENT,
        "description": f(description),
        "amount": f(amount),
        "amount_sign_rule": "printed_sign",
        "balance_after": f(balance),
        "reference": f(reference),
        "card_last4": ABSENT,
    }


BANK = {
    "document_type": "bank_statement",
    "records_complete": "partial",
    "quotes": [],
    "statement": {
        "account_id": f("****6251"),
        "account_owner": f("Thimblefern Studio"),
        "currency": f("USD"),
        "period_start": f("2026-09-01"),
        "period_end": f("2026-09-28"),
        "opening_balance": f("1883.90"),
        "closing_balance": f("1344.21"),
        "lines_complete": "partial",
    },
    "records": [
        bank_line("2026-09-02", "Bramblefern Studio supplies", "-10.91", "BK-02", "1872.99"),
        bank_line("2026-09-11", "Loomvetch Printworks", "-243.30", "IV-5524", "1509.88"),
    ],
}


BANK_NO_CURRENCY = {**BANK, "statement": {**BANK["statement"], "currency": ABSENT}}


def make_handler(bank=BANK):
    def handler(request: ModelRequest) -> dict:
        text = "\n".join(p.text for p in request.parts if isinstance(p, TextPart))
        if "Loomvetch Printworks INVOICE" in text:
            return INVOICE
        if "Sablequill Bank" in text:
            return bank
        raise AssertionError("unexpected document in fake handler")

    return handler


def test_fake_outputs_satisfy_the_model_schema():
    assert model_schema.validate(INVOICE) == []
    assert model_schema.validate(BANK) == []
    assert model_schema.validate(BANK_NO_CURRENCY) == []


@pytest.fixture
def settings(tmp_path):
    return Settings(
        data_dir=tmp_path / "var",
        ledger=tmp_path / "ledger.jsonl",
        env_file=tmp_path / "missing.env",
        demo_replay=tmp_path / "replay",
        workers=2,
    )


def make_client(settings, client=None):
    fake = client or FakeModelClient(make_handler())
    app = create_app(settings, client_factory=lambda kind, _settings: fake)
    return TestClient(app, base_url="http://127.0.0.1")


def wait_ready(client, batch_id, timeout=120):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status = client.get(f"/api/batches/{batch_id}/status").json()
        if status["status"] not in ("queued", "processing"):
            return status
        time.sleep(0.1)
    raise AssertionError("batch did not finish")


def upload(client, *names, extra=()):
    files = [("files", (n, (DOCS / n).read_bytes(), "application/octet-stream")) for n in names]
    files += list(extra)
    response = client.post("/api/batches", files=files, data={"name": "Test"}, headers=HEADERS)
    assert response.status_code == 202, response.text
    return response.json()["batch_id"]


def record_of(state, filename, record_type):
    doc = next(d for d in state["documents"] if d["filename"] == filename)
    return next(r for r in doc["records"] if r["record_type"] == record_type)


def field(record, name):
    return next(x for x in record["fields"] if x["name"] == name)


def post_event(client, batch_id, payload):
    return client.post(f"/api/batches/{batch_id}/events", json=payload, headers=HEADERS)


def test_review_flow_end_to_end(settings):
    client = make_client(settings)
    batch_id = upload(client, "invoice-discount.pdf", "bank-statement.pdf")
    status = wait_ready(client, batch_id)
    assert status["status"] == "ready"
    assert [d["status"] for d in status["documents"]] == ["done", "done"]

    state = client.get(f"/api/batches/{batch_id}/state").json()
    assert state["ready"]
    invoice = record_of(state, "invoice-discount.pdf", "invoice")
    assert field(invoice, "total")["kind"] == "observed"
    assert field(invoice, "total")["observation"]["raw_text"] == "243.30"
    assert field(invoice, "amount_due")["kind"] == "absent"
    assert invoice["checks"] and invoice["routings"]
    doc = next(d for d in state["documents"] if d["filename"] == "invoice-discount.pdf")
    assert doc["pages"][0]["display"]["representation_id"]
    assert any(e.get("region") for e in doc["evidence"])

    # Page image and source text.
    rep = doc["pages"][0]["display"]["representation_id"]
    image = client.get(f"/api/batches/{batch_id}/sources/{doc['source_id']}/representations/{rep}")
    assert image.status_code == 200 and image.headers["content-type"] == "image/png"
    text = client.get(f"/api/batches/{batch_id}/sources/{doc['source_id']}/text").json()
    assert "Loomvetch" in text["pages"][0]["text"]

    # Document strings come back as JSON data, untouched.
    line_rows = [r for c in invoice["children"] for r in c["fields"] if r["name"] == "description"]
    assert any(r["observation"]["value"] == SCRIPT for r in line_rows)
    response = client.get(f"/api/batches/{batch_id}/state")
    assert response.headers["content-type"].startswith("application/json")
    assert "script-src 'self'" in response.headers["content-security-policy"]

    # A link between the invoice and its bank payment, with possible double counting.
    links = state["links"]
    assert links, "expected a proposed payment link"
    link = links[0]
    assert link["status"] in ("proposed", "ambiguous")
    assert link["a_summary"]["filename"] and link["b_summary"]["filename"]
    flagged = [row for row in state["worksheet"] if row["possible_double_counting"]]
    assert len(flagged) == 2, "a proposed link never hides a row"

    # Correct the invoice total.
    total = field(invoice, "total")
    response = post_event(
        client,
        batch_id,
        {
            "type": "correction",
            "actor": "Reviewer A",
            "reason": "Checked against the page",
            "record": invoice["ref"],
            "field": total["path"],
            "expected_revision": invoice["revision"],
            "old_value": total["current"]["value"],
            "new_value": "243.31",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["outcome"] == "applied"
    state = client.get(f"/api/batches/{batch_id}/state").json()
    invoice = record_of(state, "invoice-discount.pdf", "invoice")
    assert invoice["revision"] == 1
    total = field(invoice, "total")
    assert total["kind"] == "human_corrected"
    assert total["current"]["value"] == "243.31"
    assert total["observation"]["value"] == "243.30", "the original observation stays"
    applied = state["history"]["applied"]
    assert applied[0]["before"] == "243.30" and applied[0]["after"] == "243.31"
    assert applied[0]["actor"] == "Reviewer A"

    # A stale page cannot overwrite the newer change.
    stale = post_event(
        client,
        batch_id,
        {
            "type": "correction",
            "actor": "Reviewer B",
            "reason": "stale tab",
            "record": invoice["ref"],
            "field": total["path"],
            "expected_revision": 0,
            "old_value": "243.30",
            "new_value": "1.00",
        },
    )
    assert stale.status_code == 409
    assert stale.json()["reason_code"] == "stale_revision"
    state = client.get(f"/api/batches/{batch_id}/state").json()
    assert state["history"]["rejected"][0]["reason_code"] == "stale_revision"

    # Mark a field unreadable: the choice is kept in the history.
    terms = field(invoice, "terms")
    marked = post_event(
        client,
        batch_id,
        {
            "type": "correction",
            "actor": "Reviewer A",
            "reason": "smudged",
            "mark": "unreadable",
            "record": invoice["ref"],
            "field": terms["path"],
            "expected_revision": 1,
            "old_value": terms["current"]["value"],
        },
    )
    assert marked.json()["outcome"] == "applied"

    # Reject whatever link remains, then approve a worksheet row.
    state = client.get(f"/api/batches/{batch_id}/state").json()
    if state["links"]:
        link = state["links"][0]
        decided = post_event(
            client,
            batch_id,
            {
                "type": "link_decision",
                "actor": "Reviewer A",
                "link_id": link["link_id"],
                "decision": "reject",
                "expected_revisions": link["expected_revisions"],
            },
        )
        assert decided.json()["outcome"] == "applied", decided.text
        state = client.get(f"/api/batches/{batch_id}/state").json()
        assert (
            next(x for x in state["links"] if x["link_id"] == link["link_id"])["status"]
            == "rejected"
        )
    row = next(r for r in state["worksheet"] if r["members"][0]["record_type"] == "bank_line")
    approved = post_event(
        client,
        batch_id,
        {
            "type": "approval",
            "actor": "Reviewer A",
            "entry_id": row["entry_id"],
            "action": "approve",
            "expected_revisions": row["revisions"],
        },
    )
    assert approved.json()["outcome"] == "applied", approved.text

    # The currency is now locked, with a reason.
    locked = client.put(
        f"/api/batches/{batch_id}/settings",
        json={"currency": "USD", "declared_by": "Reviewer A"},
        headers=HEADERS,
    )
    assert locked.status_code == 409
    assert "review event" in locked.json()["error"]["message"]

    # Exports.
    exported = client.get(f"/api/batches/{batch_id}/export.json")
    assert exported.status_code == 200
    assert json.loads(exported.text)["batch_id"] == batch_id
    exported = client.get(f"/api/batches/{batch_id}/export.csv")
    rows = list(csv.DictReader(io.StringIO(exported.text)))
    assert len(rows) == len(state["worksheet"])
    assert any(r["review_state"] == "approved" for r in rows)

    # Events file is append-only and holds the rejection too.
    events = client.get(f"/api/batches/{batch_id}/events").json()["events"]
    assert [e["outcome"] for e in events if e["kind"] == "review_event"].count("rejected") == 1

    # A restart on the same data directory sees the same batch and state.
    state = client.get(f"/api/batches/{batch_id}/state").json()
    again = make_client(settings)
    listed = again.get("/api/batches").json()["batches"]
    assert [b["batch_id"] for b in listed] == [batch_id]
    restored = again.get(f"/api/batches/{batch_id}/state").json()
    assert restored["history"]["applied"] == state["history"]["applied"]


def test_declared_currency_reverifies_without_a_model_call(settings):
    fake = FakeModelClient(make_handler(BANK_NO_CURRENCY))
    client = make_client(settings, fake)
    batch_id = upload(client, "bank-statement.pdf")
    wait_ready(client, batch_id)
    calls = len(fake.requests)

    def currency_check(state):
        bank = record_of(state, "bank-statement.pdf", "bank_line")
        return next(c for c in bank["checks"] if c["check_id"] == "CURRENCY"), bank

    before, bank = currency_check(client.get(f"/api/batches/{batch_id}/state").json())
    assert before["status"] == "unverifiable"
    assert field(bank, "currency")["kind"] == "absent"

    response = client.put(
        f"/api/batches/{batch_id}/settings",
        json={"currency": "usd", "declared_by": "Owner"},
        headers=HEADERS,
    )
    assert response.status_code == 200, response.text
    assert response.json()["declared_currency"]["code"] == "USD"
    state = client.get(f"/api/batches/{batch_id}/state").json()
    after, bank = currency_check(state)
    assert after["status"] == "pass"
    assert field(bank, "currency")["kind"] == "assumed"
    assert any(a["authority"] == "batch_policy" for a in bank["assumptions"])
    assert len(fake.requests) == calls, "re-verification makes no model call"
    assert state["history"]["settings"][0]["after"] == "USD"

    bad = client.put(
        f"/api/batches/{batch_id}/settings",
        json={"currency": "US", "declared_by": "Owner"},
        headers=HEADERS,
    )
    assert bad.status_code == 400


def test_corrupt_file_gets_a_typed_error_and_stays_in_the_batch(settings):
    client = make_client(settings)
    batch_id = upload(
        client,
        "invoice-discount.pdf",
        # A corrupt PNG rather than a corrupt PDF: a failed PDFium load leaves a
        # process-global error code behind that makes ingest misreport a later
        # page-less PDF (see the report; ingest.py is not ours to change).
        extra=[("files", ("broken.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 40, "image/png"))],
    )
    status = wait_ready(client, batch_id)
    assert status["status"] == "ready"
    broken = next(d for d in status["documents"] if d["filename"] == "broken.png")
    assert broken["status"] == "failed"
    assert broken["error"]["code"] == "invalid_input"
    assert broken["error"]["kind"] == "corrupt"
    state = client.get(f"/api/batches/{batch_id}/state").json()
    assert any(r["filename"] == "broken.png" for r in state["recordless_sources"])


def test_demo_without_recordings_says_so_per_document(settings, tmp_path):
    # The real replay client against an empty cache: no network, every document misses.
    from intake_engine.service import default_client_factory

    demo_docs = tmp_path / "demo-docs"
    demo_docs.mkdir()
    for name in ("receipt-itemized.pdf", "email-receipt.eml"):
        (demo_docs / name).write_bytes((DOCS / name).read_bytes())
    settings = replace(settings, demo_documents=demo_docs)
    app = create_app(settings, client_factory=default_client_factory)
    client = TestClient(app, base_url="http://127.0.0.1")
    config = client.get("/api/config").json()
    assert config["live_available"] is False and config["live_unavailable_reason"]
    refused = client.post(
        "/api/batches",
        files=[("files", ("a.txt", b"Total 1.00", "text/plain"))],
        headers=HEADERS,
    )
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "no_api_key"

    response = client.post("/api/demo", json={}, headers=HEADERS)
    assert response.status_code == 202
    batch_id = response.json()["batch_id"]
    status = wait_ready(client, batch_id)
    meta = client.get(f"/api/batches/{batch_id}/state").json()["batch"]
    assert meta["mode"] == "replay" and meta["synthetic_demo"]
    kinds = {d["filename"]: (d["error"] or {}).get("kind") for d in status["documents"]}
    assert kinds["receipt-itemized.pdf"] == "replay_miss"
    assert kinds["email-receipt.eml"] == "replay_miss"


def test_requests_are_guarded(settings):
    client = make_client(settings)
    no_header = client.post("/api/demo", json={})
    assert no_header.status_code == 403
    assert client.get("/api/batches/../../etc/passwd/state").status_code == 404
    assert client.get("/api/batches/b-20260101-000000-zzzzzz/state").status_code == 404
    page = client.get("/")
    assert page.status_code == 200
    csp = page.headers["content-security-policy"]
    assert "default-src 'none'" in csp
    assert "script-src 'self'" in csp
    assert "<script" in page.text
    # Scripts must be external files under /static/; no inline <script>…</script> bodies.
    assert "<script>" not in page.text.lower()
    assert "src=\"/static/" in page.text
    other_host = TestClient(client.app, base_url="http://evil.example")
    assert other_host.get("/api/batches").status_code == 400
