"""Batch service behind the reviewer web application. No HTTP here.

A batch is a set of uploaded files processed together through the real
pipeline (``process_bytes`` per file in a thread pool, then
``reconcile_batch``). Everything about a batch lives under
``<data_dir>/batches/<batch_id>/``::

    meta.json            file names, arm, model, mode, timings, cost, prompt hashes, status
    store/               originals and page renderings (LocalStore)
    docs/<source_id>/    extraction.json (as returned) and bundles.json (verifier evidence)
    state.json           the ReviewState as canonical JSON
    events.jsonl         append-only log of every review event and batch setting change

Every JSON file is written atomically. Batch, source and representation IDs
that arrive from a request are checked against what the batch holds before
anything touches the file system. Nothing here retries a model call.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import tempfile
import threading
import time
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError

from intake_engine import schema as s
from intake_engine.backends import GenerationSettings
from intake_engine.ingest import DEFAULT_MAX_BYTES, DEFAULT_MAX_PAGES
from intake_engine.llm import (
    ApiKeyError,
    LedgerError,
    OpenRouterClient,
    ReplayCache,
    SpendLedger,
    load_api_key,
)
from intake_engine.pipeline import (
    PIPELINE_VERSION,
    RECONCILE_POLICY_ID,
    PipelineConfig,
    ProcessedDocument,
    process_bytes,
    reconcile_batch,
)
from intake_engine.reconcile import ReconcileConfig, RecordView, build_views, reconcile
from intake_engine.review import apply_event, initial_review_state
from intake_engine.route import POLICY_NEUTRAL
from intake_engine.runtime import ModelClient
from intake_engine.store import LocalStore, StoreError
from intake_engine.verify import RULES_VERSION, BatchPolicy, required_fields
from intake_engine.verify import verify as run_verify

ROOT = Path(__file__).resolve().parent.parent
DEMO_DIR = ROOT / "data" / "synthetic" / "smoke-v1"
DEMO_CONFIG_NAME = "demo_config.json"
DECLARED_CURRENCY_POLICY = "reviewer_declared_batch_currency"
BATCH_ID_RE = re.compile(r"b-\d{8}-\d{6}-[0-9a-f]{6}")
_CURRENCY_RE = re.compile(r"[A-Z]{3}")
_SAFE_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")

ClientKind = Literal["live", "demo", "record"]


class ServiceError(Exception):
    """A request the service refuses. ``status`` is the HTTP status the API should use."""

    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _content_source_ids(batch_id: str, digests: list[str]) -> list[str]:
    """One ID per file from its content hash; a repeated file gets a numbered suffix."""
    seen: dict[str, int] = {}
    ids = []
    for digest in digests:
        short = digest[:12]
        seen[short] = seen.get(short, 0) + 1
        ids.append(f"{batch_id}-{short}" + ("" if seen[short] == 1 else f"-{seen[short]}"))
    return ids


# --------------------------------------------------------------------------- settings


def _optional_float(text: str) -> float | None:
    return None if text.strip().lower() in ("", "none") else float(text)


@dataclass(frozen=True)
class Settings:
    arm: str = "R"
    model: str = "openai/gpt-6.2-sol"
    temperature: float | None = None
    """None: the parameter is not sent."""
    max_output_tokens: int = 6000
    timeout_s: float = 180.0
    data_dir: Path = Path("var")
    ledger: Path = Path("experiments/ledger.jsonl")
    spend_cap_usd: str = "10.00"
    reserve_per_call_usd: str = "0.20"
    workers: int = 4
    env_file: Path = Path(".env")
    demo_documents: Path = DEMO_DIR / "documents"
    # Beside the dataset, not inside it: the dataset directory holds generator output only.
    demo_replay: Path = DEMO_DIR.parent / "smoke-v1-replay"
    max_files: int = 30
    max_file_bytes: int = DEFAULT_MAX_BYTES
    max_batch_bytes: int = 120 * 1024 * 1024
    max_pages: int = DEFAULT_MAX_PAGES
    allowed_hosts: tuple[str, ...] = ("127.0.0.1", "localhost", "[::1]")

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> Settings:
        env = dict(os.environ if env is None else env)
        base = cls()

        def get(name: str, default: object) -> str:
            return env.get(name, str(default) if default is not None else "none")

        return replace(
            base,
            arm=get("INTAKE_ARM", base.arm).strip(),
            model=get("INTAKE_MODEL", base.model).strip(),
            temperature=_optional_float(get("INTAKE_TEMPERATURE", "none")),
            max_output_tokens=int(get("INTAKE_MAX_OUTPUT_TOKENS", base.max_output_tokens)),
            timeout_s=float(get("INTAKE_TIMEOUT_S", base.timeout_s)),
            data_dir=Path(get("INTAKE_DATA_DIR", base.data_dir)),
            ledger=Path(get("INTAKE_LEDGER", base.ledger)),
            spend_cap_usd=get("INTAKE_SPEND_CAP_USD", base.spend_cap_usd).strip(),
            reserve_per_call_usd=get(
                "INTAKE_RESERVE_PER_CALL_USD", base.reserve_per_call_usd
            ).strip(),
            workers=max(1, int(get("INTAKE_WORKERS", base.workers))),
            env_file=Path(get("INTAKE_ENV_FILE", base.env_file)),
        )

    def generation(self) -> GenerationSettings:
        return GenerationSettings(
            temperature=self.temperature,
            max_output_tokens=self.max_output_tokens,
            timeout_s=self.timeout_s,
        )

    def ledger_handle(self) -> SpendLedger:
        return SpendLedger(
            self.ledger, self.spend_cap_usd, reserve_per_call=self.reserve_per_call_usd
        )


ClientFactory = Callable[[ClientKind, Settings], ModelClient]

LOCAL_STAGE_LOCK = threading.Lock()
"""Serialises the local stages of ``process_bytes`` (ingest, PDF text and coordinates,
OCR, verification) across threads. ``evidence.py`` opens PDFium documents without
the lock ``ingest.py`` takes, and PDFium is not thread-safe: two documents processed
at once crashed the process (heap corruption inside FPDF_RenderPageBitmap). The lock
is released for the duration of each model call, so calls still run concurrently."""


class _ConcurrentCallClient:
    """Wraps a client so the model call runs outside ``LOCAL_STAGE_LOCK``."""

    def __init__(self, inner: ModelClient):
        self._inner = inner

    def complete(self, request):
        LOCAL_STAGE_LOCK.release()
        try:
            return self._inner.complete(request)
        finally:
            LOCAL_STAGE_LOCK.acquire()


def default_client_factory(kind: ClientKind, settings: Settings) -> ModelClient:
    """OpenRouter for live and recording runs; the replay cache alone for the demo.

    Raises ``ApiKeyError`` (with no key material) when a live run has no key.
    """
    ledger = settings.ledger_handle()
    if kind == "demo":
        return OpenRouterClient(None, ledger, ReplayCache(settings.demo_replay), mode="replay")
    key = load_api_key(settings.env_file)
    cache_dir = settings.demo_replay if kind == "record" else settings.data_dir / "cache"
    return OpenRouterClient(key, ledger, ReplayCache(cache_dir), mode="live")


def live_key_present(settings: Settings) -> bool:
    try:
        load_api_key(settings.env_file)
    except ApiKeyError:
        return False
    return True


# --------------------------------------------------------------------------- files


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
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


def _write_json(path: Path, payload: Any) -> None:
    text = json.dumps(payload, indent=1, ensure_ascii=False, default=str, allow_nan=False)
    atomic_write(path, (text + "\n").encode("utf-8"))


def _append_line(path: Path, payload: Any) -> None:
    line = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(path, "a", encoding="utf-8") as stream:
        stream.write(line)
        stream.flush()
        os.fsync(stream.fileno())


def safe_filename(name: str | None) -> str:
    """A display name only: last path component, no control characters, bounded length."""
    base = re.split(r"[\\/]", name or "")[-1]
    base = "".join(c for c in base if not unicodedata.category(c).startswith("C")).strip()
    if base in ("", ".", ".."):
        return "unnamed"
    if len(base) > 128:
        suffix = Path(base).suffix[:16]
        base = base[: 128 - len(suffix)] + suffix
    return base


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _new_batch_id(now: datetime) -> str:
    return f"b-{now.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}"


def _event_id() -> str:
    return f"ev-{secrets.token_hex(8)}"


# --------------------------------------------------------------------------- upload model


@dataclass
class Upload:
    """One file as received. ``data`` is None when the file was over the size limit."""

    filename: str
    data: bytes | None
    byte_size: int
    sha256: str


def read_upload(filename: str | None, chunks: Iterable[bytes], max_bytes: int) -> Upload:
    """Hash every byte, keep at most ``max_bytes``."""
    digest = hashlib.sha256()
    kept = bytearray()
    size = 0
    over = False
    for chunk in chunks:
        digest.update(chunk)
        size += len(chunk)
        if not over:
            if size > max_bytes:
                over = True
                kept = bytearray()
            else:
                kept.extend(chunk)
    return Upload(safe_filename(filename), None if over else bytes(kept), size, digest.hexdigest())


# --------------------------------------------------------------------------- failures


def failure_document(
    *,
    source_id: str,
    run_id: str,
    filename: str,
    sha256: str,
    arm: str,
    mode: Literal["live", "replay"],
    now: datetime,
    code: str,
    message: str,
) -> ProcessedDocument:
    """A source that could not be processed. It stays in the batch with a typed error."""
    extraction = s.ExtractionResult(
        source_id=source_id,
        content_sha256=sha256,
        run=s.RunMeta(
            run_id=run_id,
            extractor_id="service",
            extractor_version=PIPELINE_VERSION,
            arm=arm,
            mode=mode,
            replay_of=f"service-{run_id}" if mode == "replay" else None,
            started_at=now,
            duration_ms=0,
        ),
        document_type="unknown",
        records=[],
        records_complete="unknown",
        errors=[s.ExtractionError(code=code, message=message[:500])],
    )
    verified = run_verify(extraction, [], rules_version=RULES_VERSION)
    return ProcessedDocument(source_id, filename, arm, None, [], extraction, verified, {})


def describe_error(extraction: s.ExtractionResult) -> dict | None:
    """The first typed error, with a plain kind the UI can explain."""
    if not extraction.errors:
        return None
    error = extraction.errors[0]
    message = error.message
    kind = message.split(":", 1)[0].strip() if ":" in message else error.code
    if not re.fullmatch(r"[a-z_]{2,40}", kind):
        kind = error.code
    return {"code": error.code, "kind": kind, "message": message}


# --------------------------------------------------------------------------- service


@dataclass
class _Live:
    """In-memory lock per batch."""

    lock: threading.RLock = field(default_factory=threading.RLock)


class BatchService:
    def __init__(
        self,
        settings: Settings,
        client_factory: ClientFactory = default_client_factory,
        clock: Callable[[], datetime] = _now,
    ):
        self.settings = settings
        self.client_factory = client_factory
        self.injected_client = client_factory is not default_client_factory
        self.clock = clock
        self.root = Path(settings.data_dir) / "batches"
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._registry_lock = threading.Lock()
        self._live: dict[str, _Live] = {}
        self._threads: dict[str, threading.Thread] = {}
        self._recover()

    # ------------------------------------------------------------------ paths and locks

    def _dir(self, batch_id: str) -> Path:
        if not isinstance(batch_id, str) or not BATCH_ID_RE.fullmatch(batch_id):
            raise ServiceError("unknown_batch", "No batch with this ID.", 404)
        path = (self.root / batch_id).resolve()
        if path.parent != self.root.resolve() or not (path / "meta.json").is_file():
            raise ServiceError("unknown_batch", "No batch with this ID.", 404)
        return path

    def _lock(self, batch_id: str) -> threading.RLock:
        with self._registry_lock:
            return self._live.setdefault(batch_id, _Live()).lock

    def store(self, batch_id: str) -> LocalStore:
        return LocalStore(self._dir(batch_id) / "store")

    def meta(self, batch_id: str) -> dict:
        return json.loads((self._dir(batch_id) / "meta.json").read_text(encoding="utf-8"))

    def _save_meta(self, batch_id: str, meta: dict) -> None:
        _write_json(self.root / batch_id / "meta.json", meta)

    def _update_meta(self, batch_id: str, change: Callable[[dict], None]) -> dict:
        with self._lock(batch_id):
            meta = self.meta(batch_id)
            change(meta)
            self._save_meta(batch_id, meta)
            return meta

    def state(self, batch_id: str) -> s.ReviewState | None:
        path = self._dir(batch_id) / "state.json"
        if not path.is_file():
            return None
        return s.ReviewState.model_validate_json(path.read_bytes())

    def _save_state(self, batch_id: str, state: s.ReviewState) -> None:
        atomic_write(self.root / batch_id / "state.json", s.canonical_json(state))

    def _doc_dir(self, batch_id: str, source_id: str) -> Path:
        meta = self.meta(batch_id)
        known = {d["source_id"] for d in meta["documents"]}
        if source_id not in known or not _SAFE_ID_RE.fullmatch(source_id):
            raise ServiceError("unknown_source", "No source with this ID in the batch.", 404)
        return self._dir(batch_id) / "docs" / source_id

    def bundles(self, batch_id: str, source_id: str) -> list[s.EvidenceBundle]:
        path = self._doc_dir(batch_id, source_id) / "bundles.json"
        if not path.is_file():
            return []
        return [
            s.EvidenceBundle.model_validate(b) for b in json.loads(path.read_text(encoding="utf-8"))
        ]

    def source(self, batch_id: str, source_id: str) -> s.SourceDocument | None:
        self._doc_dir(batch_id, source_id)
        try:
            return self.store(batch_id).get_source(source_id)
        except StoreError:
            return None

    def _recover(self) -> None:
        """Batches cut off by a restart are marked interrupted. Nothing is re-run."""
        for meta_path in sorted(self.root.glob("b-*/meta.json")):
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if meta.get("status") in ("queued", "processing"):
                meta["status"] = "interrupted"
                meta["status_detail"] = (
                    "The server stopped while this batch was being processed. Nothing was "
                    "retried automatically; upload the files again to process them."
                )
                for doc in meta.get("documents", []):
                    if doc.get("status") in ("queued", "processing"):
                        doc["status"] = "interrupted"
                _write_json(meta_path, meta)

    # ------------------------------------------------------------------ listing

    def list_batches(self) -> list[dict]:
        out = []
        for meta_path in self.root.glob("b-*/meta.json"):
            if not BATCH_ID_RE.fullmatch(meta_path.parent.name):
                continue
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            out.append(
                {
                    key: meta.get(key)
                    for key in (
                        "batch_id",
                        "name",
                        "created_at",
                        "mode",
                        "synthetic_demo",
                        "arm",
                        "model",
                        "status",
                        "cost_usd",
                        "declared_currency",
                    )
                }
                | {
                    "document_count": len(meta.get("documents", [])),
                    "failed_count": sum(
                        1 for d in meta.get("documents", []) if d.get("status") == "failed"
                    ),
                    "event_count": meta.get("event_count", 0),
                }
            )
        return sorted(out, key=lambda m: m.get("created_at") or "", reverse=True)

    def spend(self) -> dict:
        ledger = self.settings.ledger_handle()
        try:
            total = ledger.total_usd()
            pending = ledger.pending_usd()
            readable = True
        except (LedgerError, OSError):
            total = pending = None
            readable = False
        return {
            "total_usd": None if total is None else format(total, "f"),
            "pending_usd": None if pending is None else format(pending, "f"),
            "cap_usd": format(ledger.cap_usd, "f"),
            "readable": readable,
        }

    def demo_config(self) -> dict | None:
        path = Path(self.settings.demo_replay) / DEMO_CONFIG_NAME
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def demo_files(self) -> list[Path]:
        folder = Path(self.settings.demo_documents)
        if not folder.is_dir():
            return []
        return sorted(p for p in folder.iterdir() if p.is_file() and not p.name.startswith("."))

    def demo_recordings(self) -> int:
        folder = Path(self.settings.demo_replay)
        if not folder.is_dir():
            return 0
        return sum(1 for p in folder.glob("*.json") if re.fullmatch(r"[0-9a-f]{64}", p.stem))

    # ------------------------------------------------------------------ creating batches

    def create_batch(
        self,
        uploads: Sequence[Upload],
        *,
        kind: ClientKind = "live",
        name: str | None = None,
        currency: str | None = None,
        declared_by: str | None = None,
        background: bool = True,
    ) -> str:
        """Start processing a batch. Returns its ID at once unless ``background`` is False."""
        if not uploads:
            raise ServiceError("no_files", "Choose at least one file to process.")
        if len(uploads) > self.settings.max_files:
            raise ServiceError(
                "too_many_files", f"A batch holds at most {self.settings.max_files} files."
            )
        if sum(u.byte_size for u in uploads) > self.settings.max_batch_bytes:
            raise ServiceError(
                "batch_too_large",
                f"The files together exceed {self.settings.max_batch_bytes // (1024 * 1024)} MB.",
                413,
            )
        currency = self._checked_currency(currency)
        if currency is not None and not (declared_by or "").strip():
            raise ServiceError("missing_reviewer", "Give your name when declaring a currency.")
        generation, model, arm = self.settings.generation(), self.settings.model, self.settings.arm
        if kind == "demo":
            recorded = self.demo_config() or {}
            model = recorded.get("model", model)
            arm = recorded.get("arm", arm)
            generation = GenerationSettings(
                temperature=recorded.get("temperature", generation.temperature),
                max_output_tokens=int(
                    recorded.get("max_output_tokens", generation.max_output_tokens)
                ),
                seed=recorded.get("seed", generation.seed),
                timeout_s=float(recorded.get("timeout_s", generation.timeout_s)),
            )
        try:
            client = self.client_factory(kind, self.settings)
        except ApiKeyError:
            raise ServiceError(
                "no_api_key",
                "Live processing is unavailable: no OpenRouter API key is configured "
                "(OPENROUTER_API_KEY in the environment or the .env file). The synthetic "
                "demonstration still works.",
                409,
            ) from None

        now = self.clock()
        batch_id = _new_batch_id(now)
        while (self.root / batch_id).exists():
            batch_id = _new_batch_id(now)
        mode: Literal["live", "replay"] = "replay" if kind == "demo" else "live"
        documents = []
        # Source IDs come from file content, so the same files in another order
        # get the same record, link and worksheet IDs within a batch.
        source_ids = _content_source_ids(batch_id, [upload.sha256 for upload in uploads])
        for upload, source_id in zip(uploads, source_ids, strict=True):
            documents.append(
                {
                    "source_id": source_id,
                    "run_id": f"{source_id}-run",
                    "filename": upload.filename,
                    "byte_size": upload.byte_size,
                    "sha256": upload.sha256,
                    "status": "queued",
                    "error": None,
                    "timings_ms": {},
                    "records": None,
                    "cost_usd": None,
                    "prompt_sha256": None,
                    "request_sha256": None,
                }
            )
        declared = None
        if currency is not None:
            declared = {
                "code": currency,
                "declared_by": declared_by.strip()[:80],
                "declared_at": _iso(now),
                "policy_id": DECLARED_CURRENCY_POLICY,
            }
        meta = {
            "batch_id": batch_id,
            "name": (name or "").strip()[:120]
            or ("Synthetic demonstration" if kind == "demo" else f"Batch {now:%Y-%m-%d %H:%M}"),
            "created_at": _iso(now),
            "mode": mode,
            "kind": kind,
            "synthetic_demo": kind in ("demo", "record"),
            "client": "injected" if self.injected_client else "openrouter",
            "arm": arm,
            "model": model,
            "generation": {
                "temperature": generation.temperature,
                "max_output_tokens": generation.max_output_tokens,
                "seed": generation.seed,
                "timeout_s": generation.timeout_s,
            },
            "pipeline_version": PIPELINE_VERSION,
            "rules_version": RULES_VERSION,
            "reconcile_policy": RECONCILE_POLICY_ID,
            "routing_policy": POLICY_NEUTRAL,
            "status": "queued",
            "status_detail": None,
            "documents": documents,
            "timings": {"started_at": _iso(now), "finished_at": None, "duration_ms": None},
            "cost_usd": None,
            "prompt_sha256": [],
            "declared_currency": declared,
            "event_count": 0,
        }
        batch_dir = self.root / batch_id
        batch_dir.mkdir(mode=0o700)
        self._save_meta(batch_id, meta)
        config = PipelineConfig(
            arm=arm,
            model=model,
            settings=generation,
            mode=mode,
            batch_policy=self._policy(currency, [d["source_id"] for d in documents]),
        )
        job = (batch_id, list(uploads), client, config, now)
        if background:
            thread = threading.Thread(
                target=self._run, args=job, name=f"batch-{batch_id}", daemon=True
            )
            self._threads[batch_id] = thread
            thread.start()
        else:
            self._run(*job)
        return batch_id

    def wait(self, batch_id: str, timeout: float | None = None) -> None:
        thread = self._threads.get(batch_id)
        if thread is not None:
            thread.join(timeout)

    @staticmethod
    def _checked_currency(currency: str | None) -> str | None:
        if currency is None or not currency.strip():
            return None
        code = currency.strip().upper()
        if not _CURRENCY_RE.fullmatch(code):
            raise ServiceError("invalid_currency", "A currency is a three-letter ISO code.")
        return code

    @staticmethod
    def _policy(currency: str | None, source_ids: Iterable[str]) -> BatchPolicy | None:
        if currency is None:
            return None
        return BatchPolicy(
            policy_id=DECLARED_CURRENCY_POLICY,
            currency=currency,
            source_ids=frozenset(source_ids),
        )

    def _set_doc(self, batch_id: str, source_id: str, **values: Any) -> None:
        def change(meta: dict) -> None:
            for doc in meta["documents"]:
                if doc["source_id"] == source_id:
                    doc.update(values)

        self._update_meta(batch_id, change)

    def _run(
        self,
        batch_id: str,
        uploads: list[Upload],
        client: ModelClient,
        config: PipelineConfig,
        now: datetime,
    ) -> None:
        started = time.perf_counter()
        self._update_meta(batch_id, lambda m: m.update(status="processing"))
        meta = self.meta(batch_id)
        store = LocalStore(self.root / batch_id / "store")

        def one(pair: tuple[dict, Upload]) -> ProcessedDocument:
            doc, upload = pair
            self._set_doc(batch_id, doc["source_id"], status="processing")
            document = self._process_one(doc, upload, store, client, config, now)
            self._persist_document(batch_id, doc, document)
            return document

        try:
            pairs = list(zip(meta["documents"], uploads, strict=True))
            with ThreadPoolExecutor(max_workers=self.settings.workers) as pool:
                documents = list(pool.map(one, pairs))
            processed = reconcile_batch(
                documents,
                routing_policy_id=POLICY_NEUTRAL,
                reconcile_config=ReconcileConfig(batch_id=batch_id),
            )
            with self._lock(batch_id):
                self._save_state(batch_id, processed.review)
        except Exception as error:  # noqa: BLE001 - the batch must record why it stopped
            detail = f"{type(error).__name__}: {str(error)[:300]}"
            self._update_meta(batch_id, lambda m: m.update(status="failed", status_detail=detail))
            return
        elapsed = int((time.perf_counter() - started) * 1000)

        def finish(m: dict) -> None:
            costs = [Decimal(d["cost_usd"]) for d in m["documents"] if d.get("cost_usd")]
            m["cost_usd"] = format(sum(costs, Decimal(0)), "f") if costs else None
            m["prompt_sha256"] = sorted(
                {d["prompt_sha256"] for d in m["documents"] if d.get("prompt_sha256")}
            )
            m["timings"]["finished_at"] = _iso(self.clock())
            m["timings"]["duration_ms"] = elapsed
            m["status"] = "ready"

        self._update_meta(batch_id, finish)

    def _process_one(
        self,
        doc: dict,
        upload: Upload,
        store: LocalStore,
        client: ModelClient,
        config: PipelineConfig,
        now: datetime,
    ) -> ProcessedDocument:
        common = {
            "source_id": doc["source_id"],
            "run_id": doc["run_id"],
            "filename": upload.filename,
            "sha256": upload.sha256,
            "arm": config.arm,
            "mode": config.mode,
            "now": now,
        }
        if upload.data is None:
            return failure_document(
                **common,
                code="invalid_input",
                message=(
                    f"too_large: the file exceeds the limit of {self.settings.max_file_bytes} "
                    "bytes and was not read"
                ),
            )
        try:
            with LOCAL_STAGE_LOCK:
                return process_bytes(
                    upload.data,
                    filename=upload.filename,
                    source_id=doc["source_id"],
                    run_id=doc["run_id"],
                    now=now,
                    store=store,
                    client=_ConcurrentCallClient(client),
                    config=config,
                )
        except Exception as error:  # noqa: BLE001 - one bad file must not stop the batch
            return failure_document(
                **common,
                code="other",
                message=f"processing_failed: {type(error).__name__}: {str(error)[:300]}",
            )

    def _persist_document(self, batch_id: str, doc: dict, document: ProcessedDocument) -> None:
        folder = self.root / batch_id / "docs" / doc["source_id"]
        atomic_write(folder / "extraction.json", s.canonical_json(document.extraction))
        _write_json(folder / "bundles.json", [b.model_dump(mode="json") for b in document.bundles])
        extraction = document.extraction
        usage = extraction.run.usage
        request = next(
            (
                d.split("=", 1)[1]
                for d in extraction.diagnostics
                if d.startswith("model_request_sha256=")
            ),
            None,
        )
        self._set_doc(
            batch_id,
            doc["source_id"],
            status="failed" if extraction.errors else "done",
            error=describe_error(extraction),
            timings_ms=dict(document.timings_ms),
            records=len(extraction.records),
            cost_usd=format(usage.cost, "f") if usage and usage.cost is not None else None,
            prompt_sha256=extraction.run.prompt_sha256,
            request_sha256=request,
            replayed="response_replayed=true" in extraction.diagnostics,
            document_type=extraction.document_type,
            page_count=document.source.page_count if document.source else None,
            media_type=document.source.media_type if document.source else None,
        )

    # ------------------------------------------------------------------ settings

    def settings_view(self, batch_id: str) -> dict:
        meta = self.meta(batch_id)
        state = self.state(batch_id)
        locked, reason = self._currency_lock(meta, state)
        return {
            "declared_currency": meta.get("declared_currency"),
            "locked": locked,
            "lock_reason": reason,
        }

    @staticmethod
    def _currency_lock(meta: dict, state: s.ReviewState | None) -> tuple[bool, str | None]:
        if meta.get("status") != "ready" or state is None:
            return True, "The batch has not finished processing."
        if state.applied_events:
            count = len(state.applied_events)
            return True, (
                f"{count} review event{'s have' if count != 1 else ' has'} been applied. "
                "Re-verifying now would silently invalidate those decisions, so the batch "
                "currency can only be changed before the first review action."
            )
        return False, None

    def set_currency(self, batch_id: str, currency: str | None, declared_by: str) -> dict:
        code = self._checked_currency(currency)
        if not (declared_by or "").strip():
            raise ServiceError("missing_reviewer", "Give your name with the declaration.")
        with self._lock(batch_id):
            meta = self.meta(batch_id)
            state = self.state(batch_id)
            locked, reason = self._currency_lock(meta, state)
            if locked:
                raise ServiceError("settings_locked", reason or "Locked.", 409)
            source_ids = [d.extraction.source_id for d in state.documents]
            policy = self._policy(code, source_ids)
            verified = [
                run_verify(
                    d.extraction,
                    self.bundles(batch_id, d.extraction.source_id),
                    rules_version=RULES_VERSION,
                    batch_policy=policy,
                )
                for d in state.documents
            ]
            result = reconcile(
                verified,
                policy_id=RECONCILE_POLICY_ID,
                routing_policy_id=POLICY_NEUTRAL,
                config=ReconcileConfig(batch_id=batch_id),
            )
            fresh = initial_review_state(verified, result)
            fresh = s.ReviewState(**{**dict(fresh), "rejected_events": state.rejected_events})
            self._save_state(batch_id, fresh)
            now = self.clock()
            previous = meta.get("declared_currency")
            meta["declared_currency"] = (
                None
                if code is None
                else {
                    "code": code,
                    "declared_by": declared_by.strip()[:80],
                    "declared_at": _iso(now),
                    "policy_id": DECLARED_CURRENCY_POLICY,
                }
            )
            self._save_meta(batch_id, meta)
            _append_line(
                self.root / batch_id / "events.jsonl",
                {
                    "kind": "batch_setting",
                    "setting": "declared_currency",
                    "at": _iso(now),
                    "actor": declared_by.strip()[:80],
                    "before": previous.get("code") if previous else None,
                    "after": code,
                    "effect": "re-verified and re-reconciled from stored extractions; "
                    "no model call",
                },
            )
        return self.settings_view(batch_id)

    # ------------------------------------------------------------------ review events

    def apply(self, batch_id: str, event: s.ReviewEvent) -> dict:
        with self._lock(batch_id):
            state = self.state(batch_id)
            meta = self.meta(batch_id)
            if state is None or meta.get("status") != "ready":
                raise ServiceError("not_ready", "The batch has not finished processing.", 409)
            new = apply_event(state, event, config=ReconcileConfig(batch_id=batch_id))
            rejected = next((r for r in new.rejected_events[len(state.rejected_events) :]), None)
            self._save_state(batch_id, new)
            outcome = {
                "kind": "review_event",
                "outcome": "rejected" if rejected else "applied",
                "reason_code": rejected.reason_code if rejected else None,
                "detail": rejected.detail if rejected else None,
                "event": event.model_dump(mode="json"),
            }
            _append_line(self.root / batch_id / "events.jsonl", outcome)
            meta["event_count"] = len(new.applied_events)
            self._save_meta(batch_id, meta)
        return {k: outcome[k] for k in ("outcome", "reason_code", "detail")} | {
            "event_id": event.event_id
        }

    def build_event(self, batch_id: str, payload: dict) -> s.ReviewEvent:
        """A contract event from a request body. The server sets ID, time and policy version."""
        state = self.state(batch_id)
        if state is None:
            raise ServiceError("not_ready", "The batch has not finished processing.", 409)
        actor = str(payload.get("actor") or "").strip()
        reason = str(payload.get("reason") or "").strip()
        if not actor:
            raise ServiceError("missing_reviewer", "Give your name as the reviewer.")
        if len(actor) > 80 or len(reason) > 2000:
            raise ServiceError("too_long", "Reviewer name or reason is too long.")
        base = {
            "event_id": _event_id(),
            "actor": actor,
            "at": self.clock(),
            "policy_version": state.reconciliation.policy_version,
            "reason": reason or None,
        }
        kind = payload.get("type")
        try:
            if kind == "correction":
                mark = payload.get("mark", "value")
                if mark not in ("value", "unreadable", "absent"):
                    raise ServiceError("invalid", "mark must be value, unreadable or absent.")
                if not reason:
                    raise ServiceError("missing_reason", "Give a reason for the correction.")
                new_value = payload.get("new_value")
                if mark != "value":
                    # Contract v0.1 has no field for the kind of blank; the reviewer's
                    # choice is kept at the start of the reason so history can show it.
                    new_value = None
                    base["reason"] = f"[marked {mark}] {reason}"
                elif new_value is None or not str(new_value).strip():
                    raise ServiceError("missing_value", "Give the new value, or mark the field.")
                return s.CorrectionEvent(
                    **base,
                    record=s.RecordRef.model_validate(payload.get("record")),
                    field=payload.get("field"),
                    expected_revision=payload.get("expected_revision"),
                    old_value=payload.get("old_value"),
                    new_value=None if new_value is None else str(new_value).strip(),
                )
            if kind == "approval":
                return s.ApprovalEvent(
                    **base,
                    entry_id=payload.get("entry_id"),
                    action=payload.get("action"),
                    expected_revisions=payload.get("expected_revisions"),
                )
            if kind == "link_decision":
                return s.LinkDecisionEvent(
                    **base,
                    link_id=payload.get("link_id"),
                    decision=payload.get("decision"),
                    expected_revisions=payload.get("expected_revisions"),
                )
        except ValidationError as error:
            first = error.errors()[0]
            where = ".".join(str(p) for p in first.get("loc", ()))
            raise ServiceError("invalid_event", f"Invalid event: {where} {first['msg']}") from None
        raise ServiceError("invalid_event", "Unknown event type.")

    def event_log(self, batch_id: str) -> list[dict]:
        path = self._dir(batch_id) / "events.jsonl"
        if not path.is_file():
            return []
        lines = []
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                lines.append(json.loads(line))
            except ValueError:
                lines.append({"kind": "unreadable_line"})
        return lines

    # ------------------------------------------------------------------ status and state

    def status(self, batch_id: str) -> dict:
        meta = self.meta(batch_id)
        return {
            "batch_id": batch_id,
            "status": meta["status"],
            "status_detail": meta.get("status_detail"),
            "documents": [
                {
                    k: d.get(k)
                    for k in (
                        "source_id",
                        "filename",
                        "status",
                        "error",
                        "records",
                        "timings_ms",
                        "byte_size",
                    )
                }
                for d in meta["documents"]
            ],
        }

    def state_view(self, batch_id: str) -> dict:
        """One JSON document the reviewer UI renders from."""
        meta = self.meta(batch_id)
        state = self.state(batch_id)
        locked, reason = self._currency_lock(meta, state)
        view: dict[str, Any] = {
            "batch": meta,
            "settings": {
                "declared_currency": meta.get("declared_currency"),
                "locked": locked,
                "lock_reason": reason,
            },
            "documents": [],
            "worksheet": [],
            "links": [],
            "batch_flags": [],
            "recordless_sources": [],
            "history": {"applied": [], "rejected": [], "settings": []},
            "revisions": {},
            # Both must hold: the state is written just before the batch is marked
            # ready, and review actions are refused until it is.
            "ready": state is not None and meta.get("status") == "ready",
        }
        by_source = {}
        if state is not None:
            by_source = {d.extraction.source_id: d for d in state.documents}
        record_views: dict[str, RecordView] = {}
        if state is not None:
            record_views = {
                v.ref.key: v for v in build_views(state.documents, state.applied_events)
            }
        filenames = {d["source_id"]: d["filename"] for d in meta["documents"]}
        revisions = {r.record.key: r.revision for r in state.revisions} if state else {}
        entry_of: dict[str, s.ReviewEntry] = {}
        if state is not None:
            for entry in state.reconciliation.entries:
                for ref in entry.source_records:
                    entry_of[ref.key] = entry
        corrections = _corrections_by_path(state)

        for doc in meta["documents"]:
            sid = doc["source_id"]
            verified = by_source.get(sid)
            source = self.source(batch_id, sid)
            bundles = self.bundles(batch_id, sid)
            view["documents"].append(
                _document_view(
                    doc,
                    source,
                    bundles,
                    verified,
                    [v for v in record_views.values() if v.ref.source_id == sid],
                    revisions,
                    entry_of,
                    corrections,
                )
            )
        if state is None:
            return view

        summaries = {key: _record_summary(v, filenames) for key, v in record_views.items()}
        links = {link.link_id: link for link in state.reconciliation.links}
        for entry in state.reconciliation.entries:
            open_links = [
                links[i] for i in entry.link_ids if links[i].status in ("proposed", "ambiguous")
            ]
            view["worksheet"].append(
                entry.model_dump(mode="json")
                | {
                    "members": [summaries.get(r.key) for r in entry.source_records],
                    "revisions": [
                        {"record": r.model_dump(mode="json"), "revision": revisions.get(r.key, 0)}
                        for r in entry.source_records
                    ],
                    "possible_double_counting": bool(open_links),
                    "open_link_ids": [link.link_id for link in open_links],
                }
            )
        for link in state.reconciliation.links:
            view["links"].append(
                link.model_dump(mode="json")
                | {
                    "a_summary": summaries.get(link.a.key),
                    "b_summary": summaries.get(link.b.key),
                    "competing_summaries": [summaries.get(c.record.key) for c in link.competing],
                    "expected_revisions": [
                        {"record": r.model_dump(mode="json"), "revision": revisions.get(r.key, 0)}
                        for r in (link.a, link.b)
                    ],
                    "decisions": [
                        e.model_dump(mode="json")
                        for e in state.applied_events
                        if isinstance(e, s.LinkDecisionEvent) and e.link_id == link.link_id
                    ],
                }
            )
        view["batch_flags"] = [f.model_dump(mode="json") for f in state.reconciliation.flags]
        view["recordless_sources"] = [
            r.model_dump(mode="json") | {"filename": filenames.get(r.source_id)}
            for r in state.reconciliation.recordless_sources
        ]
        view["history"]["applied"] = [
            _history_item(e, state, summaries) for e in state.applied_events
        ]
        view["history"]["rejected"] = [
            _history_item(r.event, state, summaries)
            | {"reason_code": r.reason_code, "detail": r.detail}
            for r in state.rejected_events
        ]
        view["history"]["settings"] = [
            e for e in self.event_log(batch_id) if e.get("kind") == "batch_setting"
        ]
        view["revisions"] = revisions
        return view

    def export(self, batch_id: str) -> s.ReviewState:
        state = self.state(batch_id)
        if state is None:
            raise ServiceError("not_ready", "The batch has not finished processing.", 409)
        return state

    # ------------------------------------------------------------------ source content

    def representation(self, batch_id: str, source_id: str, rep_id: str) -> tuple[bytes, str]:
        source = self.source(batch_id, source_id)
        if source is None or not _SAFE_ID_RE.fullmatch(rep_id or ""):
            raise ServiceError("not_found", "No such page image.", 404)
        rep = next((r for r in source.representations if r.representation_id == rep_id), None)
        if rep is None or rep.kind != "image":
            raise ServiceError("not_found", "No such page image.", 404)
        data = self.store(batch_id).read(source_id, rep_id)
        if rep.origin == "original":
            media = source.media_type
        else:
            media = "image/png"
        if media not in ("image/png", "image/jpeg", "image/webp", "image/tiff"):
            media = "application/octet-stream"
        return data, media

    def source_text(self, batch_id: str, source_id: str) -> dict:
        source = self.source(batch_id, source_id)
        if source is None:
            raise ServiceError("not_found", "This source has no stored text.", 404)
        store = self.store(batch_id)
        pages = []
        for rep in source.representations:
            if rep.kind != "text":
                continue
            raw = store.read(source_id, rep.representation_id)
            pages.append(
                {
                    "page": rep.page,
                    "representation_id": rep.representation_id,
                    "origin": rep.origin,
                    "text": raw.decode("utf-8", errors="replace"),
                }
            )
        email = source.email.model_dump(mode="json") if source.email else None
        return {"source_id": source_id, "pages": pages, "email": email}


# --------------------------------------------------------------------------- view helpers

_CHILD_ID = {
    "line_items": "line_id",
    "adjustments": "adjustment_id",
    "additional_amounts": "amount_id",
}


def _corrections_by_path(state: s.ReviewState | None) -> dict[tuple[str, str], list[dict]]:
    out: dict[tuple[str, str], list[dict]] = {}
    if state is None:
        return out
    for event in state.applied_events:
        if isinstance(event, s.CorrectionEvent):
            out.setdefault((event.record.key, event.field), []).append(
                event.model_dump(mode="json")
            )
    return out


def _assumptions_for(
    document: s.VerifiedDocument, record_id: str, path: str, name: str
) -> list[dict]:
    found = []
    for item in document.assumptions:
        if path in item.fields or (
            not item.fields and record_id in item.record_ids and item.kind == name
        ):
            found.append(item.model_dump(mode="json"))
    return found


def _field_row(
    *,
    path: str,
    name: str,
    observation: s.Observation[Any],
    document: s.VerifiedDocument,
    record_id: str | None,
    current: tuple[str | None, str],
    corrections: list[dict],
    required: bool,
    group: str | None = None,
) -> dict:
    verdict = document.field_verdicts.get(path)
    resolution = verdict.resolution if verdict else None
    assumptions = _assumptions_for(document, record_id or "", path, name) if record_id else []
    normalization = observation.normalization
    unresolved_read = observation.status == "read" and observation.value is None
    if corrections:
        kind = "human_corrected"
    elif resolution is not None and resolution.origin == "derived":
        kind = "derived"
    elif unresolved_read and current[1] != "assumed":
        kind = "ambiguous"
    elif (
        resolution is not None
        and resolution.origin == "unresolved"
        and observation.status == "read"
        and observation.value is not None
    ):
        kind = "unresolved"
    elif observation.status == "read" and current[1] != "assumed":
        kind = "observed"
    elif current[1] == "assumed":
        # Also an ambiguous printed symbol that a declared batch currency settled:
        # the page must show the value the worksheet and the exports use.
        declared = any(a["authority"] != "document_context" for a in assumptions)
        kind = "assumed" if declared or not assumptions else "inherited"
    else:
        kind = observation.status
    obs = observation.model_dump(mode="json")
    return {
        "path": path,
        "name": name,
        "group": group,
        "required": required,
        "kind": kind,
        "observation": obs,
        "verdict": verdict.model_dump(mode="json") if verdict else None,
        "current": {"value": current[0], "origin": current[1]},
        "assumptions": assumptions,
        "corrections": corrections,
        "candidates": list(normalization.candidates) if normalization else [],
        "normalization_outcome": normalization.outcome if normalization else None,
    }


def _child_current(document: s.VerifiedDocument, path: str, obs: s.Observation[Any]):
    verdict = document.field_verdicts.get(path)
    if verdict is not None:
        return verdict.resolution.value, verdict.resolution.origin
    if obs.status == "read" and obs.value is not None:
        return str(obs.model_dump(mode="json")["value"]), "observed"
    return None, "unresolved"


def _record_view(
    view: RecordView,
    revisions: dict[str, int],
    entry_of: dict[str, s.ReviewEntry],
    corrections: dict[tuple[str, str], list[dict]],
) -> dict:
    record = view.record
    document = view.document
    rid = record.record_id
    key = view.ref.key
    required = set(required_fields(record))
    fields, groups = [], {}
    for relative, obs in s.iter_record_observations(record):
        path = f"records/{rid}/{relative}"
        parts = relative.split("/")
        events = corrections.get((key, path), [])
        if len(parts) == 1:
            value = view.get(parts[0])
            current = (value.value, value.origin)
            if (
                parts[0] == "currency"
                and obs.status == "absent"
                and value.value is not None
                and value.origin == "observed"
                and not document.field_verdicts.get(path, None)
            ):
                current = (value.value, "statement_header")
            row = _field_row(
                path=path,
                name=parts[0],
                observation=obs,
                document=document,
                record_id=rid,
                current=current,
                corrections=events,
                required=parts[0] in required,
            )
            fields.append(row)
        else:
            list_name, child_id, name = parts
            # The re-verified verdict holds the normalised corrected value, the same
            # one the exports use. The typed text is only a fallback.
            current = _child_current(document, path, obs)
            if events and current[1] != "human_corrected":
                current = (events[-1]["new_value"], "human_corrected")
            row = _field_row(
                path=path,
                name=name,
                observation=obs,
                document=document,
                record_id=rid,
                current=current,
                corrections=events,
                required=False,
                group=f"{list_name}/{child_id}",
            )
            groups.setdefault((list_name, child_id), []).append(row)
    children = []
    for (list_name, child_id), rows in groups.items():
        extra = {}
        for child in getattr(record, list_name, []):
            if getattr(child, _CHILD_ID[list_name]) == child_id:
                extra = {
                    k: v
                    for k, v in child.model_dump(mode="json").items()
                    if not isinstance(v, dict)
                }
        children.append({"list": list_name, "id": child_id, "fields": rows, "attributes": extra})
    entry = entry_of.get(key)
    record_level = {
        k: v
        for k, v in record.model_dump(mode="json").items()
        if not isinstance(v, dict | list) or k == "pages"
    }
    return {
        "key": key,
        "ref": view.ref.model_dump(mode="json"),
        "record_id": rid,
        "record_type": record.record_type,
        "attributes": record_level,
        "added": view.added,
        "revision": revisions.get(key, 0),
        "entry_id": entry.entry_id if entry else None,
        "entry_review_state": entry.review_state if entry else None,
        "entry_route": entry.route if entry else None,
        "entry_flags": list(entry.flags) if entry else [],
        "fields": fields,
        "children": children,
        "checks": [c.model_dump(mode="json") for c in document.checks if c.record_id == rid],
        "flags": [f.model_dump(mode="json") for f in document.flags if rid in f.record_ids],
        "routings": [r.model_dump(mode="json") for r in document.routings if r.record_id == rid],
        "assumptions": [
            a.model_dump(mode="json")
            for a in document.assumptions
            if rid in a.record_ids or any(p.startswith(f"records/{rid}/") for p in a.fields)
        ],
    }


QUOTE_LOCATION_MIN_SIMILARITY = 0.7
QUOTE_LOCATION_MIN_MARGIN = 0.15
QUOTE_LOCATION_MIN_CHARS = 5


def _quote_key(text: str | None) -> str:
    return re.sub(r"[^0-9a-z]", "", unicodedata.normalize("NFKC", text or "").lower())


def approximate_quote_locations(evidence: Sequence[dict]) -> dict[str, dict]:
    """Where on the page a quote without geometry most likely sits, or nothing.

    The extractor quotes what it read from a photograph but reports no position.
    Independent OCR reports positions but often garbles the characters. A quote
    is given the region of an OCR line only when that line, on the same page,
    reads clearly more like the whole quote than any other line does, and no
    other quote resembles that line more. The region is the OCR line's own box,
    marked approximate; the text it carries is not used as a value anywhere.
    A shared number alone never qualifies: similarity is over the whole line.
    """
    from difflib import SequenceMatcher

    lines = [
        e
        for e in evidence
        if e.get("independent") and e.get("region") and _quote_key(e.get("text"))
    ]
    best: dict[str, tuple[float, str, dict]] = {}
    for quote in evidence:
        if quote.get("independent") or quote.get("region"):
            continue
        key = _quote_key(quote.get("reported_text"))
        if len(key) < QUOTE_LOCATION_MIN_CHARS:
            continue
        scored = sorted(
            (
                (SequenceMatcher(None, key, _quote_key(line["text"])).ratio(), line)
                for line in lines
                if line.get("page") == quote.get("page")
                and len(_quote_key(line["text"])) >= QUOTE_LOCATION_MIN_CHARS
            ),
            key=lambda pair: pair[0],
            reverse=True,
        )
        if not scored or scored[0][0] < QUOTE_LOCATION_MIN_SIMILARITY:
            continue
        if len(scored) > 1 and scored[0][0] - scored[1][0] < QUOTE_LOCATION_MIN_MARGIN:
            continue
        score, line = scored[0]
        held = best.get(line["evidence_id"])
        if held is not None and abs(held[0] - score) < 1e-9:
            # Two quotes resemble one line equally: neither is placed.
            best[line["evidence_id"]] = (score, "", line)
        elif held is None or score > held[0]:
            best[line["evidence_id"]] = (score, quote["evidence_id"], line)
    return {
        quote_id: {
            "evidence_id": line["evidence_id"],
            "similarity": round(score, 3),
            "region": line["region"] | {"precision": "approximate"},
        }
        for score, quote_id, line in best.values()
        if quote_id
    }


def _document_view(
    doc: dict,
    source: s.SourceDocument | None,
    bundles: list[s.EvidenceBundle],
    verified: s.VerifiedDocument | None,
    views: list[RecordView],
    revisions: dict[str, int],
    entry_of: dict[str, s.ReviewEntry],
    corrections: dict[tuple[str, str], list[dict]],
) -> dict:
    pages = []
    if source is not None:
        for number in range(1, source.page_count + 1):
            reps = [r for r in source.representations if r.page == number]
            images = [
                {
                    "representation_id": r.representation_id,
                    "origin": r.origin,
                    "width": r.width,
                    "height": r.height,
                    "unit": r.unit,
                }
                for r in reps
                if r.kind == "image"
            ]
            browser = [
                i
                for i in images
                if not (i["origin"] == "original" and source.media_type == "image/tiff")
            ]
            pages.append(
                {
                    "page": number,
                    "images": images,
                    "display": (browser or images or [None])[-1],
                    "texts": [
                        {
                            "representation_id": r.representation_id,
                            "origin": r.origin,
                            "width": r.width,
                            "height": r.height,
                            "unit": r.unit,
                        }
                        for r in reps
                        if r.kind == "text"
                    ],
                }
            )
    evidence = []
    for bundle in bundles:
        for item in bundle.items:
            evidence.append(
                item.model_dump(mode="json")
                | {"bundle_id": bundle.perception_run_id, "independent": True}
            )
    gaps = [
        g.model_dump(mode="json") | {"bundle_id": b.perception_run_id}
        for b in bundles
        for g in b.gaps
    ]
    out: dict[str, Any] = {
        "source_id": doc["source_id"],
        "filename": doc["filename"],
        "status": doc.get("status"),
        "error": doc.get("error"),
        "timings_ms": doc.get("timings_ms"),
        "cost_usd": doc.get("cost_usd"),
        "replayed": doc.get("replayed"),
        "source": None,
        "pages": pages,
        "evidence": evidence,
        "evidence_gaps": gaps,
        "records": [],
        "statement": None,
        "document_checks": [],
        "document_flags": [],
        "document_routings": [],
        "assumptions": [],
        "extraction": None,
    }
    if source is not None:
        out["source"] = {
            "media_type": source.media_type,
            "page_count": source.page_count,
            "byte_size": source.byte_size,
            "content_sha256": source.content_sha256,
            "display_filename": source.display_filename,
            "email": source.email.model_dump(mode="json") if source.email else None,
        }
    if verified is None:
        return out
    extraction = verified.extraction
    for item in extraction.produced_evidence:
        out["evidence"].append(
            item.model_dump(mode="json") | {"bundle_id": "extractor", "independent": False}
        )
    for evidence_id, location in approximate_quote_locations(out["evidence"]).items():
        for item in out["evidence"]:
            if item["evidence_id"] == evidence_id:
                item["approximate_location"] = location
    out["extraction"] = {
        "document_type": extraction.document_type,
        "records_complete": extraction.records_complete,
        "errors": [e.model_dump(mode="json") for e in extraction.errors],
        "diagnostics": list(extraction.diagnostics),
        "run": extraction.run.model_dump(mode="json"),
    }
    if extraction.statement is not None:
        rows = []
        for name, obs in s.iter_observations(extraction):
            if not name.startswith("statement/"):
                continue
            field_name = name.split("/", 1)[1]
            current = _child_current(verified, name, obs)
            rows.append(
                _field_row(
                    path=name,
                    name=field_name,
                    observation=obs,
                    document=verified,
                    record_id=None,
                    current=current,
                    corrections=[],
                    required=False,
                )
            )
        out["statement"] = {
            "fields": rows,
            "lines_complete": extraction.statement.lines_complete,
        }
    out["records"] = [_record_view(v, revisions, entry_of, corrections) for v in views]
    out["document_checks"] = [
        c.model_dump(mode="json") for c in verified.checks if c.record_id is None
    ]
    out["document_flags"] = [f.model_dump(mode="json") for f in verified.flags if not f.record_ids]
    out["document_routings"] = [
        r.model_dump(mode="json") for r in verified.routings if r.record_id is None
    ]
    out["assumptions"] = [a.model_dump(mode="json") for a in verified.assumptions]
    out["rules_version"] = verified.rules_version
    return out


def _record_summary(view: RecordView, filenames: dict[str, str]) -> dict:
    record = view.record
    if view.is_bank:
        date_name, amount_name, party_name = "posting_date", "amount", "description"
        if view.get("posting_date").value is None and view.get("transaction_date").value:
            date_name = "transaction_date"
    else:
        date_name, party_name = "document_date", "merchant"
        # The amount a payment is matched on, in the reconciler's order: what was
        # paid, else the total, else an amount due printed with no total. A paid
        # invoice's 0.00 balance is never shown as its amount.
        paid = view.amount("amount_paid")
        if paid is not None and paid != 0:
            amount_name = "amount_paid"
        elif view.amount("total") is not None or view.amount("amount_due") is None:
            amount_name = "total"
        else:
            amount_name = "amount_due"
    date_value, amount, party = view.get(date_name), view.get(amount_name), view.get(party_name)
    return {
        "key": view.ref.key,
        "ref": view.ref.model_dump(mode="json"),
        "source_id": view.ref.source_id,
        "record_id": view.ref.record_id,
        "filename": filenames.get(view.ref.source_id),
        "record_type": record.record_type,
        "date": date_value.value,
        "date_field": date_name,
        "date_origin": date_value.origin,
        "amount": amount.value,
        "amount_field": amount_name,
        "amount_origin": amount.origin,
        "counterparty": party.value,
        "counterparty_origin": party.origin,
        "currency": view.currency(),
        "currency_origin": _assumed_origin(view, "currency"),
    }


def _assumed_origin(view: RecordView, name: str) -> str:
    """``declared`` or ``document_context`` for an assumed value, else the value's origin."""
    origin = view.get(name).origin
    if origin != "assumed" or view.added:
        return origin
    path = f"records/{view.ref.record_id}/{name}"
    found = _assumptions_for(view.document, view.ref.record_id, path, name)
    if found and all(a["authority"] == "document_context" for a in found):
        return "document_context"
    return "declared"


def _history_item(event: s.ReviewEvent, state: s.ReviewState, summaries: dict) -> dict:
    item = event.model_dump(mode="json")
    if isinstance(event, s.CorrectionEvent):
        item["target"] = summaries.get(event.record.key)
        item["before"] = event.old_value
        item["after"] = event.new_value
    elif isinstance(event, s.ApprovalEvent):
        item["target_records"] = [summaries.get(r.record.key) for r in event.expected_revisions]
    elif isinstance(event, s.LinkDecisionEvent):
        item["target_records"] = [summaries.get(r.record.key) for r in event.expected_revisions]
    return item
