"""Runtime interfaces shared by ingest, perception, model clients and adapters.

Owned by the coordinator. Workers implement these protocols in their own
modules and must not change this file; request a change instead.

Module ownership (one writer per file):

    ingest.py, store.py      files -> SourceDocument + page representations
    llm.py                   OpenRouter client, spend ledger, record/replay cache, fake client
    evidence.py              OCR and native-text evidence producers
    backends/                extraction adapters (arms A, B, C) from one prompt intent
    verify.py, route.py      support levels, checks, derivations, routing policies
    reconcile.py, review.py, export.py   batch links, review events, JSON/CSV export
    pipeline.py, api.py      integration (coordinator)
"""

import threading
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Literal, Protocol

from intake_engine.extract import RepresentationStore
from intake_engine.schema import EvidenceBundle, SourceDocument

PDFIUM_LOCK = threading.RLock()
"""PDFium is not thread-safe. Every module that calls it holds this one lock."""

# --------------------------------------------------------------------------- model calls


@dataclass(frozen=True)
class TextPart:
    text: str


@dataclass(frozen=True)
class ImagePart:
    media_type: str
    """For example ``image/png``."""
    data: bytes
    label: str = ""
    """Shown to the model as a text line before the image, for example ``Page 1``."""


@dataclass(frozen=True)
class ModelRequest:
    model: str
    """Provider model ID, pinned. Never a router alias such as ``auto``."""
    system: str
    parts: tuple[TextPart | ImagePart, ...]
    json_schema: dict | None = None
    """JSON Schema the response must satisfy (strict structured output) or None."""
    schema_name: str = "extraction"
    temperature: float | None = 0.0
    """None means the parameter is not sent (some models do not accept one)."""
    max_output_tokens: int = 4000
    seed: int | None = None
    timeout_s: float = 120.0
    tag: str = ""
    """Experiment, arm and fixture label for the ledger. Not sent to the provider."""


@dataclass(frozen=True)
class ModelResponse:
    text: str
    finish_reason: str | None
    model_reported: str | None
    provider_reported: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    cost_usd: Decimal | None
    """Cost of this call as reported by the provider. None when it did not say."""
    latency_ms: int
    request_sha256: str
    """Hash of everything sent, including image bytes. The replay cache key."""
    replayed: bool
    """True when served from the cache. A replayed response adds no cost."""
    raw: dict = field(default_factory=dict)


ModelErrorKind = Literal[
    "timeout", "http_error", "refused", "invalid_response", "budget_exceeded", "replay_miss"
]


class ModelCallError(Exception):
    """A model call that produced no usable response.

    Clients never retry on their own. One request is one attempt, and every
    attempt, failed or not, is written to the ledger with whatever cost the
    provider charged.
    """

    def __init__(self, kind: ModelErrorKind, message: str, *, cost_usd: Decimal | None = None):
        super().__init__(message)
        self.kind = kind
        self.cost_usd = cost_usd


class ModelClient(Protocol):
    def complete(self, request: ModelRequest) -> ModelResponse:
        """Return one response or raise ModelCallError. No hidden retries or fallbacks."""
        ...


# --------------------------------------------------------------------------- perception


class EvidenceProducer(Protocol):
    producer_id: str
    producer_version: str

    def perceive(
        self,
        source: SourceDocument,
        representations: RepresentationStore,
        *,
        perception_run_id: str,
        created_at: datetime,
    ) -> EvidenceBundle:
        """Read the page representations and return one evidence bundle.

        Evidence IDs are ``<perception_run_id>:<local id>``. Coordinates are
        reported only when the engine supplies them; never invented.
        """
        ...
