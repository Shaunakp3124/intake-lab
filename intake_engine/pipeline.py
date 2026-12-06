"""One document through the whole path: ingest, perceive, extract, verify.

Owned by the coordinator. An "arm" names an input configuration:

    A  page images only                         (direct multimodal)
    B  OCR text and spans only                  (OCR, then the same model)
    C  page images plus the same OCR spans      (hybrid)
    N  native text where the file has it, OCR otherwise, no images
    H  page images plus native-or-OCR spans
    R  routed by what the file contains: page images plus native text where the
       file has a text layer, page images alone otherwise. OCR is never shown to
       the model; the verifier gets it as independent evidence for image-only files.

Every arm uses the same instructions, schema, model and settings. Only the
inputs differ. Nothing here retries a model call.
"""

import hashlib
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Literal

from intake_engine import schema as s
from intake_engine.backends import (
    DirectAdapter,
    GenerationSettings,
    HybridAdapter,
    OcrSemanticAdapter,
)
from intake_engine.evidence import NativeTextProducer, TesseractProducer
from intake_engine.extract import RunContext
from intake_engine.ingest import IngestError, ingest_bytes
from intake_engine.reconcile import ReconcileConfig, reconcile
from intake_engine.review import initial_review_state
from intake_engine.route import POLICY_NEUTRAL
from intake_engine.runtime import ModelClient
from intake_engine.store import LocalStore
from intake_engine.verify import RULES_VERSION, BatchPolicy, verify

PIPELINE_VERSION = "0.1.0"

EvidenceMode = Literal["none", "ocr", "native_first"]


@dataclass(frozen=True)
class ArmSpec:
    adapter: type | None
    """None means the adapter is chosen per document (arm R)."""
    evidence: EvidenceMode


ARMS: dict[str, ArmSpec] = {
    "A": ArmSpec(DirectAdapter, "none"),
    "B": ArmSpec(OcrSemanticAdapter, "ocr"),
    "C": ArmSpec(HybridAdapter, "ocr"),
    "N": ArmSpec(OcrSemanticAdapter, "native_first"),
    "H": ArmSpec(HybridAdapter, "native_first"),
    "R": ArmSpec(None, "none"),
}


def resolve_arm(arm: str, source: s.SourceDocument) -> ArmSpec:
    """The adapter and evidence mode an arm uses for this document."""
    spec = ARMS[arm]
    if spec.adapter is not None:
        return spec
    if _has_text(source):
        return ArmSpec(HybridAdapter, "native_first")
    return ArmSpec(DirectAdapter, "none")


@dataclass(frozen=True)
class PipelineConfig:
    arm: str
    model: str
    settings: GenerationSettings = field(default_factory=GenerationSettings)
    mode: Literal["live", "replay"] = "live"
    batch_policy: BatchPolicy | None = None
    """Owner-declared batch settings passed to the verifier (for example a currency)."""
    verifier_evidence: Literal["arm", "independent_ocr"] = "arm"
    """``arm``: the verifier sees only what this arm's pipeline produced (D034).
    ``independent_ocr``: it is also given an OCR bundle the extractor never saw."""


@dataclass
class ProcessedDocument:
    source_id: str
    filename: str
    arm: str
    source: s.SourceDocument | None
    bundles: list[s.EvidenceBundle]
    extraction: s.ExtractionResult
    verified: s.VerifiedDocument
    timings_ms: dict[str, int]


def _has_images(source: s.SourceDocument) -> bool:
    return any(rep.kind == "image" for rep in source.representations)


def _has_text(source: s.SourceDocument) -> bool:
    return any(rep.kind == "text" for rep in source.representations)


def perceive(
    source: s.SourceDocument,
    store: LocalStore,
    mode: EvidenceMode,
    *,
    created_at: datetime,
) -> list[s.EvidenceBundle]:
    """Produce the evidence bundle an arm is given. Short run IDs keep prompts cheap."""
    if mode == "none":
        return []
    use_native = _has_text(source) and (mode == "native_first" or not _has_images(source))
    if use_native:
        producer = NativeTextProducer(read_original=lambda src: store.get_bytes(src.original_ref))
        return [producer.perceive(source, store, perception_run_id="txt", created_at=created_at)]
    return [
        TesseractProducer().perceive(source, store, perception_run_id="ocr", created_at=created_at)
    ]


def _ingest_failure(
    data: bytes,
    source_id: str,
    run_id: str,
    arm: str,
    mode: str,
    started_at: datetime,
    error: IngestError,
) -> s.ExtractionResult:
    code = "unsupported_type" if error.code in ("unsupported_type",) else "invalid_input"
    return s.ExtractionResult(
        source_id=source_id,
        content_sha256=hashlib.sha256(data).hexdigest(),
        run=s.RunMeta(
            run_id=run_id,
            extractor_id="pipeline.ingest",
            extractor_version=PIPELINE_VERSION,
            arm=arm,
            mode=mode,
            replay_of=f"ingest-{run_id}" if mode == "replay" else None,
            started_at=started_at,
            duration_ms=0,
        ),
        document_type="unknown",
        records=[],
        records_complete="unknown",
        errors=[s.ExtractionError(code=code, message=f"{error.code}: {error}")],
    )


def _verify(
    extraction: s.ExtractionResult,
    bundles: list[s.EvidenceBundle],
    batch_policy: BatchPolicy | None,
) -> s.VerifiedDocument:
    """Run the deterministic verifier and router."""
    return verify(extraction, bundles, rules_version=RULES_VERSION, batch_policy=batch_policy)


def process_bytes(
    data: bytes,
    *,
    filename: str,
    source_id: str,
    run_id: str,
    now: datetime,
    store: LocalStore,
    client: ModelClient,
    config: PipelineConfig,
) -> ProcessedDocument:
    routed = ARMS[config.arm].adapter is None
    timings: dict[str, int] = {}

    def clock(name: str, start: float) -> None:
        timings[name] = int((time.perf_counter() - start) * 1000)

    start = time.perf_counter()
    try:
        source = ingest_bytes(data, store, filename=filename, source_id=source_id, received_at=now)
    except IngestError as error:
        clock("ingest", start)
        extraction = _ingest_failure(data, source_id, run_id, config.arm, config.mode, now, error)
        verified = _verify(extraction, [], None)
        return ProcessedDocument(
            source_id, filename, config.arm, None, [], extraction, verified, timings
        )
    clock("ingest", start)

    spec = resolve_arm(config.arm, source)
    start = time.perf_counter()
    bundles = perceive(source, store, spec.evidence, created_at=now)
    clock("perceive", start)

    start = time.perf_counter()
    adapter = spec.adapter(client, config.model, config.settings)
    context = RunContext(run_id=run_id, started_at=now, mode=config.mode, arm=config.arm)
    extraction = adapter.extract(source, bundles, store, context)
    clock("extract", start)

    start = time.perf_counter()
    verifier_bundles: Sequence[s.EvidenceBundle] = bundles
    if (routed or config.verifier_evidence == "independent_ocr") and not bundles:
        verifier_bundles = perceive(source, store, "ocr", created_at=now)
    verified = _verify(extraction, list(verifier_bundles), config.batch_policy)
    clock("verify", start)
    return ProcessedDocument(
        source_id,
        filename,
        config.arm,
        source,
        list(verifier_bundles),
        extraction,
        verified,
        timings,
    )


def process_file(path: Path, **kwargs) -> ProcessedDocument:
    return process_bytes(Path(path).read_bytes(), filename=Path(path).name, **kwargs)


# --------------------------------------------------------------------------- batches

RECONCILE_POLICY_ID = "conservative_one_to_one"


@dataclass
class ProcessedBatch:
    documents: list[ProcessedDocument]
    review: s.ReviewState
    """Verified documents, proposed links and the provisional worksheet, before
    any human action. Apply review events with ``intake_engine.review``."""


def reconcile_batch(
    documents: Sequence[ProcessedDocument],
    *,
    routing_policy_id: str = POLICY_NEUTRAL,
    reconcile_config: ReconcileConfig | None = None,
) -> ProcessedBatch:
    """Link the verified documents of one batch and start its review state."""
    verified = [d.verified for d in documents]
    result = reconcile(
        verified,
        policy_id=RECONCILE_POLICY_ID,
        routing_policy_id=routing_policy_id,
        config=reconcile_config,
    )
    return ProcessedBatch(list(documents), initial_review_state(verified, result))


def batch_source_ids(batch_id: str, contents: Sequence[bytes]) -> list[str]:
    """One source ID per file, from the file's content and not from its position.

    The same files uploaded in another order get the same IDs, so record, link
    and worksheet IDs do not depend on selection order. A file uploaded twice
    in one batch gets a numbered suffix in upload order.
    """
    seen: dict[str, int] = {}
    ids = []
    for data in contents:
        digest = hashlib.sha256(data).hexdigest()[:12]
        seen[digest] = seen.get(digest, 0) + 1
        suffix = "" if seen[digest] == 1 else f"-{seen[digest]}"
        ids.append(f"{batch_id}-{digest}{suffix}")
    return ids


def process_batch(
    files: Sequence[tuple[str, bytes]],
    *,
    batch_id: str,
    now: datetime,
    store: LocalStore,
    client: ModelClient,
    config: PipelineConfig,
    routing_policy_id: str = POLICY_NEUTRAL,
    reconcile_config: ReconcileConfig | None = None,
    on_document=None,
) -> ProcessedBatch:
    """Process ``(filename, bytes)`` pairs as one batch.

    Each file is one source. A file that cannot be read still appears in the
    batch as a source with a typed error and no records. ``on_document`` is
    called with each ProcessedDocument as it finishes.
    """
    documents = []
    for filename, data, source_id in zip(
        (name for name, _ in files),
        (data for _, data in files),
        batch_source_ids(batch_id, [data for _, data in files]),
        strict=True,
    ):
        document = process_bytes(
            data,
            filename=filename,
            source_id=source_id,
            run_id=f"{source_id}-run",
            now=now,
            store=store,
            client=client,
            config=config,
        )
        documents.append(document)
        if on_document is not None:
            on_document(document)
    return reconcile_batch(
        documents, routing_policy_id=routing_policy_id, reconcile_config=reconcile_config
    )
