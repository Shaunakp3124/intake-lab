"""Files to ``SourceDocument`` plus stored page representations.

Nothing here reads a clock or generates an ID: ``source_id`` and
``received_at`` are passed in. Everything is parsed and validated in memory
before the first write, so a rejected file leaves no document behind.

Representation conventions (``PageRepresentation`` carries no media type):

* image, ``original``: the source bytes, in the source's ``media_type``. Width
  and height are the stored pixel grid, before any EXIF orientation.
* image, ``rendered`` or ``derived``: always PNG.
* text, any origin: UTF-8 with ``\\n`` line endings.

Image representations of one page are listed from the original to the most
derived, so the last image listed for a page is the one to show a reader.

IDs: ``p<n>-image``, ``p<n>-image-oriented``, ``p<n>-image-png``, ``p<n>-text``.

Nothing is fetched. Links in documents and emails are never followed.
"""

import io
import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from email import errors as email_errors
from email import policy
from email.message import EmailMessage
from email.parser import BytesHeaderParser, BytesParser
from html.parser import HTMLParser
from pathlib import Path
from typing import Literal

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import Image, ImageOps

from intake_engine.runtime import PDFIUM_LOCK
from intake_engine.schema import EmailEnvelope, PageRepresentation, SourceDocument, Transform
from intake_engine.store import LocalStore, blob_ref, sha256_hex

DEFAULT_DPI = 200
DEFAULT_MAX_BYTES = 20 * 1024 * 1024
DEFAULT_MAX_PAGES = 50
DEFAULT_MAX_PIXELS = 40_000_000
"""Per page. A letter page at 600 dpi is about 34 million pixels."""

IngestErrorCode = Literal[
    "unreadable_file",
    "empty",
    "too_large",
    "too_many_pages",
    "unsupported_type",
    "encrypted",
    "corrupt",
    "undecodable",
]


class IngestError(Exception):
    """A source that cannot be ingested. No document was produced."""

    def __init__(self, code: IngestErrorCode, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class _Limits:
    dpi: int
    max_pages: int
    max_pixels: int


@dataclass
class _Parsed:
    media_type: str
    page_count: int
    representations: list[PageRepresentation]
    blobs: list[bytes]
    email: EmailEnvelope | None = None


# --------------------------------------------------------------------------- entry points


def ingest_file(
    path: Path,
    store: LocalStore,
    *,
    source_id: str,
    received_at: datetime,
    dpi: int = DEFAULT_DPI,
    max_bytes: int = DEFAULT_MAX_BYTES,
    max_pages: int = DEFAULT_MAX_PAGES,
    max_pixels: int = DEFAULT_MAX_PIXELS,
) -> SourceDocument:
    path = Path(path)
    data = None
    try:
        if path.is_file():
            with path.open("rb") as stream:
                data = stream.read(max_bytes + 1)
    except OSError:
        data = None
    if data is None:
        raise IngestError("unreadable_file", "not a readable regular file")
    return ingest_bytes(
        data,
        store,
        filename=path.name,
        source_id=source_id,
        received_at=received_at,
        dpi=dpi,
        max_bytes=max_bytes,
        max_pages=max_pages,
        max_pixels=max_pixels,
    )


def ingest_bytes(
    data: bytes,
    store: LocalStore,
    *,
    filename: str,
    source_id: str,
    received_at: datetime,
    dpi: int = DEFAULT_DPI,
    max_bytes: int = DEFAULT_MAX_BYTES,
    max_pages: int = DEFAULT_MAX_PAGES,
    max_pixels: int = DEFAULT_MAX_PIXELS,
) -> SourceDocument:
    """Validate ``data``, build its representations, store them and return the document.

    ``filename`` is used for display and as a hint where content alone cannot
    decide (plain text has no signature). ``dpi`` applies to PDF rendering.
    """
    if not 36 <= dpi <= 600:
        raise ValueError("dpi must be between 36 and 600")
    data = bytes(data)
    if not data:
        raise IngestError("empty", "the file is empty")
    if len(data) > max_bytes:
        raise IngestError("too_large", f"the file exceeds the limit of {max_bytes} bytes")

    name = _display_filename(filename)
    limits = _Limits(dpi=dpi, max_pages=max_pages, max_pixels=max_pixels)
    parsed = _parse(data, Path(name).suffix.lower(), limits)
    if parsed.page_count > max_pages:
        raise IngestError("too_many_pages", f"the file exceeds the limit of {max_pages} pages")

    digest = sha256_hex(data)
    source = SourceDocument(
        source_id=source_id,
        content_sha256=digest,
        display_filename=name,
        media_type=parsed.media_type,
        byte_size=len(data),
        page_count=parsed.page_count,
        received_at=received_at,
        original_ref=blob_ref(digest),
        representations=parsed.representations,
        email=parsed.email,
    )
    store.put_source(source, [data, *parsed.blobs])
    return source


def _display_filename(filename: str) -> str:
    """The last path component without control or formatting characters."""
    base = re.split(r"[\\/]", filename)[-1]
    base = "".join(c for c in base if not unicodedata.category(c).startswith("C")).strip()
    if base in ("", ".", ".."):
        return "unnamed"
    if len(base) > 128:
        suffix = Path(base).suffix[:16]
        base = base[: 128 - len(suffix)] + suffix
    return base


# --------------------------------------------------------------------------- type detection

_IMAGE_TYPES = {
    "PNG": "image/png",
    "JPEG": "image/jpeg",
    "WEBP": "image/webp",
    "TIFF": "image/tiff",
}
_BINARY_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}
_TEXT_SUFFIXES = {".txt", ".text", ".md", ".markdown"}
_FOREIGN_SIGNATURES = (
    b"PK\x03\x04",  # zip, including office documents
    b"GIF87a",
    b"GIF89a",
    b"\xd0\xcf\x11\xe0",  # legacy office
    b"\x1f\x8b",  # gzip
)
_EMAIL_HEADERS = {
    "from",
    "to",
    "subject",
    "date",
    "message-id",
    "received",
    "mime-version",
    "content-type",
    "return-path",
    "delivered-to",
}
_HEADER_LINE = re.compile(rb"(From |[!-9;-~]+[ \t]*:)")


def _image_format(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if data.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "WEBP"
    if data[:4] in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"):
        return "TIFF"
    return None


def _decode_text(data: bytes) -> str | None:
    """UTF-8, or UTF-16 when marked. None when the bytes are not text."""
    encoding = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    try:
        text = data.decode(encoding)
    except UnicodeError:
        return None
    return None if "\x00" in text else text


def _header_names(data: bytes) -> set[str]:
    data = data.removeprefix(b"\xef\xbb\xbf")
    if not _HEADER_LINE.match(data):
        return set()
    message = BytesHeaderParser(policy=policy.compat32).parsebytes(data)
    return {name.lower() for name in message.keys()}


def _parse(data: bytes, suffix: str, limits: _Limits) -> _Parsed:
    if data.startswith(b"%PDF-") or (suffix == ".pdf" and b"%PDF-" in data[:1024]):
        return _parse_pdf(data, limits)
    image_format = _image_format(data)
    if image_format:
        return _parse_image(data, image_format, limits)
    if data.startswith(_FOREIGN_SIGNATURES):
        raise IngestError("unsupported_type", "this file format is not supported")
    if suffix in _BINARY_SUFFIXES:
        raise IngestError("corrupt", f"the content is not a valid {suffix} file")

    if suffix == ".eml":
        # Mail may carry 8-bit parts in other charsets, so it need not be UTF-8 as a whole.
        if b"\x00" in data or not _header_names(data) & _EMAIL_HEADERS:
            raise IngestError("corrupt", "the content is not an email message")
        return _parse_email(data)

    text = _decode_text(data)
    if text is None:
        if suffix in _TEXT_SUFFIXES:
            raise IngestError("undecodable", "the file is not UTF-8 or marked UTF-16 text")
        raise IngestError("unsupported_type", "this file format is not supported")
    names = _header_names(data)
    if "from" in names and names & {"mime-version", "message-id", "received"}:
        return _parse_email(data)
    if suffix and suffix not in _TEXT_SUFFIXES:
        raise IngestError("unsupported_type", f"text files of type {suffix} are not supported")
    return _parse_text(data, text, suffix)


# --------------------------------------------------------------------------- shared helpers


def _representation(rep_id: str, data: bytes, **fields) -> PageRepresentation:
    return PageRepresentation(representation_id=rep_id, content_sha256=sha256_hex(data), **fields)


def _lf(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _png_bytes(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _check_pixels(width: float, height: float, limits: _Limits, page: int) -> None:
    if width * height > limits.max_pixels:
        raise IngestError(
            "too_large", f"page {page} exceeds the limit of {limits.max_pixels} pixels"
        )


# --------------------------------------------------------------------------- PDF


def _parse_pdf(data: bytes, limits: _Limits) -> _Parsed:
    with PDFIUM_LOCK:
        try:
            document = pdfium.PdfDocument(data)
        except pdfium.PdfiumError as error:
            if error.err_code in (pdfium_c.FPDF_ERR_PASSWORD, pdfium_c.FPDF_ERR_SECURITY):
                raise IngestError("encrypted", "the PDF is encrypted") from None
            if _load_sets_no_error(data, error.err_code):  # it parsed, but holds no page
                raise IngestError("empty", "the PDF has no pages") from None
            raise IngestError("corrupt", "the PDF cannot be opened") from None
        try:
            return _read_pdf(document, limits)
        except pdfium.PdfiumError:
            raise IngestError("corrupt", "a page of the PDF cannot be read") from None
        finally:
            document.close()


def _load_sets_no_error(data: bytes, seen_code: int) -> bool:
    """True when PDFium refuses the document without reporting an error.

    PDFium does that for a well-formed PDF with no pages. Its last-error value is
    process-wide and is not cleared by a later load, so the code seen after such a
    refusal is whatever an earlier file left behind. To tell the cases apart, plant
    a known different code, load again, and see whether the planted code survives.
    Call with PDFIUM_LOCK held.
    """
    if seen_code == pdfium_c.FPDF_ERR_SUCCESS:
        return True
    if seen_code == pdfium_c.FPDF_ERR_FORMAT:
        planted = pdfium_c.FPDF_ERR_FILE
        pdfium_c.FPDF_LoadDocument(b"/nonexistent/intake-engine-sentinel.pdf", None)
    else:
        planted = pdfium_c.FPDF_ERR_FORMAT
        pdfium_c.FPDF_LoadMemDocument64(b"not a pdf", 9, None)
    if pdfium_c.FPDF_GetLastError() != planted:
        return False  # the sentinel did not behave as expected; make no claim
    try:
        pdfium.PdfDocument(data).close()
    except pdfium.PdfiumError as error:
        return error.err_code == planted
    return False


def _read_pdf(document: pdfium.PdfDocument, limits: _Limits) -> _Parsed:
    page_count = len(document)
    if page_count > limits.max_pages:
        raise IngestError(
            "too_many_pages", f"the PDF exceeds the limit of {limits.max_pages} pages"
        )
    document.init_forms()  # so that filled form fields appear in the rendering

    representations: list[PageRepresentation] = []
    blobs: list[bytes] = []
    scale = limits.dpi / 72
    for index in range(page_count):
        number = index + 1
        page = document[index]
        try:
            width_pt, height_pt = page.get_size()
            if not (width_pt > 0 and height_pt > 0):
                raise IngestError("corrupt", f"page {number} has no area")
            _check_pixels(math.ceil(width_pt * scale), math.ceil(height_pt * scale), limits, number)
            bitmap = page.render(scale=scale)
            try:
                image = bitmap.to_pil()
                png = _png_bytes(image)
                width_px, height_px = image.size
            finally:
                bitmap.close()
            render = Transform(
                op="render",
                params={
                    "renderer": f"pdfium {pdfium.version.PDFIUM_INFO}",
                    "dpi": str(limits.dpi),
                    "page_rotation": str(page.get_rotation()),
                },
            )
            representations.append(
                _representation(
                    f"p{number}-image",
                    png,
                    page=number,
                    kind="image",
                    origin="rendered",
                    width=width_px,
                    height=height_px,
                    unit="px",
                    transforms=[render],
                )
            )
            blobs.append(png)

            textpage = page.get_textpage()
            try:
                text = _lf(textpage.get_text_bounded()).replace("\x00", "")
            finally:
                textpage.close()
            if text.strip():
                encoded = text.encode("utf-8", "replace")
                representations.append(
                    _representation(
                        f"p{number}-text",
                        encoded,
                        page=number,
                        kind="text",
                        origin="native_text_layer",
                        width=width_pt,
                        height=height_pt,
                        unit="pt",
                    )
                )
                blobs.append(encoded)
        finally:
            page.close()
    return _Parsed("application/pdf", page_count, representations, blobs)


# --------------------------------------------------------------------------- images

_ORIENTATION_TAG = 0x0112
_ORIENTATION_STEPS = {
    # EXIF value: (op, clockwise degrees applied after any mirroring, mirrored left-right)
    2: ("other", 0, True),
    3: ("rotate", 180, False),
    4: ("other", 180, True),
    5: ("rotate", 270, True),
    6: ("rotate", 90, False),
    7: ("rotate", 90, True),
    8: ("rotate", 270, False),
}
_PNG_MODES = {"1", "L", "LA", "I", "I;16", "P", "RGB", "RGBA"}


def _parse_image(data: bytes, image_format: str, limits: _Limits) -> _Parsed:
    try:
        with Image.open(io.BytesIO(data), formats=[image_format]) as image:
            return _read_image(data, image, image_format, limits)
    except IngestError:
        raise
    except Image.DecompressionBombError:
        raise IngestError("too_large", "the image has too many pixels") from None
    except Exception:
        # Pillow's decoders raise many unrelated exception types on damaged input.
        raise IngestError("corrupt", f"the {image_format} image cannot be decoded") from None


def _read_image(data: bytes, image: Image.Image, image_format: str, limits: _Limits) -> _Parsed:
    frames = getattr(image, "n_frames", 1)
    if image_format == "JPEG":
        frames = 1  # extra JPEG frames are camera previews or depth maps, not pages
    elif image_format != "TIFF" and frames > 1:
        raise IngestError("unsupported_type", "animated images are not documents")
    if frames > limits.max_pages:
        raise IngestError(
            "too_many_pages", f"the image exceeds the limit of {limits.max_pages} pages"
        )

    representations: list[PageRepresentation] = []
    blobs: list[bytes] = []
    for index in range(frames):
        number = index + 1
        if image_format == "TIFF":
            image.seek(index)
        width, height = image.size
        _check_pixels(width, height, limits, number)

        if image_format == "TIFF":
            # Pillow reports the oriented size and applies the orientation while loading.
            orientation = image.tag_v2.get(_ORIENTATION_TAG)
            if orientation in (5, 6, 7, 8):
                width, height = height, width
            image.load()
            view = image
        else:
            image.load()
            orientation = image.getexif().get(_ORIENTATION_TAG)
            view = ImageOps.exif_transpose(image) if orientation in _ORIENTATION_STEPS else image

        steps: list[Transform] = []
        if orientation in _ORIENTATION_STEPS:
            op, degrees, mirrored = _ORIENTATION_STEPS[orientation]
            steps.append(
                Transform(
                    op=op,
                    params={
                        "reason": "exif_orientation",
                        "exif_orientation": str(orientation),
                        "mirror_left_right": str(mirrored).lower(),
                        "degrees_clockwise": str(degrees),
                    },
                )
            )

        if frames > 1:
            png, size, mode_steps = _normalised_png(view)
            render = Transform(op="render", params={"frame": str(index), "format": "png"})
            representations.append(
                _representation(
                    f"p{number}-image",
                    png,
                    page=number,
                    kind="image",
                    origin="rendered",
                    width=size[0],
                    height=size[1],
                    unit="px",
                    transforms=[render, *steps, *mode_steps],
                )
            )
            blobs.append(png)
            continue

        original = _representation(
            "p1-image",
            data,
            page=1,
            kind="image",
            origin="original",
            width=width,
            height=height,
            unit="px",
        )
        representations.append(original)
        if steps or image_format == "TIFF":
            png, size, mode_steps = _normalised_png(view)
            if image_format == "TIFF":
                mode_steps.append(Transform(op="other", params={"name": "convert_to_png"}))
            representations.append(
                _representation(
                    "p1-image-oriented" if steps else "p1-image-png",
                    png,
                    page=1,
                    kind="image",
                    origin="derived",
                    width=size[0],
                    height=size[1],
                    unit="px",
                    derived_from="p1-image",
                    transforms=[*steps, *mode_steps],
                )
            )
            blobs.append(png)
    return _Parsed(_IMAGE_TYPES[image_format], frames, representations, blobs)


def _normalised_png(image: Image.Image) -> tuple[bytes, tuple[int, int], list[Transform]]:
    """Encode as PNG without metadata, so no viewer can apply the orientation twice."""
    steps: list[Transform] = []
    if image.mode in _PNG_MODES:
        clean = image.copy()
    else:
        clean = image.convert("RGB")
        steps.append(
            Transform(op="other", params={"name": "convert_mode", "from": image.mode, "to": "RGB"})
        )
    clean.info = {k: v for k, v in clean.info.items() if k == "transparency"}
    return _png_bytes(clean), clean.size, steps


# --------------------------------------------------------------------------- text and email


def _text_page(
    data: bytes, text: str, transforms: list[Transform]
) -> tuple[PageRepresentation, bytes]:
    encoded = text.encode("utf-8", "replace")
    representation = _representation(
        "p1-text",
        encoded,
        page=1,
        kind="text",
        origin="original" if encoded == data else "native_text_layer",
        transforms=[] if encoded == data else transforms,
    )
    return representation, encoded


def _parse_text(data: bytes, text: str, suffix: str) -> _Parsed:
    text = _lf(text)
    if not text.strip():
        raise IngestError("empty", "the text file holds only whitespace")
    step = Transform(op="other", params={"name": "decode_text", "to": "utf-8", "newlines": "lf"})
    representation, encoded = _text_page(data, text, [step])
    media_type = "text/markdown" if suffix in (".md", ".markdown") else "text/plain"
    return _Parsed(media_type, 1, [representation], [encoded])


_STRUCTURE_DEFECTS = (
    email_errors.NoBoundaryInMultipartDefect,
    email_errors.StartBoundaryNotFoundDefect,
    email_errors.CloseBoundaryNotFoundDefect,
    email_errors.MultipartInvariantViolationDefect,
)
_BASE64_DEFECTS = (
    email_errors.InvalidBase64CharactersDefect,
    email_errors.InvalidBase64LengthDefect,
    email_errors.InvalidBase64PaddingDefect,
)


def _parse_email(data: bytes) -> _Parsed:
    data_without_bom = data.removeprefix(b"\xef\xbb\xbf")
    try:
        message = BytesParser(policy=policy.default).parsebytes(data_without_bom)
        for part in message.walk():
            if any(isinstance(defect, _STRUCTURE_DEFECTS) for defect in part.defects):
                raise IngestError("corrupt", "the email's MIME structure is damaged or truncated")
        chosen, text = _email_body(message)
        omitted = [
            part.get_content_type()
            for part in message.walk()
            if part is not chosen
            and (not part.is_multipart() or part.get_content_maintype() == "message")
        ]
    except IngestError:
        raise
    except Exception:
        # The standard parser can fail in unexpected ways on malformed mail.
        raise IngestError("corrupt", "the email cannot be parsed") from None

    params = {"name": "email_body", "part": chosen.get_content_type(), "newlines": "lf"}
    if omitted:
        # Attachments and alternative bodies are not ingested. Say so on the record.
        params["omitted_parts"] = ",".join(omitted)
    representation, encoded = _text_page(data, text, [Transform(op="other", params=params)])
    return _Parsed("message/rfc822", 1, [representation], [encoded], _envelope(message))


def _email_body(message: EmailMessage) -> tuple[EmailMessage, str]:
    """The plain-text body, or the HTML body with its markup removed."""
    for kind in ("plain", "html"):
        part = message.get_body(preferencelist=(kind,))
        if part is None:
            continue
        text = _lf(_decode_part(part))
        if kind == "html":
            text = _strip_html(text)
        if text.strip():
            return part, text
    raise IngestError("empty", "the email has no readable text body; attachments are not ingested")


def _decode_part(part: EmailMessage) -> str:
    payload = part.get_payload(decode=True) or b""
    if any(isinstance(defect, _BASE64_DEFECTS) for defect in part.defects):
        raise IngestError("corrupt", "an email body is not valid base64")
    declared = part.get_content_charset()
    # Undeclared and "us-ascii" bodies often carry UTF-8. Never substitute characters:
    # a silently replaced currency symbol would change what the document says.
    candidates = ["utf-8"] if declared in (None, "us-ascii") else [declared, "utf-8"]
    for charset in candidates:
        try:
            text = payload.decode(charset)
        except (LookupError, UnicodeError):
            continue
        if "\x00" not in text:
            return text
    raise IngestError("undecodable", "an email body does not match its character set")


def _header(message: EmailMessage, name: str):
    """A parsed header, accepting unencoded UTF-8. None when absent or unparseable."""
    for key, raw in message.raw_items():
        if key.lower() == name:
            try:
                text = str(raw).encode("utf-8", "surrogateescape").decode("utf-8", "replace")
                return policy.default.header_factory(key, "".join(text.splitlines()))
            except Exception:
                return None
    return None


def _envelope(message: EmailMessage) -> EmailEnvelope:
    def printable(value: object) -> str:
        return str(value).encode("utf-8", "replace").decode("utf-8").strip()

    def text_of(name: str) -> str | None:
        header = _header(message, name)
        return (printable(header) or None) if header is not None else None

    recipients: list[str] = []
    for name in ("to", "cc"):
        header = _header(message, name)
        if header is not None:
            recipients.extend(printable(address) for address in getattr(header, "addresses", ()))

    sent_at = None
    date_header = _header(message, "date")
    moment = getattr(date_header, "datetime", None)
    # A date without a known offset stays unknown rather than being assumed.
    if moment is not None and moment.utcoffset() is not None:
        try:
            sent_at = moment.astimezone(UTC)
        except (OverflowError, ValueError):
            sent_at = None

    return EmailEnvelope(
        sender=text_of("from"),
        recipients=recipients,
        subject=text_of("subject"),
        sent_at=sent_at,
    )


class _TextFromHtml(HTMLParser):
    _SKIPPED = {"script", "style", "template", "title"}
    _BLOCKS = {
        "address",
        "article",
        "blockquote",
        "br",
        "caption",
        "div",
        "footer",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hr",
        "li",
        "ol",
        "p",
        "pre",
        "section",
        "table",
        "tr",
        "ul",
    }

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.pieces: list[str] = []
        self._skipping = 0
        self._preformatted = 0

    def handle_starttag(self, tag, attrs):
        if tag == "pre":
            self._preformatted += 1
        if tag in self._SKIPPED:
            self._skipping += 1
        elif tag in self._BLOCKS:
            self.pieces.append("\n")
        elif tag in ("td", "th"):
            self.pieces.append("\t")

    def handle_endtag(self, tag):
        if tag == "pre":
            self._preformatted = max(0, self._preformatted - 1)
        if tag in self._SKIPPED:
            self._skipping = max(0, self._skipping - 1)
        elif tag in self._BLOCKS:
            self.pieces.append("\n")

    def handle_data(self, data):
        if not self._skipping:
            self.pieces.append(data if self._preformatted else re.sub(r"\s+", " ", data))


def _strip_html(markup: str) -> str:
    """Text content only. Attributes, including link and image targets, are dropped.

    Styling is not evaluated, so text hidden by CSS is kept.
    """
    parser = _TextFromHtml()
    parser.feed(markup)
    parser.close()
    lines = []
    for line in "".join(parser.pieces).split("\n"):
        cells = [" ".join(cell.split()) for cell in line.split("\t")]
        joined = "\t".join(cell for cell in cells if cell)
        if joined:
            lines.append(joined)
    return "\n".join(lines)
