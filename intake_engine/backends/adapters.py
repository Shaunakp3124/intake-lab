"""The three extraction adapters of the input-configuration comparison.

    A  DirectAdapter       page images only (text representation for plain-text pages)
    B  OcrSemanticAdapter  OCR text and spans only
    C  HybridAdapter       A's parts followed by B's parts

All three share one base class, the same system instruction, the same model
schema and the same generation settings. They differ only in which request parts
they build, the short arm wrapper that describes those parts, and which evidence
they may cite (spans in B and C, quotes in A and C).

Each adapter makes exactly one model call per document and never retries. A
provider failure or an unusable response becomes an ExtractionResult with no
records, a typed error and ``records_complete="unknown"``. The adapter reads no
clock: ``started_at`` and the run ID come from ``RunContext``; duration, tokens
and cost come from the model response.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import ClassVar

from pydantic import ValidationError

from intake_engine import schema as s
from intake_engine.backends import model_schema
from intake_engine.backends._inputs import InputError, Inputs, ocr_parts, page_parts
from intake_engine.backends.mapping import MappingContext, MappingError, map_output
from intake_engine.backends.prompt import ARM_WRAPPERS, SYSTEM_INTENT, prompt_sha256
from intake_engine.extract import RepresentationStore, RunContext
from intake_engine.runtime import (
    ModelCallError,
    ModelClient,
    ModelRequest,
    ModelResponse,
    TextPart,
)

ADAPTER_VERSION = "0.1.0"
_ROUTER_ALIASES = {"auto", "openrouter/auto", "default"}
_CALL_ERROR_CODES = {
    "timeout": ("timeout", True),
    "http_error": ("provider_error", True),
    "invalid_response": ("provider_error", False),
    "refused": ("refused", False),
    "budget_exceeded": ("other", False),
    "replay_miss": ("other", False),
}
_REFUSAL_FINISH = {"content_filter", "refusal", "refused", "safety"}


@dataclass(frozen=True)
class GenerationSettings:
    temperature: float | None = 0.0
    max_output_tokens: int = 4000
    seed: int | None = None
    timeout_s: float = 120.0


def _sha256_json(payload: object) -> str:
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def request_fingerprint(request: ModelRequest) -> str:
    """Hash of everything the request carries, image bytes included. Excludes ``tag``."""
    parts = [
        {"text": p.text}
        if isinstance(p, TextPart)
        else {
            "media_type": p.media_type,
            "label": p.label,
            "sha256": hashlib.sha256(p.data).hexdigest(),
        }
        for p in request.parts
    ]
    return _sha256_json(
        {
            "model": request.model,
            "system": request.system,
            "parts": parts,
            "json_schema": request.json_schema,
            "schema_name": request.schema_name,
            "temperature": request.temperature,
            "max_output_tokens": request.max_output_tokens,
            "seed": request.seed,
            "timeout_s": request.timeout_s,
        }
    )


class _Failure(Exception):
    def __init__(self, code: str, message: str, retryable: bool = False):
        super().__init__(message)
        self.code = code
        self.retryable = retryable


class _ExtractionAdapterBase:
    arm: ClassVar[str]
    adapter_id: ClassVar[str]
    adapter_version: ClassVar[str] = ADAPTER_VERSION
    uses_pages: ClassVar[bool]
    uses_ocr: ClassVar[bool]
    allow_quotes: ClassVar[bool]

    def __init__(
        self,
        client: ModelClient,
        model: str,
        settings: GenerationSettings | None = None,
        *,
        provider: str = "openrouter",
    ):
        if not model or model.strip().lower() in _ROUTER_ALIASES:
            raise ValueError("model must be a pinned provider model ID, not a router alias")
        self.client = client
        self.model = model
        self.settings = settings or GenerationSettings()
        self.provider = provider

    # ---------------------------------------------------------------- hashes

    @property
    def prompt_sha256(self) -> str:
        return prompt_sha256(self.arm)

    @property
    def config_sha256(self) -> str:
        return _sha256_json(
            {
                "adapter_id": self.adapter_id,
                "adapter_version": self.adapter_version,
                "arm": self.arm,
                "model": self.model,
                "provider": self.provider,
                "settings": asdict(self.settings),
                "prompt_sha256": self.prompt_sha256,
                "schema_sha256": model_schema.schema_sha256(),
                "schema_version": model_schema.MODEL_SCHEMA_VERSION,
                "retries": 0,
            }
        )

    # ---------------------------------------------------------------- request

    def build_inputs(
        self,
        source: s.SourceDocument,
        evidence: Sequence[s.EvidenceBundle],
        representations: RepresentationStore | None,
    ) -> Inputs:
        inputs = Inputs(parts=[TextPart(text=ARM_WRAPPERS[self.arm])])
        try:
            if self.uses_pages:
                page_parts(source, representations, inputs)
            if self.uses_ocr:
                ocr_parts(source, evidence, inputs)
        except InputError as exc:
            exc.diagnostics = list(inputs.diagnostics)
            raise
        return inputs

    def build_request(self, inputs: Inputs, source_id: str, run_id: str) -> ModelRequest:
        return ModelRequest(
            model=self.model,
            system=SYSTEM_INTENT,
            parts=tuple(inputs.parts),
            json_schema=model_schema.MODEL_SCHEMA,
            schema_name="extraction",
            temperature=self.settings.temperature,
            max_output_tokens=self.settings.max_output_tokens,
            seed=self.settings.seed,
            timeout_s=self.settings.timeout_s,
            tag=f"{self.arm}|{source_id}|{run_id}",
        )

    # ---------------------------------------------------------------- extract

    def extract(
        self,
        source: s.SourceDocument,
        evidence: Sequence[s.EvidenceBundle],
        representations: RepresentationStore | None,
        context: RunContext,
    ) -> s.ExtractionResult:
        try:
            inputs = self.build_inputs(source, evidence, representations)
        except InputError as exc:
            return self._failed(
                source, context, None, None, None, exc.diagnostics, exc.code, str(exc)
            )
        request = self.build_request(inputs, source.source_id, context.run_id)
        fingerprint = request_fingerprint(request)
        try:
            response = self.client.complete(request)
        except ModelCallError as exc:
            code, retryable = _CALL_ERROR_CODES.get(exc.kind, ("other", False))
            usage = s.Usage(
                calls=1,
                cost=exc.cost_usd,
                cost_currency="USD" if exc.cost_usd is not None else None,
                cost_basis="reported" if exc.cost_usd is not None else None,
            )
            message = f"{exc.kind}: {exc}"
            return self._failed(
                source, context, inputs, fingerprint, usage, [], code, message, retryable
            )

        diagnostics = list(inputs.diagnostics) + self._response_diagnostics(response)
        usage = self._usage(response)
        try:
            data = self._parse(response)
            ctx = MappingContext(
                run_id=context.run_id,
                page_count=source.page_count,
                known_span_ids=frozenset(inputs.span_ids),
                allow_quotes=self.allow_quotes,
                quote_producer=s.Producer(
                    kind="vlm", name=self.model, version=response.model_reported
                ),
            )
            try:
                mapped = map_output(data, ctx)
            except MappingError as exc:
                raise _Failure("schema_violation", str(exc)) from exc
            try:
                return s.ExtractionResult(
                    source_id=source.source_id,
                    content_sha256=source.content_sha256,
                    run=self._run_meta(context, inputs, fingerprint, usage, response),
                    document_type=mapped.document_type,
                    records=mapped.records,
                    records_complete=mapped.records_complete,
                    statement=mapped.statement,
                    produced_evidence=mapped.produced_evidence,
                    diagnostics=diagnostics + mapped.diagnostics,
                )
            except ValidationError as exc:
                raise _Failure("schema_violation", "contract rejected the mapped result") from exc
        except _Failure as exc:
            return self._failed(
                source,
                context,
                inputs,
                fingerprint,
                usage,
                diagnostics,
                exc.code,
                str(exc),
                exc.retryable,
                response,
            )

    # ---------------------------------------------------------------- helpers

    def _parse(self, response: ModelResponse) -> dict:
        if response.finish_reason == "length":
            raise _Failure("truncated", "the response hit the output token limit")
        if (response.finish_reason or "").lower() in _REFUSAL_FINISH:
            raise _Failure("refused", f"finish_reason {response.finish_reason}")
        try:
            data = json.loads(response.text)
        except (json.JSONDecodeError, TypeError) as exc:
            raise _Failure("schema_violation", "the response is not valid JSON") from exc
        problems = model_schema.validate(data)
        if problems:
            shown = "; ".join(problems[:3])
            more = f" (+{len(problems) - 3} more)" if len(problems) > 3 else ""
            raise _Failure(
                "schema_violation", f"the response does not match the schema: {shown}{more}"
            )
        return data

    @staticmethod
    def _usage(response: ModelResponse) -> s.Usage:
        cost = response.cost_usd
        return s.Usage(
            calls=1,
            input_tokens=response.prompt_tokens,
            output_tokens=response.completion_tokens,
            cost=cost,
            cost_currency="USD" if cost is not None else None,
            cost_basis="reported" if cost is not None else None,
        )

    def _response_diagnostics(self, response: ModelResponse) -> list[str]:
        out = [f"model_request_sha256={response.request_sha256}"]
        if response.replayed:
            out.append("response_replayed=true")
        if response.model_reported and response.model_reported != self.model:
            out.append(f"model_reported_differs={response.model_reported[:120]}")
        return out

    def _run_meta(
        self,
        context: RunContext,
        inputs: Inputs | None,
        fingerprint: str | None,
        usage: s.Usage | None,
        response: ModelResponse | None,
    ) -> s.RunMeta:
        replay_of = None
        if context.mode == "replay":
            # RunContext carries no original run ID; the request fingerprint names the
            # cached call being replayed. See the backends report.
            replay_of = f"request-{fingerprint}" if fingerprint else "request-not-built"
        provider = (response.provider_reported if response else None) or self.provider
        return s.RunMeta(
            run_id=context.run_id,
            extractor_id=self.adapter_id,
            extractor_version=self.adapter_version,
            arm=context.arm or self.arm,
            mode=context.mode,
            replay_of=replay_of,
            model=s.ModelRef(
                provider=provider,
                model=self.model,
                version=response.model_reported if response else None,
            ),
            prompt_sha256=self.prompt_sha256,
            config_sha256=self.config_sha256,
            inputs_used=inputs.sorted_inputs() if inputs else [],
            evidence_bundle_ids=list(inputs.bundle_ids) if inputs else [],
            attempts=1,
            started_at=context.started_at,
            duration_ms=max(0, response.latency_ms) if response else None,
            usage=usage if usage is not None else s.Usage(calls=0),
        )

    def _failed(
        self,
        source: s.SourceDocument,
        context: RunContext,
        inputs: Inputs | None,
        fingerprint: str | None,
        usage: s.Usage | None,
        diagnostics: list[str],
        code: str,
        message: str,
        retryable: bool = False,
        response: ModelResponse | None = None,
    ) -> s.ExtractionResult:
        return s.ExtractionResult(
            source_id=source.source_id,
            content_sha256=source.content_sha256,
            run=self._run_meta(context, inputs, fingerprint, usage, response),
            document_type="unknown",
            records=[],
            records_complete="unknown",
            errors=[s.ExtractionError(code=code, message=message, retryable=retryable)],
            diagnostics=list(diagnostics),
        )


class DirectAdapter(_ExtractionAdapterBase):
    """Arm A: page images only."""

    arm = "A"
    adapter_id = "backends.direct"
    uses_pages = True
    uses_ocr = False
    allow_quotes = True


class OcrSemanticAdapter(_ExtractionAdapterBase):
    """Arm B: OCR text and spans only."""

    arm = "B"
    adapter_id = "backends.ocr_semantic"
    uses_pages = False
    uses_ocr = True
    allow_quotes = False


class HybridAdapter(_ExtractionAdapterBase):
    """Arm C: the same page parts as arm A, then the same OCR parts as arm B."""

    arm = "C"
    adapter_id = "backends.hybrid"
    uses_pages = True
    uses_ocr = True
    allow_quotes = True


ADAPTERS: dict[str, type[_ExtractionAdapterBase]] = {
    "A": DirectAdapter,
    "B": OcrSemanticAdapter,
    "C": HybridAdapter,
}

__all__ = [
    "ADAPTERS",
    "DirectAdapter",
    "GenerationSettings",
    "HybridAdapter",
    "OcrSemanticAdapter",
    "request_fingerprint",
]
