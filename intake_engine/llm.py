"""Model client: OpenRouter, a spend ledger, a record/replay cache and a fake.

One ``complete`` call is at most one HTTPS request. Nothing here retries.

Spend. Every live attempt is one line in an append-only JSONL ledger. Before a
call the client reserves ``reserve_per_call``; the call is refused when recorded
spend plus open reservations plus the new one would pass the cap. Reservations
live beside the ledger, so processes sharing it cannot jointly overshoot. A
process killed mid-call leaves its reservation behind, which keeps counting
against the cap until someone removes it from ``<ledger>.pending``.

What is counted for one attempt (``cost_basis``):

* ``reported``     the provider said what it charged
* ``estimated``    it did not and may have charged: per-token prices when they and
                   the token counts are known, otherwise the whole reservation
* ``not_charged``  the request never left, or was rejected before reaching a model

The API key is sent in the Authorization header and nowhere else. It is removed
from anything received before that is stored or raised.
"""

import base64
import fcntl
import hashlib
import json
import os
import re
import tempfile
import time
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Literal

import httpx

from intake_engine.runtime import (
    ImagePart,
    ModelCallError,
    ModelErrorKind,
    ModelRequest,
    ModelResponse,
    TextPart,
)

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
CHAT_URL = f"{OPENROUTER_BASE_URL}/chat/completions"
KEY_URL = f"{OPENROUTER_BASE_URL}/key"
API_KEY_VARIABLE = "OPENROUTER_API_KEY"
DEFAULT_RESERVE_PER_CALL = Decimal("0.25")

_REDACTED = "[redacted]"
_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_REJECTED_BEFORE_A_MODEL = {400, 401, 402, 403, 404, 405, 413, 422, 429, 503}
"""Statuses OpenRouter documents for requests it turns away. Others may have cost money."""

CostBasis = Literal["reported", "estimated", "not_charged"]


class LedgerError(RuntimeError):
    """The ledger cannot be read reliably, so spend is unknown."""


class ApiKeyError(ValueError):
    """No usable API key. The message never contains key material."""


@dataclass(frozen=True)
class ModelPrice:
    """USD prices used only when the provider does not report a cost."""

    prompt_per_token: Decimal
    completion_per_token: Decimal
    per_request: Decimal = Decimal(0)

    def __post_init__(self):
        for name in ("prompt_per_token", "completion_per_token", "per_request"):
            object.__setattr__(self, name, _money(getattr(self, name), name))


def _money(value: Decimal | str | int, name: str) -> Decimal:
    if isinstance(value, bool | float):
        raise TypeError(f"{name} must be a Decimal, a string or an int, never a float")
    amount = Decimal(value)
    if not amount.is_finite() or amount < 0:
        raise ValueError(f"{name} must be a finite amount of zero or more")
    return amount


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _write_atomically(path: Path, data: bytes) -> None:
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    temp = Path(name)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


# --------------------------------------------------------------------------- ledger


@dataclass(frozen=True)
class LedgerEntry:
    tag: str
    model: str
    request_sha256: str
    status: Literal["ok", "error", "blocked"]
    cost_usd: Decimal
    """What this attempt counts against the cap."""
    cost_basis: CostBasis
    error_kind: str | None = None
    reported_cost_usd: Decimal | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    http_status: int | None = None


class SpendLedger:
    def __init__(
        self,
        path: Path,
        cap_usd: Decimal | str | int,
        *,
        reserve_per_call: Decimal | str | int = DEFAULT_RESERVE_PER_CALL,
    ):
        self.path = Path(path)
        self.cap_usd = _money(cap_usd, "cap_usd")
        self.reserve_per_call = _money(reserve_per_call, "reserve_per_call")
        if self.reserve_per_call == 0:
            raise ValueError("reserve_per_call must be more than zero")
        self._lock_path = self.path.with_name(self.path.name + ".lock")
        self._pending_path = self.path.with_name(self.path.name + ".pending")

    def total_usd(self) -> Decimal:
        with self._locked():
            return self._recorded()

    def pending_usd(self) -> Decimal:
        """Money set aside for calls that have not been recorded yet."""
        with self._locked():
            return self._open_amount(self._reservations())

    def reserve(self) -> str:
        """Set money aside for one call, or raise ``ModelCallError("budget_exceeded")``."""
        with self._locked():
            reservations = self._reservations()
            spent = self._recorded()
            pending = self._open_amount(reservations)
            if spent + pending + self.reserve_per_call > self.cap_usd:
                raise ModelCallError(
                    "budget_exceeded",
                    f"spend cap {self.cap_usd} USD: {spent} recorded, {pending} pending, "
                    f"{self.reserve_per_call} needed for another call",
                )
            reservation = uuid.uuid4().hex
            reservations[reservation] = {
                "amount": str(self.reserve_per_call),
                "ts": _now(),
                "pid": os.getpid(),
            }
            self._save_reservations(reservations)
            return reservation

    def record(self, entry: LedgerEntry, *, reservation: str | None = None) -> None:
        """Append one attempt and release its reservation."""
        line = {
            "ts": _now(),
            "tag": entry.tag,
            "model": entry.model,
            "request_sha256": entry.request_sha256,
            "prompt_tokens": entry.prompt_tokens,
            "completion_tokens": entry.completion_tokens,
            "reported_cost_usd": None
            if entry.reported_cost_usd is None
            else format(entry.reported_cost_usd, "f"),
            "cost_usd": format(_money(entry.cost_usd, "cost_usd"), "f"),
            "cost_basis": entry.cost_basis,
            "status": entry.status,
            "error_kind": entry.error_kind,
            "http_status": entry.http_status,
        }
        encoded = (json.dumps(line, sort_keys=True) + "\n").encode("utf-8")
        with self._locked():
            self._append(encoded)
            if reservation is not None:
                reservations = self._reservations()
                reservations.pop(reservation, None)
                self._save_reservations(reservations)

    # Everything below runs with the lock held.

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = os.open(self._lock_path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield
        finally:
            os.close(handle)

    def _append(self, line: bytes) -> None:
        handle = os.open(self.path, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            size = os.fstat(handle).st_size
            if size and os.pread(handle, 1, size - 1) != b"\n":
                line = b"\n" + line  # keep a half-written line from swallowing this one
            while line:
                line = line[os.write(handle, line) :]
            os.fsync(handle)
        finally:
            os.close(handle)

    def _recorded(self) -> Decimal:
        try:
            content = self.path.read_bytes()
        except FileNotFoundError:
            return Decimal(0)
        total = Decimal(0)
        for number, line in enumerate(content.split(b"\n"), start=1):
            if not line.strip():
                continue
            try:
                total += _money(json.loads(line)["cost_usd"], "cost_usd")
            except (ValueError, TypeError, KeyError, InvalidOperation):
                raise LedgerError(f"line {number} of {self.path.name} is unreadable") from None
        return total

    def _reservations(self) -> dict:
        try:
            content = self._pending_path.read_bytes()
        except FileNotFoundError:
            return {}
        try:
            reservations = json.loads(content)
            self._open_amount(reservations)
        except (ValueError, TypeError, KeyError, AttributeError, InvalidOperation):
            raise LedgerError(f"{self._pending_path.name} is unreadable") from None
        return reservations

    def _save_reservations(self, reservations: dict) -> None:
        _write_atomically(self._pending_path, json.dumps(reservations).encode("utf-8"))

    @staticmethod
    def _open_amount(reservations: dict) -> Decimal:
        return sum((_money(r["amount"], "amount") for r in reservations.values()), Decimal(0))


# --------------------------------------------------------------------------- replay cache


class ReplayCache:
    """One JSON file per request hash. A re-recording moves the older one to ``history/``."""

    def __init__(self, dir: Path):
        self.dir = Path(dir)

    def prepare(self) -> None:
        """Create the directory, so a bad path fails before money is spent."""
        self.dir.mkdir(parents=True, exist_ok=True, mode=0o700)

    def get(self, request_sha256: str) -> dict | None:
        try:
            content = self._path(request_sha256).read_bytes()
        except FileNotFoundError:
            return None
        try:
            entry = json.loads(content)
            valid = entry["request_sha256"] == request_sha256 and "response" in entry
        except (ValueError, TypeError, KeyError):
            valid = False
        if not valid:
            raise ModelCallError("invalid_response", f"cache entry {request_sha256} is damaged")
        return entry

    def put(self, request_sha256: str, *, request: dict, response: dict, latency_ms: int) -> None:
        self.prepare()
        path = self._path(request_sha256)
        if path.exists():
            self._keep_previous(path, request_sha256)
        entry = {
            "request_sha256": request_sha256,
            "recorded_at": _now(),
            "latency_ms": latency_ms,
            "request": request,
            "response": response,
        }
        _write_atomically(path, (json.dumps(entry, indent=2) + "\n").encode("utf-8"))

    def _keep_previous(self, path: Path, request_sha256: str) -> None:
        history = self.dir / "history"
        history.mkdir(exist_ok=True, mode=0o700)
        number = 1
        while True:
            try:
                os.link(path, history / f"{request_sha256}.{number}.json")
                return
            except FileExistsError:
                number += 1

    def _path(self, request_sha256: str) -> Path:
        if not _SHA256_RE.fullmatch(request_sha256):
            raise ValueError("request_sha256 must be 64 hex characters")
        return self.dir / f"{request_sha256}.json"


# --------------------------------------------------------------------------- request


def _data_url(part: ImagePart) -> dict:
    encoded = base64.b64encode(part.data).decode("ascii")
    return {"url": f"data:{part.media_type};base64,{encoded}"}


def _image_by_hash(part: ImagePart) -> dict:
    return {
        "sha256": hashlib.sha256(part.data).hexdigest(),
        "media_type": part.media_type,
        "byte_size": len(part.data),
    }


def build_request_body(
    request: ModelRequest,
    *,
    require_zdr: bool = True,
    image: Callable[[ImagePart], dict] = _data_url,
) -> dict:
    """The chat-completions body. ``image`` decides how image bytes are written."""
    content: list[dict] = []
    for part in request.parts:
        if isinstance(part, TextPart):
            content.append({"type": "text", "text": part.text})
        elif isinstance(part, ImagePart):
            if part.label:
                content.append({"type": "text", "text": part.label})
            content.append({"type": "image_url", "image_url": image(part)})
        else:
            raise TypeError(f"unknown request part: {type(part).__name__}")

    body: dict = {
        "model": request.model,
        "messages": [
            {"role": "system", "content": request.system},
            {"role": "user", "content": content},
        ],
        # ``max_tokens`` rather than ``max_completion_tokens``: far more endpoints declare
        # it, and ``require_parameters`` excludes those that do not declare what is sent.
        "max_tokens": request.max_output_tokens,
    }
    if request.temperature is not None:
        body["temperature"] = request.temperature
    if request.seed is not None:
        body["seed"] = request.seed
    if request.json_schema is not None:
        body["response_format"] = {
            "type": "json_schema",
            "json_schema": {
                "name": request.schema_name,
                "strict": True,
                "schema": request.json_schema,
            },
        }
    body["stream"] = False
    provider = {"allow_fallbacks": False, "require_parameters": True, "data_collection": "deny"}
    if require_zdr:
        provider["zdr"] = True
    body["provider"] = provider
    return body


def _encode_body(body: dict) -> bytes:
    # Key order is kept: the order of properties in a schema can steer a model.
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode(
        "utf-8"
    )


def request_sha256(request: ModelRequest, *, require_zdr: bool = True) -> str:
    """SHA-256 of the exact bytes an ``OpenRouterClient`` would send."""
    body = build_request_body(request, require_zdr=require_zdr)
    return hashlib.sha256(_encode_body(body)).hexdigest()


# --------------------------------------------------------------------------- response


class _Failure(Exception):
    def __init__(self, kind: ModelErrorKind, message: str):
        super().__init__(message)
        self.kind = kind
        self.message = message


def _error_failure(error: object, status: int) -> _Failure:
    """Classify an OpenRouter error object. ``flagged_input`` and raw text are not repeated."""
    error = error if isinstance(error, dict) else {}
    metadata = error.get("metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    error_type = metadata.get("error_type")
    code = error.get("code")
    code = code if isinstance(code, int) else status
    if error_type in ("refusal", "content_policy_violation") or "flagged_input" in metadata:
        kind: ModelErrorKind = "refused"
    elif code in (408, 504) or error_type == "timeout":
        kind = "timeout"
    else:
        kind = "http_error"
    detail = error.get("message")
    detail = f": {detail[:300]}" if isinstance(detail, str) else ""
    label = f", {error_type}" if isinstance(error_type, str) else ""
    return _Failure(kind, f"provider error (HTTP {status}, code {code}{label}){detail}")


def _completion_text(status: int, body: dict | None) -> tuple[str, str | None]:
    """Text and finish reason of a usable response, or raise ``_Failure``."""
    if not 200 <= status < 300:
        raise _error_failure((body or {}).get("error"), status)
    if body is None:
        raise _Failure("invalid_response", "the response body is not a JSON object")
    if body.get("error"):
        raise _error_failure(body["error"], status)
    choices = body.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise _Failure("invalid_response", "the response has no choices")
    choice = choices[0]
    finish = choice.get("finish_reason")
    finish = finish if isinstance(finish, str) else None
    if choice.get("error") or finish == "error":
        raise _error_failure(choice.get("error"), status)
    message = choice.get("message")
    if not isinstance(message, dict):
        raise _Failure("invalid_response", "the response has no message")
    refusal = message.get("refusal")
    if isinstance(refusal, str) and refusal:
        raise _Failure("refused", f"the model refused: {refusal[:200]}")
    if finish == "content_filter":
        raise _Failure("refused", "the response was stopped by a content filter")
    content = message.get("content")
    if isinstance(content, list):
        content = "".join(
            part["text"]
            for part in content
            if isinstance(part, dict)
            and part.get("type") == "text"
            and isinstance(part.get("text"), str)
        )
    if not isinstance(content, str) or not content:
        raise _Failure("invalid_response", f"the response has no text (finish_reason={finish})")
    return content, finish


def _usage(body: dict | None) -> dict:
    usage = (body or {}).get("usage")
    return usage if isinstance(usage, dict) else {}


def _count(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _number(value: object) -> Decimal | None:
    if not isinstance(value, int | float) or isinstance(value, bool):
        return None
    amount = Decimal(str(value))
    return amount if amount.is_finite() else None


def _reported_cost(body: dict | None) -> Decimal | None:
    usage = _usage(body)
    cost = _number(usage.get("cost"))
    if cost is None or cost < 0:
        return None
    if usage.get("is_byok") is True:
        # With a bring-your-own provider key, the inference itself is billed separately.
        details = usage.get("cost_details")
        upstream = (
            _number(details.get("upstream_inference_cost")) if isinstance(details, dict) else None
        )
        if upstream is None or upstream < 0:
            return None
        cost += upstream
    return cost


def _provider_name(body: dict) -> str | None:
    try:
        for endpoint in body["openrouter_metadata"]["endpoints"]["available"]:
            if endpoint.get("selected") and isinstance(endpoint.get("provider"), str):
                return endpoint["provider"]
    except (KeyError, TypeError, AttributeError):
        pass
    provider = body.get("provider")
    return provider if isinstance(provider, str) else None


def _response(body: dict, digest: str, latency_ms: int, *, replayed: bool) -> ModelResponse:
    text, finish = _completion_text(200, body)
    model = body.get("model")
    return ModelResponse(
        text=text,
        finish_reason=finish,
        model_reported=model if isinstance(model, str) else None,
        provider_reported=_provider_name(body),
        prompt_tokens=_count(_usage(body).get("prompt_tokens")),
        completion_tokens=_count(_usage(body).get("completion_tokens")),
        cost_usd=_reported_cost(body),
        latency_ms=latency_ms,
        request_sha256=digest,
        replayed=replayed,
        raw=body,
    )


def _scrub(value, secret: str | None):
    """Remove ``secret`` from every string in a JSON-like value."""
    if not secret:
        return value
    if isinstance(value, str):
        return value.replace(secret, _REDACTED)
    if isinstance(value, list):
        return [_scrub(item, secret) for item in value]
    if isinstance(value, dict):
        return {_scrub(k, secret): _scrub(v, secret) for k, v in value.items()}
    return value


def _json_object(reply: httpx.Response) -> dict | None:
    try:
        body = reply.json()
    except (ValueError, RecursionError):
        return None
    return body if isinstance(body, dict) else None


def _send(
    method: str,
    url: str,
    *,
    headers: dict,
    timeout_s: float,
    transport: httpx.BaseTransport | None,
    content: bytes | None = None,
) -> tuple[httpx.Response | None, _Failure | None, bool]:
    """One request. Returns the reply, or a failure and whether it may have cost money."""
    try:
        with httpx.Client(transport=transport, timeout=timeout_s, follow_redirects=False) as http:
            return http.request(method, url, headers=headers, content=content), None, True
    except httpx.ConnectTimeout:
        return None, _Failure("timeout", "timed out while connecting"), False
    except httpx.TimeoutException:
        return None, _Failure("timeout", f"no response within {timeout_s} seconds"), True
    except httpx.ConnectError:
        return None, _Failure("http_error", "could not connect"), False
    except httpx.HTTPError as error:
        return None, _Failure("http_error", f"transport failure: {type(error).__name__}"), True


# --------------------------------------------------------------------------- clients


@dataclass(frozen=True)
class _Attempt:
    entry: LedgerEntry
    latency_ms: int
    response: ModelResponse | None = None
    error: ModelCallError | None = None


class OpenRouterClient:
    """``ModelClient`` over OpenRouter's chat completions endpoint.

    In ``replay`` mode only the cache is read: no key is needed, nothing is sent
    and the ledger is not touched. A replayed response keeps the cost and latency
    of the recorded call as metadata; ``replayed=True`` says neither happened now.
    """

    def __init__(
        self,
        api_key: str | None,
        ledger: SpendLedger,
        cache: ReplayCache,
        *,
        mode: Literal["live", "replay"],
        prices: Mapping[str, ModelPrice] | None = None,
        transport: httpx.BaseTransport | None = None,
        require_zdr: bool = True,
    ):
        if mode not in ("live", "replay"):
            raise ValueError("mode must be 'live' or 'replay'")
        self.mode = mode
        self._api_key = _checked_key(api_key) if mode == "live" or api_key else None
        self._ledger = ledger
        self._cache = cache
        self._prices = dict(prices or {})
        self._transport = transport
        self._require_zdr = require_zdr

    def complete(self, request: ModelRequest) -> ModelResponse:
        content = _encode_body(build_request_body(request, require_zdr=self._require_zdr))
        digest = hashlib.sha256(content).hexdigest()
        if self.mode == "replay":
            return self._replay(digest)

        self._cache.prepare()
        reservation = self._reserve(request, digest)
        attempt = None
        try:
            attempt = self._attempt(request, content, digest)
        finally:
            if attempt is None:
                # Interrupted, or a defect here. The provider may still charge for it.
                self._ledger.record(
                    self._entry(
                        request,
                        digest,
                        status="error",
                        error_kind="aborted",
                        cost_usd=self._ledger.reserve_per_call,
                        cost_basis="estimated",
                    ),
                    reservation=reservation,
                )
        self._ledger.record(attempt.entry, reservation=reservation)
        if attempt.error is not None:
            raise attempt.error
        self._cache.put(
            digest,
            request=_scrub(
                build_request_body(request, require_zdr=self._require_zdr, image=_image_by_hash),
                self._api_key,
            ),
            response=attempt.response.raw,
            latency_ms=attempt.latency_ms,
        )
        return attempt.response

    def _replay(self, digest: str) -> ModelResponse:
        recorded = self._cache.get(digest)
        if recorded is None:
            raise ModelCallError("replay_miss", f"no recorded response for request {digest}")
        body, latency = recorded["response"], _count(recorded.get("latency_ms"))
        if isinstance(body, dict) and latency is not None:
            try:
                return _response(body, digest, latency, replayed=True)
            except _Failure:
                pass
        raise ModelCallError("invalid_response", f"cache entry {digest} is damaged")

    def _reserve(self, request: ModelRequest, digest: str) -> str:
        try:
            return self._ledger.reserve()
        except ModelCallError as error:
            refusal = error
        except LedgerError as error:
            refusal = ModelCallError("budget_exceeded", f"spend cannot be verified: {error}")
        self._ledger.record(
            self._entry(
                request,
                digest,
                status="blocked",
                error_kind="budget_exceeded",
                cost_usd=Decimal(0),
                cost_basis="not_charged",
            )
        )
        raise refusal

    def _attempt(self, request: ModelRequest, content: bytes, digest: str) -> _Attempt:
        started = time.monotonic()
        reply, failure, may_have_cost = _send(
            "POST",
            CHAT_URL,
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
                "X-OpenRouter-Metadata": "enabled",  # reports which provider served the call
            },
            content=content,
            timeout_s=request.timeout_s,
            transport=self._transport,
        )
        latency_ms = int((time.monotonic() - started) * 1000)

        body, status, response = None, None, None
        if reply is not None:
            status = reply.status_code
            body = _scrub(_json_object(reply), self._api_key)
            try:
                _completion_text(status, body)
                response = _response(body, digest, latency_ms, replayed=False)
            except _Failure as problem:
                failure = _Failure(problem.kind, _scrub(problem.message, self._api_key))
            if failure is not None:
                may_have_cost = status not in _REJECTED_BEFORE_A_MODEL or failure.kind == "refused"

        reported = _reported_cost(body)
        prompt_tokens = _count(_usage(body).get("prompt_tokens"))
        completion_tokens = _count(_usage(body).get("completion_tokens"))
        if reported is not None:
            cost, basis = reported, "reported"
        elif may_have_cost:
            cost = self._estimate(request.model, prompt_tokens, completion_tokens)
            basis = "estimated"
        else:
            cost, basis = Decimal(0), "not_charged"

        entry = self._entry(
            request,
            digest,
            status="ok" if failure is None else "error",
            error_kind=None if failure is None else failure.kind,
            cost_usd=cost,
            cost_basis=basis,
            reported_cost_usd=reported,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            http_status=status,
        )
        error = None
        if failure is not None:
            error = ModelCallError(failure.kind, failure.message, cost_usd=reported)
        return _Attempt(entry, latency_ms, response, error)

    def _estimate(self, model: str, prompt: int | None, completion: int | None) -> Decimal:
        """Never zero: without prices and counts, assume the call used its reservation."""
        price = self._prices.get(model)
        if price is not None and prompt is not None and completion is not None:
            estimate = (
                price.prompt_per_token * prompt
                + price.completion_per_token * completion
                + price.per_request
            )
            if estimate > 0:
                return estimate
        return self._ledger.reserve_per_call

    def _entry(self, request: ModelRequest, digest: str, **fields) -> LedgerEntry:
        return LedgerEntry(
            tag=_scrub(request.tag, self._api_key),
            model=_scrub(request.model, self._api_key),
            request_sha256=digest,
            **fields,
        )


class FakeModelClient:
    """For tests and offline runs. ``handler`` returns text, a JSON-able dict or a response.

    It may raise ``ModelCallError``. Requests are kept in ``requests``.
    """

    def __init__(self, handler: Callable[[ModelRequest], str | dict | ModelResponse]):
        self._handler = handler
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        result = self._handler(request)
        if isinstance(result, ModelResponse):
            return result
        if isinstance(result, dict):
            result = json.dumps(result)
        return ModelResponse(
            text=result,
            finish_reason="stop",
            model_reported=request.model,
            provider_reported="fake",
            prompt_tokens=None,
            completion_tokens=None,
            cost_usd=Decimal(0),
            latency_ms=0,
            request_sha256=request_sha256(request),
            replayed=False,
            raw={"fake": True},
        )


# --------------------------------------------------------------------------- keys


def _checked_key(key: str | None) -> str:
    # An HTTP library quotes an illegal header value in its error, so reject one here.
    if not key or not re.fullmatch(r"[!-~]+", key):
        raise ApiKeyError("the API key is empty or contains spaces or non-printable characters")
    return key


def load_api_key(env_path: Path | None = None) -> str:
    """``OPENROUTER_API_KEY`` from the environment, else from the given ``.env`` file.

    No file is searched for: only the path the caller names is read.
    """
    value = os.environ.get(API_KEY_VARIABLE, "").strip()
    if value:
        return _checked_key(value)
    if env_path is None:
        raise ApiKeyError(f"{API_KEY_VARIABLE} is not set and no env file was given")
    try:
        text = Path(env_path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        text = None
    if text is None:
        raise ApiKeyError("the env file cannot be read")
    pattern = re.compile(rf"\s*(?:export\s+)?{API_KEY_VARIABLE}\s*=(.*)")
    for line in text.splitlines():
        match = pattern.fullmatch(line)
        if match:
            value = _env_value(match.group(1))
    if not value:
        raise ApiKeyError(f"{API_KEY_VARIABLE} is not defined in the env file")
    return _checked_key(value)


def _env_value(raw: str) -> str:
    raw = raw.strip()
    quoted = re.fullmatch(r"""(["'])(.*?)\1\s*(?:#.*)?""", raw)
    if quoted:
        return quoted.group(2)
    return re.split(r"(?:^|\s)#", raw)[0].strip()


def key_status(
    api_key: str, transport: httpx.BaseTransport | None = None, *, timeout_s: float = 30.0
) -> dict:
    """Limit, remaining and usage of a key, in USD. Not a model call and not in the ledger.

    Only the fields listed here are returned, so labels and user, organisation,
    workspace, budget and guardrail identifiers never leave this function.
    """
    key = _checked_key(api_key)
    reply, failure, _ = _send(
        "GET",
        KEY_URL,
        headers={"Authorization": f"Bearer {key}"},
        timeout_s=timeout_s,
        transport=transport,
    )
    if reply is not None:
        body = _scrub(_json_object(reply), key)
        if not 200 <= reply.status_code < 300:
            failure = _error_failure((body or {}).get("error"), reply.status_code)
        elif body is None or not isinstance(body.get("data"), dict):
            failure = _Failure("invalid_response", "the key information response is malformed")
    if failure is not None:
        raise ModelCallError(failure.kind, _scrub(failure.message, key))

    data = body["data"]

    def text(source: dict, name: str) -> str | None:
        value = source.get(name)
        return value if isinstance(value, str) else None

    budget = data.get("effective_budget")
    if isinstance(budget, dict):
        budget = {
            **{n: _number(budget.get(n)) for n in ("limit_usd", "remaining_usd", "spend_usd")},
            **{n: text(budget, n) for n in ("reset_interval", "resets_at", "scope")},
        }
    else:
        budget = None
    return {
        "limit": _number(data.get("limit")),
        "remaining": _number(data.get("limit_remaining")),
        "usage": _number(data.get("usage")),
        "usage_daily": _number(data.get("usage_daily")),
        "usage_weekly": _number(data.get("usage_weekly")),
        "usage_monthly": _number(data.get("usage_monthly")),
        "limit_reset": text(data, "limit_reset"),
        "expires_at": text(data, "expires_at"),
        "effective_budget": budget,
    }
