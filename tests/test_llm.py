"""Model client tests. Every request goes to a mock transport; sockets are blocked."""

import base64
import hashlib
import json
import socket
import subprocess
import sys
import traceback
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from intake_engine.llm import (
    CHAT_URL,
    ApiKeyError,
    FakeModelClient,
    LedgerEntry,
    LedgerError,
    ModelPrice,
    OpenRouterClient,
    ReplayCache,
    SpendLedger,
    key_status,
    load_api_key,
    request_sha256,
)
from intake_engine.runtime import ImagePart, ModelCallError, ModelRequest, TextPart

KEY = "sk-or-v1-synthetic-test-key-0123456789abcdef"
PNG = b"\x89PNG\r\n\x1a\nsynthetic image bytes"
SCHEMA = {
    "type": "object",
    "properties": {"total": {"type": "string"}, "currency": {"type": "string"}},
    "required": ["total", "currency"],
    "additionalProperties": False,
}
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to reach the network")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def make_request(**overrides) -> ModelRequest:
    values = dict(
        model="vendor/model-1",
        system="Read the document.",
        parts=(TextPart("Extract."), ImagePart("image/png", PNG, label="Page 1")),
        json_schema=SCHEMA,
        seed=7,
        tag="E00/A/fixture-1",
    )
    values.update(overrides)
    return ModelRequest(**values)


def completion(**changes) -> dict:
    body = {
        "id": "gen-synthetic",
        "model": "vendor/model-1-2026",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": '{"total":"4.50"}', "refusal": None},
            }
        ],
        "usage": {"prompt_tokens": 1000, "completion_tokens": 20, "cost": 0.000484},
        "openrouter_metadata": {
            "endpoints": {
                "available": [
                    {"provider": "Other", "selected": False},
                    {"provider": "ExampleHost", "selected": True},
                ]
            }
        },
    }
    body.update(changes)
    return body


def choice(**changes) -> list[dict]:
    value = completion()["choices"][0]
    value.update(changes)
    return [value]


class Server:
    """A mock transport that records requests and always answers the same way."""

    def __init__(self, body=None, status=200, *, raises=None, content=None):
        self.body = completion() if body is None else body
        self.status, self.raises, self.content = status, raises, content
        self.requests: list[httpx.Request] = []
        self.transport = httpx.MockTransport(self._handle)

    def _handle(self, request):
        self.requests.append(request)
        if self.raises is not None:
            raise self.raises
        if self.content is not None:
            return httpx.Response(self.status, content=self.content)
        return httpx.Response(self.status, json=self.body)


class Rig:
    def __init__(self, tmp_path, server=None, *, cap="10", mode="live", **client_options):
        self.server = server or Server()
        self.ledger = SpendLedger(tmp_path / "spend" / "ledger.jsonl", cap)
        self.cache = ReplayCache(tmp_path / "cache")
        self.client = OpenRouterClient(
            KEY if mode == "live" else None,
            self.ledger,
            self.cache,
            mode=mode,
            transport=self.server.transport,
            **client_options,
        )

    def lines(self) -> list[dict]:
        if not self.ledger.path.exists():
            return []
        return [json.loads(line) for line in self.ledger.path.read_text().splitlines()]

    def cached(self) -> list[Path]:
        return sorted(self.cache.dir.rglob("*.json"))


def spend(ledger, amount: str):
    ledger.record(
        LedgerEntry(
            tag="prior",
            model="vendor/model-1",
            request_sha256="0" * 64,
            status="ok",
            cost_usd=Decimal(amount),
            cost_basis="reported",
        )
    )


def fail(rig, request=None) -> ModelCallError:
    with pytest.raises(ModelCallError) as caught:
        rig.client.complete(request or make_request())
    return caught.value


# --------------------------------------------------------------------------- request shape


def test_request_sent_to_the_provider(tmp_path):
    rig = Rig(tmp_path)
    response = rig.client.complete(make_request(timeout_s=30))

    (sent,) = rig.server.requests
    assert (sent.method, str(sent.url)) == ("POST", CHAT_URL)
    assert sent.headers["authorization"] == f"Bearer {KEY}"
    assert sent.headers["x-openrouter-metadata"] == "enabled"
    assert sent.extensions["timeout"]["read"] == 30
    data_url = "data:image/png;base64," + base64.b64encode(PNG).decode()
    assert json.loads(sent.content) == {
        "model": "vendor/model-1",
        "messages": [
            {"role": "system", "content": "Read the document."},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Extract."},
                    {"type": "text", "text": "Page 1"},
                    {"type": "image_url", "image_url": {"url": data_url}},
                ],
            },
        ],
        "temperature": 0.0,
        "max_tokens": 4000,
        "seed": 7,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "extraction", "strict": True, "schema": SCHEMA},
        },
        "stream": False,
        "provider": {
            "allow_fallbacks": False,
            "require_parameters": True,
            "data_collection": "deny",
            "zdr": True,
        },
    }
    assert b"E00/A/fixture-1" not in sent.content
    assert response.request_sha256 == hashlib.sha256(sent.content).hexdigest()
    assert response.request_sha256 == request_sha256(make_request())


def test_optional_fields_are_left_out(tmp_path):
    rig = Rig(tmp_path, require_zdr=False)
    rig.client.complete(
        make_request(json_schema=None, seed=None, parts=(ImagePart("image/jpeg", b"x"),))
    )
    body = json.loads(rig.server.requests[0].content)
    assert "response_format" not in body and "seed" not in body and "zdr" not in body["provider"]
    assert [p["type"] for p in body["messages"][1]["content"]] == ["image_url"]


def test_schema_property_order_is_preserved(tmp_path):
    rig = Rig(tmp_path)
    rig.client.complete(make_request())
    sent = rig.server.requests[0].content.decode()
    assert sent.index('"total":{') < sent.index('"currency":{')


@pytest.mark.parametrize(
    "change",
    [
        {"model": "vendor/model-2"},
        {"system": "Other."},
        {"seed": 8},
        {"parts": (TextPart("Extract."), ImagePart("image/png", PNG + b"!", label="Page 1"))},
        {"parts": (ImagePart("image/png", PNG, label="Page 1"), TextPart("Extract."))},
    ],
)
def test_request_hash_covers_everything_sent(change):
    assert request_sha256(make_request(**change)) != request_sha256(make_request())


def test_request_hash_ignores_what_is_not_sent():
    assert request_sha256(make_request(tag="x", timeout_s=5)) == request_sha256(make_request())


# --------------------------------------------------------------------------- success


def test_successful_call(tmp_path):
    rig = Rig(tmp_path)
    response = rig.client.complete(make_request())

    assert response.text == '{"total":"4.50"}'
    assert response.finish_reason == "stop"
    assert response.model_reported == "vendor/model-1-2026"
    assert response.provider_reported == "ExampleHost"
    assert (response.prompt_tokens, response.completion_tokens) == (1000, 20)
    assert response.cost_usd == Decimal("0.000484")
    assert response.latency_ms >= 0 and response.replayed is False
    assert response.raw["id"] == "gen-synthetic"

    (line,) = rig.lines()
    assert line["ts"].endswith("Z")
    assert line["tag"] == "E00/A/fixture-1"
    assert line["model"] == "vendor/model-1"
    assert line["request_sha256"] == response.request_sha256
    assert (line["prompt_tokens"], line["completion_tokens"]) == (1000, 20)
    assert line["reported_cost_usd"] == line["cost_usd"] == "0.000484"
    assert (line["cost_basis"], line["status"], line["error_kind"]) == ("reported", "ok", None)
    assert rig.ledger.total_usd() == Decimal("0.000484")
    assert rig.ledger.pending_usd() == 0


def test_tiny_costs_are_kept_exactly(tmp_path):
    rig = Rig(tmp_path, Server(completion(usage={"cost": 4.84e-7})))
    rig.client.complete(make_request())
    assert rig.lines()[0]["cost_usd"] == "0.000000484"


def test_byok_inference_cost_is_added(tmp_path):
    usage = {"cost": 0.01, "is_byok": True, "cost_details": {"upstream_inference_cost": 0.2}}
    rig = Rig(tmp_path, Server(completion(usage=usage)))
    assert rig.client.complete(make_request()).cost_usd == Decimal("0.21")


def test_truncated_text_is_returned_with_its_finish_reason(tmp_path):
    rig = Rig(tmp_path, Server(completion(choices=choice(finish_reason="length"))))
    assert rig.client.complete(make_request()).finish_reason == "length"


def test_content_given_as_parts_is_joined(tmp_path):
    message = {"content": [{"type": "text", "text": "a"}, {"type": "text", "text": "b"}]}
    rig = Rig(tmp_path, Server(completion(choices=choice(message=message))))
    assert rig.client.complete(make_request()).text == "ab"


# --------------------------------------------------------------------------- missing cost

PRICES = {"vendor/model-1": ModelPrice(Decimal("0.000002"), Decimal("0.00001"))}
TOKENS = {"prompt_tokens": 1000, "completion_tokens": 20}


@pytest.mark.parametrize(
    ("usage", "prices", "expected"),
    [
        (TOKENS, PRICES, "0.002200"),
        ({**TOKENS, "cost": None}, PRICES, "0.002200"),
        ({**TOKENS, "cost": -1}, PRICES, "0.002200"),
        (TOKENS, None, "0.25"),
        ({"prompt_tokens": 1000}, PRICES, "0.25"),
        (None, PRICES, "0.25"),
        ({"prompt_tokens": 0, "completion_tokens": 0}, PRICES, "0.25"),
        (TOKENS, {"vendor/model-1": ModelPrice("0", "0")}, "0.25"),
        (TOKENS, {"vendor/model-1": ModelPrice("0", "0", per_request="0.003")}, "0.003"),
    ],
)
def test_missing_cost_is_estimated_and_never_zero(tmp_path, usage, prices, expected):
    rig = Rig(tmp_path, Server(completion(usage=usage)), prices=prices)
    response = rig.client.complete(make_request())
    assert response.cost_usd is None
    (line,) = rig.lines()
    assert line["reported_cost_usd"] is None and line["cost_basis"] == "estimated"
    assert Decimal(line["cost_usd"]) == Decimal(expected)
    assert rig.ledger.total_usd() > 0


# --------------------------------------------------------------------------- cap


def test_a_call_that_reaches_the_cap_exactly_is_allowed(tmp_path):
    rig = Rig(tmp_path, cap="1.00")
    spend(rig.ledger, "0.75")
    rig.client.complete(make_request())
    assert len(rig.server.requests) == 1


def test_a_call_that_could_pass_the_cap_is_not_made(tmp_path):
    rig = Rig(tmp_path, cap="1.00")
    spend(rig.ledger, "0.750001")
    error = fail(rig)
    assert error.kind == "budget_exceeded" and error.cost_usd is None
    assert error.__context__ is None
    assert rig.server.requests == [] and rig.cached() == []
    blocked = rig.lines()[-1]
    assert (blocked["status"], blocked["error_kind"]) == ("blocked", "budget_exceeded")
    assert (blocked["cost_usd"], blocked["cost_basis"]) == ("0", "not_charged")
    assert rig.ledger.total_usd() == Decimal("0.750001")


def test_a_call_in_flight_counts_against_the_cap(tmp_path):
    ledger = SpendLedger(tmp_path / "ledger.jsonl", "0.40")
    seen = []

    def handle(request):
        seen.append(ledger.pending_usd())
        with pytest.raises(ModelCallError) as caught:
            ledger.reserve()
        seen.append(caught.value.kind)
        return httpx.Response(200, json=completion())

    client = OpenRouterClient(
        KEY, ledger, ReplayCache(tmp_path / "c"), mode="live", transport=httpx.MockTransport(handle)
    )
    client.complete(make_request())
    assert seen == [Decimal("0.25"), "budget_exceeded"]
    assert ledger.pending_usd() == 0


def test_an_interrupted_call_is_recorded_as_possibly_charged(tmp_path):
    rig = Rig(tmp_path, Server(raises=KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt):
        rig.client.complete(make_request())
    (line,) = rig.lines()
    assert (line["error_kind"], line["cost_usd"], line["cost_basis"]) == (
        "aborted",
        "0.25",
        "estimated",
    )
    assert rig.ledger.pending_usd() == 0


@pytest.mark.parametrize(
    "damage", [b'{"cost_usd": "0.1', b'{"tag": "x"}\n', b'{"cost_usd": 1.5}\n']
)
def test_an_unreadable_ledger_stops_spending(tmp_path, damage):
    rig = Rig(tmp_path)
    rig.ledger.path.parent.mkdir(parents=True)
    rig.ledger.path.write_bytes(damage)
    with pytest.raises(LedgerError):
        rig.ledger.total_usd()
    assert fail(rig).kind == "budget_exceeded"
    assert rig.server.requests == []
    # The new line did not run into the damaged one.
    assert json.loads(rig.ledger.path.read_bytes().splitlines()[-1])["status"] == "blocked"


@pytest.mark.parametrize("cap", [10.0, True])
def test_the_cap_cannot_be_a_float(tmp_path, cap):
    with pytest.raises(TypeError):
        SpendLedger(tmp_path / "l", cap)


def test_reserve_must_be_positive(tmp_path):
    with pytest.raises(ValueError):
        SpendLedger(tmp_path / "l", "1", reserve_per_call="0")


def run_processes(code: str, path: Path, count: int) -> list[str]:
    processes = [
        subprocess.Popen(
            [sys.executable, "-c", code, str(path)], cwd=ROOT, stdout=subprocess.PIPE, text=True
        )
        for _ in range(count)
    ]
    outputs = [p.communicate(timeout=60)[0] for p in processes]
    assert [p.returncode for p in processes] == [0] * count
    return outputs


def test_processes_can_append_at_once(tmp_path):
    code = """
import sys
from decimal import Decimal
from intake_engine.llm import LedgerEntry, SpendLedger
ledger = SpendLedger(sys.argv[1], "1000")
for _ in range(40):
    reservation = ledger.reserve()
    ledger.record(
        LedgerEntry("t" * 5000, "m", "0" * 64, "ok", Decimal("0.01"), "reported"),
        reservation=reservation,
    )
"""
    path = tmp_path / "ledger.jsonl"
    run_processes(code, path, 4)
    ledger = SpendLedger(path, "1000")
    assert len(path.read_text().splitlines()) == 160
    assert ledger.total_usd() == Decimal("1.60")
    assert ledger.pending_usd() == 0


def test_processes_cannot_jointly_pass_the_cap(tmp_path):
    code = """
import sys
from intake_engine.llm import SpendLedger
from intake_engine.runtime import ModelCallError
try:
    SpendLedger(sys.argv[1], "0.50").reserve()
    print("reserved")
except ModelCallError as error:
    print(error.kind)
"""
    outputs = run_processes(code, tmp_path / "ledger.jsonl", 5)
    assert sorted(o.strip() for o in outputs) == ["budget_exceeded"] * 3 + ["reserved"] * 2


# --------------------------------------------------------------------------- error mapping


def api_error(code, error_type=None, **metadata) -> dict:
    if error_type:
        metadata["error_type"] = error_type
    return {"error": {"code": code, "message": "synthetic failure", "metadata": metadata}}


def server(*args, **kwargs):
    return lambda: Server(*args, **kwargs)


# (server, expected kind, expected ledger cost, basis)
FAILURES = {
    "read-timeout": (server(raises=httpx.ReadTimeout("t")), "timeout", "0.25", "estimated"),
    "connect-timeout": (server(raises=httpx.ConnectTimeout("t")), "timeout", "0", "not_charged"),
    "no-connection": (server(raises=httpx.ConnectError("c")), "http_error", "0", "not_charged"),
    "broken-reply": (
        server(raises=httpx.RemoteProtocolError("r")),
        "http_error",
        "0.25",
        "estimated",
    ),
    "400": (server(api_error(400), 400), "http_error", "0", "not_charged"),
    "401": (server(api_error(401), 401), "http_error", "0", "not_charged"),
    "402": (server(api_error(402), 402), "http_error", "0", "not_charged"),
    "429": (server(api_error(429), 429), "http_error", "0", "not_charged"),
    "503": (server(api_error(503), 503), "http_error", "0", "not_charged"),
    "403-permission": (server(api_error(403), 403), "http_error", "0", "not_charged"),
    "403-moderation": (
        server(api_error(403, reasons=["x"], flagged_input="Total 4.50"), 403),
        "refused",
        "0.25",
        "estimated",
    ),
    "403-refusal": (server(api_error(403, "refusal"), 403), "refused", "0.25", "estimated"),
    "408": (server(api_error(408), 408), "timeout", "0.25", "estimated"),
    "504": (server(api_error(504), 504), "timeout", "0.25", "estimated"),
    "500": (server(api_error(500), 500), "http_error", "0.25", "estimated"),
    "502-html": (server(status=502, content=b"<html>"), "http_error", "0.25", "estimated"),
    "redirect": (server(status=302, content=b""), "http_error", "0.25", "estimated"),
    "200-error-body": (
        server(api_error(502, "provider_unavailable")),
        "http_error",
        "0.25",
        "estimated",
    ),
    "200-timeout-body": (server(api_error(504, "timeout")), "timeout", "0.25", "estimated"),
    "not-json": (server(content=b"not json"), "invalid_response", "0.25", "estimated"),
    "json-list": (server(content=b"[1]"), "invalid_response", "0.25", "estimated"),
    "no-choices": (server(completion(choices=[])), "invalid_response", "0.000484", "reported"),
    "no-message": (
        server(completion(choices=[{"finish_reason": "stop"}])),
        "invalid_response",
        "0.000484",
        "reported",
    ),
    "empty-text": (
        server(completion(choices=choice(finish_reason="length", message={"content": None}))),
        "invalid_response",
        "0.000484",
        "reported",
    ),
    "choice-error": (
        server(completion(choices=choice(finish_reason="error", error={"code": 502}))),
        "http_error",
        "0.000484",
        "reported",
    ),
    "model-refusal": (
        server(completion(choices=choice(message={"content": None, "refusal": "I cannot."}))),
        "refused",
        "0.000484",
        "reported",
    ),
    "content-filter": (
        server(completion(choices=choice(finish_reason="content_filter"))),
        "refused",
        "0.000484",
        "reported",
    ),
}


@pytest.mark.parametrize(("make", "kind", "cost", "basis"), FAILURES.values(), ids=FAILURES.keys())
def test_failures_are_typed_recorded_once_and_not_retried(tmp_path, make, kind, cost, basis):
    rig = Rig(tmp_path, make())
    error = fail(rig)

    assert error.kind == kind
    assert error.cost_usd == (Decimal(cost) if basis == "reported" else None)
    assert len(rig.server.requests) == 1
    (line,) = rig.lines()
    assert (line["status"], line["error_kind"]) == ("error", kind)
    assert (Decimal(line["cost_usd"]), line["cost_basis"]) == (Decimal(cost), basis)
    assert rig.cached() == []
    assert rig.ledger.pending_usd() == 0


def test_moderation_errors_do_not_repeat_document_text(tmp_path):
    rig = Rig(tmp_path, Server(api_error(403, flagged_input="Total 4.50"), 403))
    assert "Total 4.50" not in str(fail(rig))


# --------------------------------------------------------------------------- replay


def test_replay_returns_the_recording_without_network_or_spend(tmp_path):
    live = Rig(tmp_path).client.complete(make_request())

    rig = Rig(tmp_path, Server(raises=AssertionError("replay must not send")), mode="replay")
    before = rig.ledger.path.read_bytes()
    replay = rig.client.complete(make_request(tag="another-run"))

    assert replay.replayed is True
    assert (replay.text, replay.request_sha256) == (live.text, live.request_sha256)
    assert (replay.cost_usd, replay.latency_ms) == (live.cost_usd, live.latency_ms)
    assert (replay.provider_reported, replay.raw) == (live.provider_reported, live.raw)
    assert rig.server.requests == []
    assert rig.ledger.path.read_bytes() == before


def test_replay_miss(tmp_path):
    rig = Rig(tmp_path, mode="replay")
    assert fail(rig).kind == "replay_miss"
    assert rig.server.requests == [] and rig.lines() == []


def test_replay_ignores_the_spend_cap(tmp_path):
    Rig(tmp_path).client.complete(make_request())
    rig = Rig(tmp_path, mode="replay", cap="0")
    assert rig.client.complete(make_request()).replayed


def test_cache_holds_the_request_with_images_by_hash(tmp_path):
    rig = Rig(tmp_path)
    response = rig.client.complete(make_request())
    (path,) = rig.cached()
    assert path.name == f"{response.request_sha256}.json"
    text = path.read_text()
    assert base64.b64encode(PNG).decode() not in text
    entry = json.loads(text)
    assert entry["request"]["messages"][1]["content"][2]["image_url"] == {
        "sha256": hashlib.sha256(PNG).hexdigest(),
        "media_type": "image/png",
        "byte_size": len(PNG),
    }
    assert entry["request"]["response_format"]["json_schema"]["schema"] == SCHEMA
    assert entry["response"] == response.raw


def test_recording_again_keeps_the_earlier_response(tmp_path):
    for text in ("first", "second", "third"):
        body = completion(choices=choice(message={"content": text}))
        Rig(tmp_path, Server(body)).client.complete(make_request())
    assert Rig(tmp_path, mode="replay").client.complete(make_request()).text == "third"
    history = sorted((tmp_path / "cache" / "history").iterdir())
    kept = [json.loads(p.read_text())["response"]["choices"][0] for p in history]
    assert [c["message"]["content"] for c in kept] == ["first", "second"]


@pytest.mark.parametrize("damage", ["{", "{}", '{"request_sha256": "x", "response": {}}'])
def test_damaged_cache_entry(tmp_path, damage):
    Rig(tmp_path).client.complete(make_request())
    next((tmp_path / "cache").glob("*.json")).write_text(damage)
    assert fail(Rig(tmp_path, mode="replay")).kind == "invalid_response"


# --------------------------------------------------------------------------- the key


def everything_under(path: Path) -> bytes:
    return b"".join(p.read_bytes() for p in path.rglob("*") if p.is_file())


def test_cache_and_ledger_never_contain_the_key(tmp_path):
    echo = completion(
        choices=choice(message={"content": f"you sent {KEY}"}),
        debug={KEY: [f"Bearer {KEY}"]},
    )
    rig = Rig(tmp_path, Server(echo))
    response = rig.client.complete(make_request(tag=f"tag {KEY}"))

    written = everything_under(tmp_path)
    assert rig.cached() and rig.lines()
    assert KEY.encode() not in written
    assert KEY not in response.text and KEY not in json.dumps(response.raw)
    assert KEY not in repr(rig.client) + str(vars(rig.ledger)) + str(vars(rig.cache))


@pytest.mark.parametrize(
    "make",
    [
        server({"error": {"code": 401, "message": f"bad key {KEY}"}}, 401),
        server(completion(choices=choice(message={"refusal": f"no {KEY}"}))),
        server(raises=httpx.ConnectError(f"failed with Bearer {KEY}")),
        server(raises=httpx.ReadError(f"failed with Bearer {KEY}")),
    ],
)
def test_errors_never_contain_the_key(tmp_path, make):
    rig = Rig(tmp_path, make())
    error = fail(rig)
    assert KEY not in "".join(traceback.format_exception(error)) + repr(error)
    assert error.__context__ is None
    assert KEY.encode() not in everything_under(tmp_path)


@pytest.mark.parametrize("bad", ["", "sk or", "sk-or-v1-abc\n", "sk-or-é"])
def test_unusable_keys_are_rejected_without_being_quoted(tmp_path, bad):
    with pytest.raises(ApiKeyError) as caught:
        OpenRouterClient(bad, SpendLedger(tmp_path / "l", "1"), ReplayCache(tmp_path), mode="live")
    assert not bad or bad.strip() not in str(caught.value)


def test_key_from_the_environment_comes_first(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("OPENROUTER_API_KEY=from-file\n")
    monkeypatch.setenv("OPENROUTER_API_KEY", " from-environment ")
    assert load_api_key(env) == "from-environment"
    assert load_api_key() == "from-environment"


@pytest.mark.parametrize(
    "line",
    [
        "OPENROUTER_API_KEY=abc123",
        "export OPENROUTER_API_KEY = 'abc123'",
        'OPENROUTER_API_KEY="abc123"  # synthetic',
        "OPENROUTER_API_KEY=abc123 # synthetic",
        "OPENROUTER_API_KEY=old\nOPENROUTER_API_KEY=abc123",
    ],
)
def test_key_from_an_env_file(tmp_path, monkeypatch, line):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    env = tmp_path / "synthetic.env"
    env.write_text(f"# comment\nOTHER=1\n{line}\n")
    assert load_api_key(env) == "abc123"


@pytest.mark.parametrize(
    "content",
    [
        None,
        b"OTHER=secret-value\n",
        b"OPENROUTER_API_KEY=\n",
        b"OPENROUTER_API_KEY=secret value\n",
        b"OPENROUTER_API_KEY=secret-value\xff\n",
    ],
)
def test_env_file_problems_do_not_quote_its_content(tmp_path, monkeypatch, content):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    env = tmp_path / "synthetic.env"
    if content is not None:
        env.write_bytes(content)
    with pytest.raises(ApiKeyError) as caught:
        load_api_key(env)
    assert "secret" not in "".join(traceback.format_exception(caught.value))


def test_no_env_file_is_searched_for(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(ApiKeyError):
        load_api_key()


KEY_DATA = {
    "label": "sk-or-v1-abc...def",
    "creator_user_id": "user_synthetic",
    "organization_id": "org_synthetic",
    "workspace_id": "ws_synthetic",
    "limit": 10,
    "limit_remaining": 9.5,
    "limit_reset": None,
    "usage": 0.5,
    "usage_daily": 0.5,
    "usage_weekly": 0.5,
    "usage_monthly": 0.5,
    "expires_at": "2027-02-15T00:00:00Z",
    "effective_budget": {
        "budget_id": "budget_synthetic",
        "guardrail_id": "guard_synthetic",
        "limit_usd": 20,
        "remaining_usd": 19.5,
        "spend_usd": 0.5,
        "reset_interval": "monthly",
        "resets_at": "2027-01-01T00:00:00.000Z",
        "scope": "workspace",
    },
    "budgets": [{"guardrail_id": "guard_synthetic"}],
}


def test_key_status_drops_identifying_fields():
    mock = Server({"data": KEY_DATA})
    status = key_status(KEY, transport=mock.transport)

    (sent,) = mock.requests
    assert (sent.method, str(sent.url)) == ("GET", "https://openrouter.ai/api/v1/key")
    assert sent.headers["authorization"] == f"Bearer {KEY}"
    assert (status["limit"], status["remaining"], status["usage"]) == (
        Decimal("10"),
        Decimal("9.5"),
        Decimal("0.5"),
    )
    assert status["effective_budget"]["remaining_usd"] == Decimal("19.5")
    assert status["limit_reset"] is None
    rendered = repr(status)
    for secret in ("synthetic", "sk-or", "guardrail", "workspace_id", "label"):
        assert secret not in rendered


def test_key_status_of_an_unlimited_key():
    status = key_status(KEY, transport=Server({"data": {"limit": None, "usage": 0}}).transport)
    assert status["limit"] is None and status["remaining"] is None and status["usage"] == 0
    assert status["effective_budget"] is None


@pytest.mark.parametrize(
    ("make", "kind"),
    [
        (server({"error": {"code": 401, "message": f"no {KEY}"}}, 401), "http_error"),
        (server(raises=httpx.ReadTimeout(KEY)), "timeout"),
        (server({"unexpected": 1}), "invalid_response"),
        (server(content=b"nope"), "invalid_response"),
    ],
)
def test_key_status_errors(make, kind):
    with pytest.raises(ModelCallError) as caught:
        key_status(KEY, transport=make().transport)
    assert caught.value.kind == kind
    assert KEY not in "".join(traceback.format_exception(caught.value))


# --------------------------------------------------------------------------- fake client


def test_fake_client():
    fake = FakeModelClient(lambda request: {"model": request.model})
    response = fake.complete(make_request())
    assert json.loads(response.text) == {"model": "vendor/model-1"}
    assert response.request_sha256 == request_sha256(make_request())
    assert (response.cost_usd, response.replayed) == (Decimal(0), False)
    assert fake.requests == [make_request()]


def test_fake_client_passes_errors_through():
    def handler(request):
        raise ModelCallError("timeout", "synthetic")

    with pytest.raises(ModelCallError):
        FakeModelClient(handler).complete(make_request())
