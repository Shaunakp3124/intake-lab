"""Extraction adapters for the three-arm input comparison (A direct, B OCR, C hybrid)."""

from intake_engine.backends.adapters import (
    ADAPTERS,
    DirectAdapter,
    GenerationSettings,
    HybridAdapter,
    OcrSemanticAdapter,
)

__all__ = ["ADAPTERS", "DirectAdapter", "GenerationSettings", "HybridAdapter", "OcrSemanticAdapter"]
