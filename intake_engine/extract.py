"""Adapter protocol. v0.1 DRAFT, owned by the coordinator.

An adapter turns one source document into an ExtractionResult and nothing else.
It may be given evidence bundles (an OCR-first path), page representations
(a direct vision path) or both. Which of these it receives is decided by the
caller and recorded in ``RunMeta.inputs_used``.

An adapter must not:

* assign support levels, run business checks, derive values or route records
* raise for a provider failure; it returns an ExtractionResult with typed errors
* read a clock or generate IDs itself; both are passed in through ``RunContext``
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from intake_engine.schema import EvidenceBundle, ExtractionResult, SourceDocument


class RepresentationStore(Protocol):
    """Read access to the bytes behind a page representation."""

    def read(self, source_id: str, representation_id: str) -> bytes: ...


@dataclass(frozen=True)
class RunContext:
    run_id: str
    started_at: datetime
    mode: str
    """``live`` or ``replay``."""
    arm: str | None = None


class ExtractionAdapter(Protocol):
    adapter_id: str
    adapter_version: str

    def extract(
        self,
        source: SourceDocument,
        evidence: Sequence[EvidenceBundle],
        representations: RepresentationStore | None,
        context: RunContext,
    ) -> ExtractionResult: ...
