"""Evidence producers: page representations in, one ``EvidenceBundle`` out.

``TesseractProducer`` reads page images with a local Tesseract binary.
``NativeTextProducer`` reads text representations (PDF text layers, plain text,
email bodies). Both emit one ``TextSpan`` per line with IDs of the form
``<perception_run_id>:<n>``. Neither reads a clock or generates a run ID.

``created_at`` is accepted to satisfy ``EvidenceProducer`` but is not stored:
``EvidenceBundle`` v0.1.0 has no timestamp field.

Coordinates are only ever measured: by Tesseract, or by PDFium on the original
PDF bytes. When they cannot be mapped into a known representation frame with
confidence, the span carries no ``Region``.

Document content is untrusted. It is copied into span text and nowhere else.
"""

import ctypes
import hashlib
import io
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
import pytesseract
from PIL import Image, ImageDraw, ImageFont

from intake_engine.extract import RepresentationStore
from intake_engine.runtime import PDFIUM_LOCK
from intake_engine.schema import (
    BBox,
    EvidenceBundle,
    EvidenceGap,
    ImageRegion,
    PageRepresentation,
    Producer,
    Region,
    SourceDocument,
    TextSpan,
)

PRODUCER_VERSION = "0.1.0"
"""Version of the logic in this module. Change it when output changes."""


@dataclass
class _Collector:
    """Accumulates spans and gaps for one perception run and numbers the spans."""

    run_id: str
    items: list[TextSpan] = field(default_factory=list)
    gaps: list[EvidenceGap] = field(default_factory=list)

    def span(self, **fields) -> None:
        self.items.append(TextSpan(evidence_id=f"{self.run_id}:{len(self.items) + 1}", **fields))

    def gap(self, page: int | None, reason: str) -> None:
        self.gaps.append(EvidenceGap(page=page, reason=reason))

    def bundle(self, source: SourceDocument) -> EvidenceBundle:
        if source.page_count == 0:
            self.gap(None, "source has no pages")
        return EvidenceBundle(
            source_id=source.source_id,
            content_sha256=source.content_sha256,
            perception_run_id=self.run_id,
            items=self.items,
            gaps=self.gaps,
        )


def _lineage(source: SourceDocument, rep: PageRepresentation) -> list[PageRepresentation]:
    """``rep`` followed by its ancestors. The contract guarantees parents exist."""
    by_id = {r.representation_id: r for r in source.representations}
    chain = [rep]
    while chain[-1].derived_from is not None:
        chain.append(by_id[chain[-1].derived_from])
    return chain


def _operations(source: SourceDocument, rep: PageRepresentation) -> set[str]:
    return {t.op for r in _lineage(source, rep) for t in r.transforms}


# --------------------------------------------------------------------------- OCR


def select_ocr_representation(source: SourceDocument, page: int) -> PageRepresentation | None:
    """The one image representation of ``page`` that OCR reads, or None.

    The whole derivation chain of a representation is considered. In order of
    preference:

    1. orientation-corrected: the chain contains ``rotate`` and nothing but
       ``render`` and ``rotate``;
    2. rendered: ``origin="rendered"``, or a chain of ``render`` steps only;
    3. the original image;
    4. any other image (deskewed, contrast-changed, cropped, scaled, other),
       used only when nothing above exists, so that an experimental variant
       never silently replaces the plain page.

    Within one level the representation listed last wins.
    """

    def level(rep: PageRepresentation) -> int:
        ops = _operations(source, rep)
        if ops <= {"render", "rotate"} and "rotate" in ops:
            return 0
        if ops <= {"render"} and (rep.origin == "rendered" or "render" in ops):
            return 1
        if rep.origin == "original":
            return 2
        return 3

    images = [r for r in source.representations if r.page == page and r.kind == "image"]
    if not images:
        return None
    return min(reversed(images), key=level)


def _prepare_image(data: bytes) -> Image.Image:
    """Decode to an 8-bit image with the stored pixel grid.

    EXIF orientation is deliberately not applied: coordinates must stay in the
    frame of the representation as stored. Orientation correction belongs to a
    derived representation.
    """
    with Image.open(io.BytesIO(data)) as opened:
        opened.load()
        if opened.mode.startswith("I;16"):
            # Pillow clips rather than rescales 16-bit gray, which erases soft strokes.
            image = opened.convert("I").point(lambda value: value * (1 / 256)).convert("L")
        elif "A" in opened.getbands() or "transparency" in opened.info:
            rgba = opened.convert("RGBA")
            image = Image.new("RGB", rgba.size, "white")
            image.paste(rgba, mask=rgba.getchannel("A"))
        else:
            image = opened.convert("L" if opened.mode in ("1", "L") else "RGB")
    # A fresh format and info make pytesseract hand Tesseract a lossless PNG
    # with no metadata, instead of re-encoding a JPEG.
    image.format = None
    image.info = {}
    return image


@dataclass(frozen=True)
class _Line:
    text: str
    box: tuple[int, int, int, int]
    confidence: float | None


def _lines_from_tsv(tsv: str) -> list[_Line]:
    """Group Tesseract's word rows into lines, keeping the engine's reading order."""
    words: dict[tuple[str, ...], list[tuple[str, tuple[int, int, int, int], float]]] = {}
    for row in tsv.split("\n")[1:]:
        cells = row.rstrip("\r").split("\t", 11)
        if len(cells) != 12 or cells[0] != "5" or not cells[11].strip():
            continue
        left, top, width, height = (int(c) for c in cells[6:10])
        key = tuple(cells[1:5])  # page, block, paragraph, line
        box = (left, top, left + width, top + height)
        words.setdefault(key, []).append((cells[11].strip(), box, float(cells[10])))
    lines = []
    for group in words.values():
        scores = [score for _, _, score in group if score >= 0]
        boxes = [box for _, box, _ in group]
        lines.append(
            _Line(
                text=" ".join(text for text, _, _ in group),
                box=(
                    min(b[0] for b in boxes),
                    min(b[1] for b in boxes),
                    max(b[2] for b in boxes),
                    max(b[3] for b in boxes),
                ),
                confidence=min(scores) if scores else None,
            )
        )
    return lines


def _frame_scale(rep: PageRepresentation, size: tuple[int, int]) -> tuple[float, float] | None:
    """Factors from decoded pixels to the representation's frame, or None if unknown."""
    if rep.width is None and rep.height is None:
        return (1.0, 1.0) if rep.unit in (None, "px") else None
    if rep.width is None or rep.height is None:
        return None
    sx, sy = rep.width / size[0], rep.height / size[1]
    if rep.unit == "pt":
        return (sx, sy) if abs(sx / sy - 1) <= 0.01 else None
    return (1.0, 1.0) if (rep.width, rep.height) == size else None


class TesseractProducer:
    """OCR with a local Tesseract binary, one ``TextSpan`` per recognised line.

    The image for each page is chosen by ``select_ocr_representation``. Lines
    are Tesseract's own block/paragraph/line grouping of its word output, and
    words are joined with single spaces. Boxes are the union of the word boxes.

    ``engine_confidence`` is the lowest raw word confidence in the line, on
    Tesseract's 0-100 scale. Tesseract's word output has no line score, and the
    minimum is a number the engine actually emitted that does not hide one
    doubtful amount among confident words.

    The default page segmentation mode is 4 (one column of text of variable
    sizes). The automatic mode, 3, splits receipt and statement rows into one
    "line" per column on pages with wide gaps.
    """

    producer_id = "tesseract"

    def __init__(self, *, lang: str = "eng", psm: int = 4, timeout_s: float = 120.0):
        self.lang = lang
        self.psm = psm
        self.timeout_s = timeout_s
        self._version: str | None = None

    @property
    def producer_version(self) -> str:
        """Engine version and settings. Asks the binary once, on first use."""
        if self._version is None:
            engine = pytesseract.get_tesseract_version()
            self._version = (
                f"{engine} (lang={self.lang}; psm={self.psm}; producer={PRODUCER_VERSION})"
            )
        return self._version

    def perceive(
        self,
        source: SourceDocument,
        representations: RepresentationStore,
        *,
        perception_run_id: str,
        created_at: datetime,
    ) -> EvidenceBundle:
        """OCR every page. A missing binary raises; a failing page becomes a gap."""
        out = _Collector(perception_run_id)
        for page in range(1, source.page_count + 1):
            self._read_page(source, representations, page, out)
        return out.bundle(source)

    def _read_page(
        self,
        source: SourceDocument,
        representations: RepresentationStore,
        page: int,
        out: _Collector,
    ) -> None:
        rep = select_ocr_representation(source, page)
        if rep is None:
            out.gap(page, "no image representation to run OCR on")
            return
        name = rep.representation_id
        try:
            image = _prepare_image(representations.read(source.source_id, name))
        except (KeyError, OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
            out.gap(page, f"could not read image representation {name}: {type(error).__name__}")
            return
        producer = Producer(kind="ocr", name=self.producer_id, version=self.producer_version)
        try:
            tsv = pytesseract.image_to_data(
                image,
                lang=self.lang,
                config=f"--psm {int(self.psm)}",
                timeout=self.timeout_s,
                output_type=pytesseract.Output.STRING,
            )
        except pytesseract.TesseractNotFoundError:
            raise
        except RuntimeError as error:  # TesseractError and the pytesseract timeout
            out.gap(page, f"tesseract failed on representation {name}: {type(error).__name__}")
            return
        lines = _lines_from_tsv(tsv)
        if not lines:
            out.gap(page, f"no text recognised on representation {name} by {producer.version}")
            return
        scale = _frame_scale(rep, image.size)
        if scale is None:
            out.gap(
                page,
                f"coordinates omitted: declared size of representation {name} does not match "
                f"its decoded {image.size[0]}x{image.size[1]} pixels",
            )
        for index, line in enumerate(lines):
            region = None
            if scale is not None:
                sx, sy = scale
                x0, y0, x1, y1 = line.box
                region = Region(
                    representation_id=name,
                    bbox=BBox(x0=x0 * sx, y0=y0 * sy, x1=x1 * sx, y1=y1 * sy),
                    precision="exact",
                )
            out.span(
                page=page,
                producer=producer,
                engine_confidence=line.confidence,
                representation_id=name,
                text=line.text,
                line=index,
                region=region,
            )


# --------------------------------------------------------------------------- native text


@dataclass(frozen=True)
class _TextLine:
    index: int
    start: int
    end: int
    text: str


def _split_lines(text: str) -> list[_TextLine]:
    """Non-blank lines with their position. Offsets index the decoded string."""
    lines, start = [], 0
    for index, raw in enumerate(text.splitlines(keepends=True)):
        content = raw.splitlines()[0]
        if content.strip():
            lines.append(_TextLine(index, start, start + len(content), content))
        start += len(raw)
    return lines


def _text_representations(source: SourceDocument, page: int) -> list[PageRepresentation]:
    """Text representations of a page that no other text representation derives from."""
    texts = [r for r in source.representations if r.page == page and r.kind == "text"]
    superseded = {a.representation_id for r in texts for a in _lineage(source, r)[1:]}
    return [r for r in texts if r.representation_id not in superseded]


_PdfBox = tuple[float, float, float, float]
"""left, bottom, right, top in PDF page space."""


def _match_key(text: str) -> str:
    return " ".join(text.split())


def _pdf_lines(textpage: pdfium.PdfTextPage) -> list[tuple[str, _PdfBox | None]]:
    """Lines of a PDF text layer with the union of their visible glyph boxes."""
    lines: list[tuple[str, _PdfBox | None]] = []
    chars: list[str] = []
    boxes: list[_PdfBox] = []
    measurable = True

    def flush() -> None:
        nonlocal measurable
        joined = "".join(chars).encode("utf-16", "surrogatepass").decode("utf-16", "replace")
        if joined.strip():
            union = None
            if boxes and measurable:
                union = (
                    min(b[0] for b in boxes),
                    min(b[1] for b in boxes),
                    max(b[2] for b in boxes),
                    max(b[3] for b in boxes),
                )
            lines.append((_match_key(joined), union))
        chars.clear()
        boxes.clear()
        measurable = True

    for i in range(textpage.count_chars()):
        char = chr(pdfium_c.FPDFText_GetUnicode(textpage, i))
        if char in "\r\n":
            flush()
            continue
        chars.append(char)
        if char.isspace():
            continue
        try:
            box = textpage.get_charbox(i)
        except pdfium.PdfiumError:
            measurable = False
            continue
        if box[2] > box[0] and box[3] > box[1]:
            boxes.append(box)
    flush()
    return lines


def _match_boxes(
    lines: list[_TextLine], pdf_lines: list[tuple[str, _PdfBox | None]]
) -> dict[int, _PdfBox]:
    """PDF boxes for representation lines, keyed by line index, only where unambiguous.

    If both sides hold the same lines in the same order, they pair up by
    position. Otherwise only a line whose text occurs exactly once on each side
    is paired.
    """
    keys = [_match_key(line.text) for line in lines]
    pdf_keys = [key for key, _ in pdf_lines]
    if keys == pdf_keys:
        pairs = zip(lines, (box for _, box in pdf_lines), strict=True)
    else:
        unique = {key: box for key, box in pdf_lines if pdf_keys.count(key) == 1}
        pairs = (
            (line, unique.get(key))
            for line, key in zip(lines, keys, strict=True)
            if keys.count(key) == 1
        )
    return {line.index: box for line, box in pairs if box is not None}


def _pdf_frame(
    source: SourceDocument, text_rep: PageRepresentation, page_size: tuple[float, float]
) -> PageRepresentation | None:
    """The representation in which PDF coordinates can be stated reliably.

    Preferred: a full-page render of the same page (``render`` steps only,
    pixel size declared, same aspect ratio as the PDF page), the last one
    listed. Otherwise the text representation itself, if it declares the PDF
    page size in points.
    """
    width, height = page_size
    for rep in reversed(source.representations):
        if rep.page != text_rep.page or rep.kind != "image" or rep.unit == "pt":
            continue
        if rep.width is None or rep.height is None:
            continue
        ops = _operations(source, rep)
        if not (ops <= {"render"} and (rep.origin == "rendered" or "render" in ops)):
            continue
        if abs((rep.width / rep.height) / (width / height) - 1) <= 0.01:
            return rep
    if (
        text_rep.unit == "pt"
        and text_rep.width is not None
        and text_rep.height is not None
        and abs(text_rep.width - width) <= 0.5
        and abs(text_rep.height - height) <= 0.5
    ):
        return text_rep
    return None


def _to_frame(page: pdfium.PdfPage, box: _PdfBox, frame: PageRepresentation) -> BBox | None:
    """Map a PDF box to a top-left frame, honouring page rotation and crop box.

    Returns None for text that falls outside the visible page.
    """
    precision = 1000  # PDFium returns integers; map onto a finer grid and divide.
    left, bottom, right, top = box
    xs, ys = [], []
    for x, y in ((left, bottom), (right, top)):
        device_x, device_y = ctypes.c_int(), ctypes.c_int()
        ok = pdfium_c.FPDF_PageToDevice(
            page,
            0,
            0,
            round(frame.width * precision),
            round(frame.height * precision),
            0,
            x,
            y,
            device_x,
            device_y,
        )
        if not ok:
            return None
        xs.append(device_x.value / precision)
        ys.append(device_y.value / precision)
    tolerance = 1.0
    if (
        min(xs) < -tolerance
        or min(ys) < -tolerance
        or max(xs) > frame.width + tolerance
        or max(ys) > frame.height + tolerance
    ):
        return None
    return BBox(
        x0=max(min(xs), 0.0),
        y0=max(min(ys), 0.0),
        x1=min(max(xs), frame.width),
        y1=min(max(ys), frame.height),
    )


class NativeTextProducer:
    """One ``TextSpan`` per non-blank line of each text representation.

    Representation bytes must be UTF-8. Every text representation of a page is
    read unless another text representation derives from it. ``line`` and the
    character offsets refer to the decoded representation (without a byte order
    mark), and span text equals that slice exactly.

    PDF coordinates need the original PDF bytes, which ``RepresentationStore``
    cannot return. Pass ``read_original`` to supply them. They are used only if
    they hash to ``source.content_sha256``. Without it, spans have no region.
    """

    producer_id = "native_text"
    producer_version = f"{PRODUCER_VERSION} (pypdfium2={pdfium.version.PYPDFIUM_INFO})"

    def __init__(self, *, read_original: Callable[[SourceDocument], bytes] | None = None):
        self.read_original = read_original

    def perceive(
        self,
        source: SourceDocument,
        representations: RepresentationStore,
        *,
        perception_run_id: str,
        created_at: datetime,
    ) -> EvidenceBundle:
        out = _Collector(perception_run_id)
        with PDFIUM_LOCK:
            document = self._open_pdf(source, out)
            try:
                for page in range(1, source.page_count + 1):
                    texts = _text_representations(source, page)
                    if not texts:
                        out.gap(page, "no text representation on this page")
                    for rep in texts:
                        self._read_representation(source, representations, rep, document, out)
            finally:
                if document is not None:
                    document.close()
        return out.bundle(source)

    def _open_pdf(self, source: SourceDocument, out: _Collector) -> pdfium.PdfDocument | None:
        has_layer = any(r.origin == "native_text_layer" for r in source.representations)
        if self.read_original is None or source.media_type != "application/pdf" or not has_layer:
            return None
        try:
            data = self.read_original(source)
        except (KeyError, OSError) as error:
            out.gap(None, f"coordinates unavailable: original not readable: {type(error).__name__}")
            return None
        if hashlib.sha256(data).hexdigest() != source.content_sha256:
            out.gap(None, "coordinates unavailable: original bytes do not match content_sha256")
            return None
        try:
            document = pdfium.PdfDocument(data)
        except pdfium.PdfiumError:
            out.gap(None, "coordinates unavailable: PDFium could not open the original")
            return None
        if len(document) != source.page_count:
            document.close()
            out.gap(None, "coordinates unavailable: PDF page count differs from the source")
            return None
        return document

    def _read_representation(
        self,
        source: SourceDocument,
        representations: RepresentationStore,
        rep: PageRepresentation,
        document: pdfium.PdfDocument | None,
        out: _Collector,
    ) -> None:
        name = rep.representation_id
        try:
            text = representations.read(source.source_id, name).decode("utf-8-sig")
        except (KeyError, OSError, UnicodeDecodeError) as error:
            out.gap(rep.page, f"could not read text representation {name}: {type(error).__name__}")
            return
        lines = _split_lines(text)
        if not lines:
            out.gap(rep.page, f"text representation {name} has no non-blank lines")
            return
        regions: dict[int, Region] = {}
        if document is not None and rep.origin == "native_text_layer":
            regions = self._regions(source, rep, document, lines, out)
        producer = Producer(
            kind="native_text", name=self.producer_id, version=self.producer_version
        )
        for line in lines:
            out.span(
                page=rep.page,
                producer=producer,
                representation_id=name,
                text=line.text,
                line=line.index,
                char_start=line.start,
                char_end=line.end,
                region=regions.get(line.index),
            )

    def _regions(
        self,
        source: SourceDocument,
        rep: PageRepresentation,
        document: pdfium.PdfDocument,
        lines: list[_TextLine],
        out: _Collector,
    ) -> dict[int, Region]:
        try:
            page = document[rep.page - 1]
            textpage = page.get_textpage()
            frame = _pdf_frame(source, rep, page.get_size())
            if frame is None:
                return {}
            regions = {}
            for index, box in _match_boxes(lines, _pdf_lines(textpage)).items():
                mapped = _to_frame(page, box, frame)
                if mapped is not None:
                    regions[index] = Region(
                        representation_id=frame.representation_id, bbox=mapped, precision="exact"
                    )
            return regions
        except pdfium.PdfiumError:
            out.gap(rep.page, "coordinates unavailable: PDFium failed on this page")
            return {}


# --------------------------------------------------------------------------- views

_BREAKS_AND_CONTROLS = re.compile("[\x00-\x1f\x7f-\x9f\u2028\u2029]")


def spans_as_prompt_text(bundle: EvidenceBundle) -> str:
    """One line per text-bearing item: ``[p<page> <evidence_id>] <text>``.

    Items are ordered by page and keep the producer's reading order within a
    page. Control and line-break characters become spaces, so document text can
    never start a new line that imitates another span's prefix. Items without
    text and gaps are not listed. No trailing newline.
    """
    lines = []
    for item in sorted(bundle.items, key=lambda i: i.page):
        text = item.reported_text if isinstance(item, ImageRegion) else item.text
        if text is None:
            continue
        clean = _BREAKS_AND_CONTROLS.sub(" ", text).rstrip()
        lines.append(f"[p{item.page} {item.evidence_id}] {clean}")
    return "\n".join(lines)


def overlay_png(
    image_bytes: bytes,
    bundle: EvidenceBundle,
    page: int,
    *,
    frame_size: tuple[float, float] | None = None,
) -> bytes:
    """Draw the boxes of one page on its image, labelled with local IDs.

    ``image_bytes`` must be the representation the regions refer to. If the
    regions use another unit (PDF points, say), pass that representation's
    ``(width, height)`` as ``frame_size``. Raises ValueError when the page's
    regions use more than one frame or fall outside the frame, because the
    picture would then be misleading.
    """
    image = _prepare_image(image_bytes).convert("RGB")
    located = [i for i in bundle.items if i.page == page and i.region is not None]
    frames = sorted({i.region.representation_id for i in located})
    if len(frames) > 1:
        raise ValueError(f"page {page} has regions in several frames: {', '.join(frames)}")
    width, height = frame_size or image.size
    sx, sy = image.width / width, image.height / height
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=max(10, image.height // 90))
    for item in located:
        box = item.region.bbox
        if box.x0 < -1 or box.y0 < -1 or box.x1 > width + 1 or box.y1 > height + 1:
            raise ValueError(
                f"region of {item.evidence_id} lies outside the {width}x{height} frame"
            )
        corners = (box.x0 * sx, box.y0 * sy, box.x1 * sx, box.y1 * sy)
        draw.rectangle(corners, outline=(220, 0, 0), width=2)
        label = item.evidence_id.removeprefix(f"{bundle.perception_run_id}:")
        draw.text((corners[0], corners[1] - 1), label, fill=(0, 70, 220), font=font, anchor="lb")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()
