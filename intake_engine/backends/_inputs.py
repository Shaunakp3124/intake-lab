"""Turn a source's pages and evidence bundles into request parts.

Private to ``backends``. Two builders:

* ``page_parts``: one part per page, in page order. The page image (an original
  or rendered image representation, never a derived one) or, when the page has no
  image, its text representation between BEGIN and END markers.
* ``ocr_parts``: one text part per evidence bundle, one evidence item per line as
  ``<evidence id> | p<page> | "<text as a JSON string>"``. JSON-quoting the text
  keeps document content from breaking the line structure.

Arm A uses page parts, arm B OCR parts, arm C both, in that order.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field

from intake_engine.extract import RepresentationStore
from intake_engine.runtime import ImagePart, TextPart
from intake_engine.schema import (
    EvidenceBundle,
    PageRepresentation,
    SourceDocument,
    TableCell,
    TextSpan,
)

INPUT_ORDER = ("native_text", "page_image", "ocr_text", "table_structure")

_IMAGE_ORIGINS = ("original", "rendered")
_TEXT_ORIGINS = ("original", "native_text_layer")


class InputError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.diagnostics: list[str] = []


@dataclass
class Inputs:
    parts: list[TextPart | ImagePart] = field(default_factory=list)
    inputs_used: set[str] = field(default_factory=set)
    bundle_ids: list[str] = field(default_factory=list)
    span_ids: set[str] = field(default_factory=set)
    diagnostics: list[str] = field(default_factory=list)

    def sorted_inputs(self) -> list[str]:
        return [name for name in INPUT_ORDER if name in self.inputs_used]


def _sniff_image(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _pick(reps: list[PageRepresentation], kind: str, origins: tuple[str, ...]):
    for origin in origins:
        for rep in reps:
            if rep.kind == kind and rep.origin == origin:
                return rep
    return None


def _read(store: RepresentationStore, source_id: str, rep: PageRepresentation) -> bytes:
    try:
        return store.read(source_id, rep.representation_id)
    except Exception as exc:  # the store is an external boundary
        raise InputError(
            "invalid_input", f"cannot read representation {rep.representation_id}"
        ) from exc


def _fenced_text(page: int, text: str) -> str:
    tag = ""
    while f"END PAGE {page} TEXT{tag}" in text:
        tag += "#"
    return f"Page {page}\nBEGIN PAGE {page} TEXT{tag}\n{text}\nEND PAGE {page} TEXT{tag}"


def page_parts(source: SourceDocument, store: RepresentationStore | None, into: Inputs) -> None:
    if source.page_count < 1:
        raise InputError("invalid_input", "source has no pages")
    if store is None:
        raise InputError("invalid_input", "no representation store was supplied")
    for page in range(1, source.page_count + 1):
        reps = [r for r in source.representations if r.page == page]
        image = _pick(reps, "image", _IMAGE_ORIGINS)
        if image is not None:
            data = _read(store, source.source_id, image)
            media_type = _sniff_image(data)
            if media_type is None:
                raise InputError(
                    "unsupported_type",
                    f"representation {image.representation_id} is not PNG, JPEG, GIF or WebP",
                )
            into.parts.append(ImagePart(media_type=media_type, data=data, label=f"Page {page}"))
            into.inputs_used.add("page_image")
            continue
        text_rep = _pick(reps, "text", _TEXT_ORIGINS)
        if text_rep is None:
            raise InputError("invalid_input", f"page {page} has no image or text representation")
        raw = _read(store, source.source_id, text_rep)
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("utf-8", errors="replace")
            into.diagnostics.append(f"page_text_not_utf8_replaced: page {page}")
        into.parts.append(TextPart(text=_fenced_text(page, text)))
        into.inputs_used.add("native_text")


def format_bundle(bundle: EvidenceBundle) -> tuple[str, list[str], set[str], int]:
    """Render one bundle. Returns text, the evidence IDs shown, input kinds, items skipped."""
    lines = [f"OCR evidence bundle {bundle.perception_run_id}"]
    shown: list[str] = []
    kinds: set[str] = set()
    skipped = 0
    items = sorted(enumerate(bundle.items), key=lambda pair: (pair[1].page, pair[0]))
    for _, item in items:
        if isinstance(item, TextSpan):
            lines.append(
                f"{item.evidence_id} | p{item.page} | {json.dumps(item.text, ensure_ascii=False)}"
            )
            kinds.add("native_text" if item.producer.kind == "native_text" else "ocr_text")
        elif isinstance(item, TableCell):
            header = " header" if item.is_header else ""
            lines.append(
                f"{item.evidence_id} | p{item.page} | table {item.table_id} r{item.row} "
                f"c{item.col}{header} | {json.dumps(item.text, ensure_ascii=False)}"
            )
            kinds.add("table_structure")
        else:
            skipped += 1
            continue
        shown.append(item.evidence_id)
    if not shown:
        lines.append("(no text items)")
    for gap in bundle.gaps:
        where = f"p{gap.page}" if gap.page is not None else "document"
        lines.append(f"GAP {where} | {json.dumps(gap.reason, ensure_ascii=False)}")
    return "\n".join(lines), shown, kinds, skipped


def ocr_parts(source: SourceDocument, bundles: Sequence[EvidenceBundle], into: Inputs) -> None:
    for bundle in bundles:
        if bundle.source_id != source.source_id or bundle.content_sha256 != source.content_sha256:
            into.diagnostics.append(f"bundle_for_other_source_skipped: {bundle.perception_run_id}")
            continue
        if bundle.perception_run_id in into.bundle_ids:
            into.diagnostics.append(f"duplicate_bundle_skipped: {bundle.perception_run_id}")
            continue
        text, shown, kinds, skipped = format_bundle(bundle)
        into.parts.append(TextPart(text=text))
        into.bundle_ids.append(bundle.perception_run_id)
        into.span_ids.update(shown)
        into.inputs_used.update(kinds)
        if skipped:
            into.diagnostics.append(
                f"non_text_evidence_not_shown={skipped}: {bundle.perception_run_id}"
            )
    if not into.bundle_ids:
        raise InputError("invalid_input", "no evidence bundle for this source was supplied")
