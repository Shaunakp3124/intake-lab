"""Regressions for defects found in the final product walkthrough.

All text here is invented for the test; nothing comes from a case document.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from intake_engine import schema
from intake_engine.llm import FakeModelClient
from intake_engine.service import (
    QUOTE_LOCATION_MIN_CHARS,
    Settings,
    approximate_quote_locations,
)
from tests import test_reconcile as reconcile_helpers
from tests.test_api import (
    BANK_NO_CURRENCY,
    HEADERS,
    make_client,
    make_handler,
    upload,
    wait_ready,
)

WEB = Path(__file__).resolve().parent.parent / "intake_engine" / "web"


def _line(evidence_id: str, text: str, top: float, page: int = 1) -> dict:
    """An independently scanned line with a box, as the evidence layer reports it."""
    return {
        "evidence_id": evidence_id,
        "independent": True,
        "page": page,
        "text": text,
        "region": {"image_id": f"p{page}-image", "bbox": [0.1, top, 0.6, top + 0.03]},
    }


def _quote(evidence_id: str, reported_text: str, page: int = 1) -> dict:
    """What the reader says it saw: no geometry of its own."""
    return {
        "evidence_id": evidence_id,
        "independent": False,
        "page": page,
        "reported_text": reported_text,
        "region": None,
    }


def test_a_quote_is_placed_on_the_one_scanned_line_that_reads_like_it() -> None:
    evidence = [
        _line("l1", "Qvarnholm Smedja", 0.10),
        _line("l2", "Sublotal 81.4O", 0.40),  # a noisy scan of the subtotal line
        _line("l3", "Kortbetalning 9912", 0.70),
        _quote("q1", "Subtotal 81.40"),
    ]
    placed = approximate_quote_locations(evidence)
    assert set(placed) == {"q1"}
    assert placed["q1"]["evidence_id"] == "l2"
    # The box is the scanned line's own box, labelled approximate, never an invented one.
    assert placed["q1"]["region"]["bbox"] == evidence[1]["region"]["bbox"]
    assert placed["q1"]["region"]["precision"] == "approximate"
    assert 0.7 <= placed["q1"]["similarity"] <= 1.0


def test_a_quote_with_two_equally_plausible_lines_is_not_placed() -> None:
    evidence = [
        _line("l1", "Total 44.10", 0.30),
        _line("l2", "Total 44.10", 0.60),  # the same words twice: no way to tell which
        _quote("q1", "Total 44.10"),
    ]
    assert approximate_quote_locations(evidence) == {}


def test_a_shared_number_alone_never_places_a_quote() -> None:
    evidence = [
        _line("l1", "Rumsnummer 5120 plan fem", 0.20),
        _line("l2", "Telefon 08 5120 771", 0.50),
        _quote("q1", "Summa att betala 51.20"),
    ]
    assert approximate_quote_locations(evidence) == {}


def test_short_quotes_and_other_pages_are_left_unplaced() -> None:
    short = "7.5"
    assert len(re.sub(r"[^0-9a-z]", "", short)) < QUOTE_LOCATION_MIN_CHARS
    evidence = [
        _line("l1", "Moms 7.5", 0.20, page=1),
        _line("l2", "Betalat kontant 120.00", 0.50, page=2),
        _quote("q1", short, page=1),
        _quote("q2", "Betalat kontant 120.00", page=1),  # its only look-alike is on page 2
    ]
    assert approximate_quote_locations(evidence) == {}


def test_two_quotes_claiming_one_line_equally_place_neither() -> None:
    evidence = [
        _line("l1", "Dricks 12.00", 0.20),
        _line("l2", "Frakt och emballage 30.00", 0.60),
        _quote("q1", "Dricks 12.00"),
        _quote("q2", "Dricks 12.00"),
    ]
    assert approximate_quote_locations(evidence) == {}


def test_evidence_that_already_has_a_position_is_left_alone() -> None:
    located = _quote("q1", "Subtotal 81.40")
    located["region"] = {"image_id": "p1-image", "bbox": [0.2, 0.2, 0.4, 0.25]}
    evidence = [_line("l1", "Subtotal 81.40", 0.40), located]
    assert approximate_quote_locations(evidence) == {}


# --------------------------------------------------------------------------- the page


def test_the_page_has_no_inline_event_handlers() -> None:
    """The page's own script policy blocks inline handlers; every one was a console error."""
    html = (WEB / "index.html").read_text(encoding="utf-8")
    inline = re.findall(r"<[^>]*\s(on[a-z]+)\s*=", html)
    assert inline == []
    assert "sc-click=" in html


def test_the_page_makes_no_accounting_import_claims() -> None:
    """Exports are a review record; no accounting package import has been tested."""
    text = (WEB / "index.html").read_text(encoding="utf-8")
    text += (WEB / "src" / "app" / "component.js").read_text(encoding="utf-8")
    assert "quickbooks" not in text.lower()
    assert "not a tested import format" in text


def test_the_stale_duplicate_template_is_gone() -> None:
    assert not (WEB / "src" / "app" / "template.html").exists()
    assert (WEB / "favicon.svg").exists()


# --------------------------------------------------------------------------- the review queue

HARNESS = Path(__file__).with_name("web_queue_harness.js")
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


@pytest.fixture
def settings(tmp_path):
    return Settings(
        data_dir=tmp_path / "var",
        ledger=tmp_path / "ledger.jsonl",
        env_file=tmp_path / "missing.env",
        demo_replay=tmp_path / "replay",
        workers=2,
    )


def queue_of(state: dict, deferred: dict | None = None) -> dict:
    """The review queue the reviewer screen itself builds for this batch state."""
    done = subprocess.run(
        ["node", str(HARNESS)],
        input=json.dumps({"state": state, "deferred": deferred or {}}),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def post(client, batch_id: str, event: dict) -> dict:
    response = client.post(f"/api/batches/{batch_id}/events", json=event, headers=HEADERS)
    assert response.status_code == 200, response.text
    return response.json()


@needs_node
def test_the_batch_currency_is_asked_before_any_match_and_only_once(settings) -> None:
    """Currency can only be declared before the first decision, so it must come first."""
    client = make_client(settings, FakeModelClient(make_handler(BANK_NO_CURRENCY)))
    batch_id = upload(client, "invoice-discount.pdf", "bank-statement.pdf")
    wait_ready(client, batch_id)
    queue = queue_of(client.get(f"/api/batches/{batch_id}/state").json())

    kinds = [item["kind"] for item in queue["live"]]
    assert kinds.count("cur") == 1
    assert queue["first"] == "cur" and kinds[0] == "cur"
    assert queue["links"] >= 1
    # One question per proposed match, never one per record of the pair.
    assert kinds.count("match") == queue["links"]

    response = client.put(
        f"/api/batches/{batch_id}/settings",
        json={"currency": "USD", "declared_by": "Owner"},
        headers=HEADERS,
    )
    assert response.status_code == 200, response.text
    after = queue_of(client.get(f"/api/batches/{batch_id}/state").json())
    assert "cur" not in [item["kind"] for item in after["live"]]
    assert [item["state"] for item in after["done"] if item["kind"] == "cur"] == ["answered"]
    assert after["first"] is not None and after["first"] != "cur"


@needs_node
def test_set_aside_and_parked_items_stay_visible_without_blocking_the_rest(settings) -> None:
    client = make_client(settings)
    batch_id = upload(client, "invoice-discount.pdf", "bank-statement.pdf")
    wait_ready(client, batch_id)
    state = client.get(f"/api/batches/{batch_id}/state").json()
    queue = queue_of(state)
    match = next(item for item in queue["live"] if item["kind"] == "match")

    # "Decide later" is the reviewer's own note: the match stays open, after everything else.
    later = queue_of(state, {match["id"]: True})
    assert match["id"] not in [item["id"] for item in later["live"]]
    assert [item["id"] for item in later["deferred"]] == [match["id"]]
    assert later["first"] != match["id"]

    # "Needs info" is a recorded decision: the record waits and is not asked again.
    row = next(
        entry
        for entry in state["worksheet"]
        if not entry.get("open_link_ids") and entry["review_state"] == "unreviewed"
    )
    outcome = post(
        client,
        batch_id,
        {
            "type": "approval",
            "actor": "Owner",
            "entry_id": row["entry_id"],
            "action": "needs_info",
            "expected_revisions": row["revisions"],
        },
    )
    assert outcome["outcome"] == "applied", outcome
    parked = queue_of(client.get(f"/api/batches/{batch_id}/state").json())
    assert len(parked["waiting"]) == 1 and parked["waiting"][0]["state"] == "parked"
    assert parked["waiting"][0]["id"] not in [item["id"] for item in parked["live"]]


# --------------------------------------------------------------------------- paid means paid


def _paid_on(wording: str | None) -> schema.PaymentStateObservation:
    """A "paid" reading that cites the given wording as its only basis."""
    return schema.PaymentStateObservation(value="paid", status="read", raw_text=wording)


@pytest.mark.parametrize("wording", ["AMOUNT BILLED", "Total", "Charged to room", None])
def test_a_charge_or_an_amount_alone_is_not_counted_as_paid(wording) -> None:
    """The reader has called such wording "paid" on some runs; it is not a cash movement."""
    receipt = reconcile_helpers.sale(state=_paid_on(wording), method=None)
    result = reconcile_helpers.run(receipt, reconcile_helpers.bank(reconcile_helpers.bank_record()))
    row = reconcile_helpers.entry_for(result, "src-sale")
    assert (row.transaction_kind, row.signed_amount, row.payment_state) == (
        "unknown",
        None,
        "unknown",
    )
    assert "PAYMENT_NOT_ESTABLISHED" in row.flags
    # Its bank line is still offered, as the possible payment of a document that shows none.
    assert [link.features["document_role"] for link in result.links] == ["payment_state_unknown"]


@pytest.mark.parametrize(
    "fields",
    [
        {"state": _paid_on("PAID IN FULL"), "method": None},
        {"state": _paid_on("Payment received with thanks"), "method": None},
        {"state": _paid_on("AMOUNT BILLED"), "method": "card"},
        {"state": _paid_on("AMOUNT BILLED"), "method": None, "last4": "4821"},
        {"state": _paid_on("Total"), "method": None, "tendered": "20.00", "change": "7.60"},
    ],
)
def test_stated_payment_or_a_read_tender_still_counts_as_paid(fields) -> None:
    result = reconcile_helpers.run(reconcile_helpers.sale(**fields))
    row = reconcile_helpers.entry_for(result, "src-sale")
    assert (row.transaction_kind, str(row.signed_amount), row.payment_state) == (
        "outflow",
        "-12.40",
        "paid",
    )
    assert "PAYMENT_NOT_ESTABLISHED" not in row.flags
