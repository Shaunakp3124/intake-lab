"""Ingest tests. Every input is synthetic and generated here."""

import io
import socket
from datetime import UTC, datetime
from email.message import EmailMessage

import pypdfium2 as pdfium
import pytest
from PIL import Image

from intake_engine.ingest import IngestError, ingest_bytes, ingest_file
from intake_engine.store import LocalStore, sha256_hex

RECEIVED = datetime(2026, 3, 14, 12, 0, tzinfo=UTC)
RED = (255, 0, 0)


# --------------------------------------------------------------------------- builders


def build_pdf(pages: list[str | None], *, size=(300, 400), encrypted=False) -> bytes:
    """A minimal PDF. A string page has a text layer; ``None`` is drawing only."""
    objects: dict[int, bytes] = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    }
    kids = []
    number = 4
    for text in pages:
        if text is None:
            content = b"0 0 0 rg 20 20 100 40 re f"
        else:
            lines = [
                f"BT /F1 14 Tf 20 {size[1] - 40 - 20 * i} Td ({line}) Tj ET"
                for i, line in enumerate(text.split("\n"))
            ]
            content = "\n".join(lines).encode("ascii")
        objects[number] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {size[0]} {size[1]}] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {number + 1} 0 R >>"
        ).encode()
        objects[number + 1] = b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content)
        kids.append(f"{number} 0 R")
        number += 2
    objects[2] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>".encode()
    trailer = "/Root 1 0 R"
    if encrypted:
        # A standard security handler whose password entries match no empty password.
        objects[number] = (
            f"<< /Filter /Standard /V 1 /R 2 /P -4 /O <{'11' * 32}> /U <{'22' * 32}> >>"
        ).encode()
        trailer += f" /Encrypt {number} 0 R /ID [<{'33' * 16}> <{'33' * 16}>]"

    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for key in sorted(objects):
        offsets[key] = len(out)
        out += b"%d 0 obj\n%s\nendobj\n" % (key, objects[key])
    start = len(out)
    count = max(objects) + 1
    out += b"xref\n0 %d\n0000000000 65535 f \n" % count
    for key in range(1, count):
        if key in offsets:
            out += b"%010d 00000 n \n" % offsets[key]
        else:
            out += b"0000000000 65535 f \n"
    out += f"trailer\n<< /Size {count} {trailer} >>\nstartxref\n{start}\n%%EOF\n".encode()
    return bytes(out)


def marked_image(size=(40, 20), mode="RGB") -> Image.Image:
    """White with a red block in the top-left corner, so every orientation differs."""
    image = Image.new("RGB", size, "white")
    image.paste(RED, (0, 0, 12, 6))
    return image.convert(mode)


def encode(image: Image.Image, fmt: str, *, orientation: int | None = None, **options) -> bytes:
    if orientation is not None:
        exif = Image.Exif()
        exif[0x0112] = orientation
        options["exif"] = exif
    buffer = io.BytesIO()
    image.save(buffer, fmt, **options)
    return buffer.getvalue()


def simple_email(body="Total paid: 12.50 EUR\n") -> EmailMessage:
    message = EmailMessage()
    message["From"] = "Corner Shop <till@shop.example>"
    message["To"] = "books@client.example, Second <second@client.example>"
    message["Cc"] = "copy@client.example"
    message["Subject"] = "Your receipt – café"
    message["Date"] = "Sat, 14 Mar 2026 09:30:00 +0100"
    message["Message-ID"] = "<synthetic-1@shop.example>"
    message.set_content(body)
    return message


@pytest.fixture
def store(tmp_path):
    return LocalStore(tmp_path / "store")


def ingest(store, data, filename, source_id="src-1", **options):
    return ingest_bytes(
        data, store, filename=filename, source_id=source_id, received_at=RECEIVED, **options
    )


def stored_files(store):
    return [p for p in store.root.rglob("*") if p.is_file()]


def open_png(store, source, representation_id) -> Image.Image:
    image = Image.open(io.BytesIO(store.read(source.source_id, representation_id)))
    assert image.format == "PNG"
    return image


def rep_ids(source):
    return [r.representation_id for r in source.representations]


def text_of(store, source, representation_id="p1-text") -> str:
    return store.read(source.source_id, representation_id).decode("utf-8")


# --------------------------------------------------------------------------- PDF


def test_pdf_with_a_text_layer(store):
    data = build_pdf(["Synthetic Mart\nTotal 4.50"])
    source = ingest(store, data, "receipt.pdf")

    assert source.media_type == "application/pdf"
    assert (source.page_count, source.byte_size) == (1, len(data))
    assert source.content_sha256 == sha256_hex(data)
    assert source.received_at == RECEIVED
    assert store.get_bytes(source.original_ref) == data
    assert store.get_source("src-1") == source

    image, text = source.representations
    assert (image.representation_id, image.kind, image.origin) == ("p1-image", "image", "rendered")
    assert (image.width, image.height, image.unit) == (834, 1112, "px")
    assert image.transforms[0].op == "render"
    assert image.transforms[0].params["dpi"] == "200"
    assert open_png(store, source, "p1-image").size == (834, 1112)

    assert (text.representation_id, text.origin) == ("p1-text", "native_text_layer")
    assert (text.width, text.height, text.unit) == (300, 400, "pt")
    content = text_of(store, source)
    assert "Synthetic Mart" in content and "Total 4.50" in content
    assert "\r" not in content
    for representation in source.representations:
        stored = store.read("src-1", representation.representation_id)
        assert sha256_hex(stored) == representation.content_sha256


def test_pdf_without_a_text_layer_has_only_an_image(store):
    source = ingest(store, build_pdf([None]), "scan.pdf")
    assert rep_ids(source) == ["p1-image"]
    # The drawing is really rendered.
    assert open_png(store, source, "p1-image").convert("L").getextrema() == (0, 255)


def test_multi_page_pdf(store):
    source = ingest(store, build_pdf(["First page", None, "Third page"]), "statement.pdf")
    assert source.page_count == 3
    assert rep_ids(source) == ["p1-image", "p1-text", "p2-image", "p3-image", "p3-text"]
    assert [r.page for r in source.representations] == [1, 1, 2, 3, 3]
    assert "Third page" in text_of(store, source, "p3-text")


def test_pdf_dpi_sets_the_rendered_size(store):
    source = ingest(store, build_pdf([None]), "scan.pdf", dpi=72)
    assert open_png(store, source, "p1-image").size == (300, 400)


def test_ingest_is_deterministic(tmp_path):
    data = build_pdf(["Synthetic Mart", None])
    first = ingest(LocalStore(tmp_path / "a"), data, "x.pdf")
    second = ingest(LocalStore(tmp_path / "b"), data, "x.pdf")
    assert first == second


def test_pdf_is_recognised_by_content_whatever_its_name(store):
    source = ingest(store, build_pdf(["Hello"]), "notes.txt")
    assert source.media_type == "application/pdf"


# --------------------------------------------------------------------------- images


@pytest.mark.parametrize(
    ("fmt", "filename", "media_type"),
    [
        ("PNG", "a.png", "image/png"),
        ("JPEG", "a.jpg", "image/jpeg"),
        ("WEBP", "a.webp", "image/webp"),
    ],
)
def test_upright_image_keeps_only_the_original(store, fmt, filename, media_type):
    data = encode(marked_image(), fmt)
    source = ingest(store, data, filename)
    assert source.media_type == media_type
    (rep,) = source.representations
    assert (rep.representation_id, rep.origin, rep.width, rep.height) == (
        "p1-image",
        "original",
        40,
        20,
    )
    assert store.read("src-1", "p1-image") == data


def test_orientation_one_adds_nothing(store):
    source = ingest(store, encode(marked_image(), "JPEG", orientation=1), "a.jpg")
    assert rep_ids(source) == ["p1-image"]


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_exif_rotation_becomes_a_derived_representation(store, fmt):
    data = encode(marked_image(), fmt, orientation=6)
    source = ingest(store, data, f"photo.{fmt.lower()}")

    original, derived = source.representations
    assert store.read("src-1", "p1-image") == data
    assert (original.width, original.height) == (40, 20)
    assert (derived.representation_id, derived.origin) == ("p1-image-oriented", "derived")
    assert derived.derived_from == "p1-image"
    assert (derived.width, derived.height) == (20, 40)
    (step,) = derived.transforms
    assert step.op == "rotate"
    assert step.params["exif_orientation"] == "6"
    assert step.params["degrees_clockwise"] == "90"

    upright = open_png(store, source, "p1-image-oriented")
    assert upright.size == (20, 40)
    assert upright.getexif().get(0x0112) is None
    red, green, blue = upright.convert("RGB").getpixel((17, 2))  # top-right after turning
    assert red > 200 and green < 60 and blue < 60


@pytest.mark.parametrize("orientation", range(2, 9))
def test_recorded_transform_reproduces_the_derived_pixels(store, orientation):
    image = marked_image()
    source = ingest(store, encode(image, "PNG", orientation=orientation), "a.png")
    params = source.representations[1].transforms[0].params

    expected = image
    if params["mirror_left_right"] == "true":
        expected = expected.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    expected = expected.rotate(-int(params["degrees_clockwise"]), expand=True)
    actual = open_png(store, source, "p1-image-oriented").convert("RGB")
    assert actual.size == expected.size
    assert actual.tobytes() == expected.tobytes()


def test_tiff_keeps_the_original_and_adds_a_png(store):
    data = encode(marked_image(), "TIFF")
    source = ingest(store, data, "scan.tiff")
    assert source.media_type == "image/tiff"
    assert rep_ids(source) == ["p1-image", "p1-image-png"]
    assert store.read("src-1", "p1-image") == data
    assert open_png(store, source, "p1-image-png").size == (40, 20)


def test_rotated_tiff_is_oriented_exactly_once(store):
    source = ingest(store, encode(marked_image(), "TIFF", orientation=6), "scan.tif")
    original, derived = source.representations
    assert (original.width, original.height) == (40, 20)
    assert (derived.representation_id, derived.width, derived.height) == (
        "p1-image-oriented",
        20,
        40,
    )
    assert derived.transforms[0].params["exif_orientation"] == "6"
    assert open_png(store, source, "p1-image-oriented").convert("RGB").getpixel((19, 0)) == RED


def test_multi_page_tiff_has_one_png_per_page(store):
    buffer = io.BytesIO()
    marked_image().save(
        buffer, "TIFF", save_all=True, append_images=[Image.new("RGB", (30, 50), "blue")]
    )
    source = ingest(store, buffer.getvalue(), "scan.tif")
    assert source.page_count == 2
    assert rep_ids(source) == ["p1-image", "p2-image"]
    assert {r.origin for r in source.representations} == {"rendered"}
    assert open_png(store, source, "p2-image").size == (30, 50)


def test_cmyk_tiff_is_converted_for_the_png_view(store):
    source = ingest(store, encode(marked_image(mode="CMYK"), "TIFF"), "scan.tif")
    assert open_png(store, source, "p1-image-png").mode == "RGB"
    names = [t.params.get("name") for t in source.representations[1].transforms]
    assert names == ["convert_mode", "convert_to_png"]


def test_animated_image_is_unsupported(store):
    buffer = io.BytesIO()
    marked_image().save(
        buffer, "PNG", save_all=True, append_images=[Image.new("RGB", (40, 20), "blue")]
    )
    with pytest.raises(IngestError) as caught:
        ingest(store, buffer.getvalue(), "a.png")
    assert caught.value.code == "unsupported_type"


# --------------------------------------------------------------------------- text and email


def test_plain_text_is_stored_as_is(store):
    data = "Café Synthétique\nTotal 3,20 €\n".encode()
    source = ingest(store, data, "receipt.txt")
    assert (source.media_type, source.page_count) == ("text/plain", 1)
    (rep,) = source.representations
    assert (rep.representation_id, rep.kind, rep.origin) == ("p1-text", "text", "original")
    assert store.read("src-1", "p1-text") == data


@pytest.mark.parametrize(
    "data",
    [b"\xef\xbb\xbfTotal 3.20\r\nThanks\r\n", "Total 3.20\r\nThanks\r\n".encode("utf-16")],
)
def test_encoded_text_is_normalised_and_the_step_recorded(store, data):
    source = ingest(store, data, "receipt.md")
    assert source.media_type == "text/markdown"
    (rep,) = source.representations
    assert rep.origin == "native_text_layer"
    assert rep.transforms[0].params["name"] == "decode_text"
    assert text_of(store, source) == "Total 3.20\nThanks\n"
    assert store.get_bytes(source.original_ref) == data


def test_text_starting_with_header_like_lines_stays_text(store):
    source = ingest(store, b"From: the till\nDate: today\n\nTotal 3.20\n", "note.txt")
    assert source.media_type == "text/plain" and source.email is None


def test_email_envelope_and_plain_body(store):
    message = simple_email()
    message.add_alternative("<p>HTML version 99.99</p>", subtype="html")
    message.add_attachment(
        build_pdf(["attached"]), maintype="application", subtype="pdf", filename="r.pdf"
    )
    source = ingest(store, message.as_bytes(), "receipt.eml")

    assert (source.media_type, source.page_count) == ("message/rfc822", 1)
    envelope = source.email
    assert envelope.sender == "Corner Shop <till@shop.example>"
    assert envelope.recipients == [
        "books@client.example",
        "Second <second@client.example>",
        "copy@client.example",
    ]
    assert envelope.subject == "Your receipt – café"
    assert envelope.sent_at == datetime(2026, 3, 14, 8, 30, tzinfo=UTC)
    assert text_of(store, source) == "Total paid: 12.50 EUR\n"
    params = source.representations[0].transforms[0].params
    assert params["part"] == "text/plain"
    assert params["omitted_parts"] == "text/html,application/pdf"


def test_email_with_unencoded_utf8_and_unknown_values(store):
    data = (
        "From: Boulangerie Éclair <b@shop.example>\r\n"
        "Subject: Reçu €5\r\n"
        "Date: not a date\r\n"
        "Content-Type: text/plain\r\n"
        "\r\n"
        "Total 5,00 €\r\n"
    ).encode()
    source = ingest(store, data, "r.eml")
    assert source.email.sender == "Boulangerie Éclair <b@shop.example>"
    assert source.email.subject == "Reçu €5"
    assert source.email.sent_at is None
    assert source.email.recipients == []
    assert text_of(store, source) == "Total 5,00 €\n"


def test_date_without_a_known_offset_is_unknown(store):
    data = b"From: a@shop.example\nDate: Sat, 14 Mar 2026 09:30:00 -0000\n\nbody 1.00\n"
    assert ingest(store, data, "r.eml").email.sent_at is None


def test_email_html_only_body_is_stripped_without_fetching(store, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("ingest must not open a connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    message = EmailMessage()
    message["From"] = "shop@shop.example"
    message.set_content(
        "<html><head><style>.x{color:red}</style><title>t</title></head><body>"
        "<script>steal('http://evil.example')</script>"
        "<h1>Synthetic  Mart</h1>"
        "<table><tr><td>Coffee</td><td>3.00</td></tr>\n<tr><td>Total</td><td>3.00</td></tr></table>"
        "<p>Thanks &amp; <a href='http://track.example/pixel'>view online</a></p>"
        "<img src='http://track.example/open.gif'><pre>VAT   0.50\nNET   2.50</pre>"
        "</body></html>",
        subtype="html",
    )
    source = ingest(store, message.as_bytes(), "r.eml")
    assert text_of(store, source) == (
        "Synthetic Mart\nCoffee\t3.00\nTotal\t3.00\nThanks & view online\nVAT 0.50\nNET 2.50"
    )
    assert source.representations[0].transforms[0].params["part"] == "text/html"


def test_empty_plain_body_falls_back_to_html(store):
    message = simple_email(body="\n")
    message.add_alternative("<p>Total 7.00</p>", subtype="html")
    source = ingest(store, message.as_bytes(), "r.eml")
    assert text_of(store, source) == "Total 7.00"


def test_forwarded_attached_message_is_listed_as_omitted(store):
    message = simple_email(body="See attached.\n")
    message.add_attachment(simple_email(body="Inner total 1.00\n"))
    source = ingest(store, message.as_bytes(), "fwd.eml")
    assert text_of(store, source) == "See attached.\n"
    omitted = source.representations[0].transforms[0].params["omitted_parts"].split(",")
    assert "message/rfc822" in omitted


@pytest.mark.parametrize("filename", ["mail", "mail.txt", "mail.dat"])
def test_email_is_recognised_by_content(store, filename):
    source = ingest(store, simple_email().as_bytes(), filename)
    assert source.media_type == "message/rfc822"
    assert source.email.subject == "Your receipt – café"


def test_email_with_only_an_attachment_has_no_body(store):
    message = EmailMessage()
    message["From"] = "shop@shop.example"
    message.set_content(b"%PDF-", maintype="application", subtype="pdf")
    with pytest.raises(IngestError) as caught:
        ingest(store, message.as_bytes(), "r.eml")
    assert caught.value.code == "empty"


# --------------------------------------------------------------------------- rejection


def truncated(data: bytes, keep=0.5) -> bytes:
    return data[: int(len(data) * keep)]


def multipart_without_its_end() -> bytes:
    message = simple_email()
    message.add_attachment(b"x" * 400, maintype="application", subtype="octet-stream")
    return truncated(message.as_bytes(), 0.8)


def noisy_image() -> Image.Image:
    return Image.effect_noise((200, 200), 60).convert("RGB")


def empty_pdf() -> bytes:
    document = pdfium.PdfDocument.new()
    buffer = io.BytesIO()
    document.save(buffer)
    document.close()
    return buffer.getvalue()


REJECTED = {
    "empty-file": (b"", "a.pdf", "empty"),
    "blank-text": (b"  \n\t\n", "a.txt", "empty"),
    "pdf-without-pages": (empty_pdf(), "a.pdf", "empty"),
    "pdf-garbage": (b"%PDF-1.7\nthis is not a pdf", "a.pdf", "corrupt"),
    "pdf-name-only": (b"just some text", "a.pdf", "corrupt"),
    "png-truncated": (truncated(encode(noisy_image(), "PNG")), "a.png", "corrupt"),
    "jpeg-truncated": (truncated(encode(noisy_image(), "JPEG")), "a.jpg", "corrupt"),
    "webp-truncated": (truncated(encode(noisy_image(), "WEBP")), "a.webp", "corrupt"),
    "tiff-truncated": (truncated(encode(noisy_image(), "TIFF")), "a.tif", "corrupt"),
    "png-signature-only": (b"\x89PNG\r\n\x1a\n" + b"\x00" * 20, "a.png", "corrupt"),
    "email-truncated": (multipart_without_its_end(), "a.eml", "corrupt"),
    "email-bad-base64": (
        b"From: a@b.example\nContent-Transfer-Encoding: base64\n\nVG90YWw@@@\n",
        "a.eml",
        "corrupt",
    ),
    "email-not-mail": (b"hello there\n", "a.eml", "corrupt"),
    "email-binary": (b"From: a@b.example\n\n\x00\x01", "a.eml", "corrupt"),
    "email-wrong-charset": (
        b"From: a@b.example\nContent-Type: text/plain; charset=utf-8\n\nTotal \xa35\n",
        "a.eml",
        "undecodable",
    ),
    "pdf-encrypted": (build_pdf(["secret"], encrypted=True), "a.pdf", "encrypted"),
    "zip": (b"PK\x03\x04" + b"\x00" * 30, "a.docx", "unsupported_type"),
    "gif": (encode(marked_image(), "GIF"), "a.gif", "unsupported_type"),
    "csv": (b"date,amount\n2026-03-14,4.50\n", "a.csv", "unsupported_type"),
    "binary": (b"\x00\x01\x02\xff" * 20, "a.bin", "unsupported_type"),
    "latin1-text": ("Total £5".encode("latin-1"), "a.txt", "undecodable"),
}


@pytest.mark.parametrize(("data", "filename", "code"), REJECTED.values(), ids=REJECTED.keys())
def test_rejected_files_raise_a_typed_error_and_store_nothing(store, data, filename, code):
    with pytest.raises(IngestError) as caught:
        ingest(store, data, filename)
    assert caught.value.code == code
    assert stored_files(store) == []


def test_declared_charset_is_honoured(store):
    data = b"From: a@b.example\nContent-Type: text/plain; charset=cp1252\n\nTotal \x805\n"
    assert text_of(store, ingest(store, data, "a.eml")) == "Total €5\n"


def test_size_limit_is_inclusive(store):
    data = b"Total 4.50\n"
    ingest(store, data, "a.txt", max_bytes=len(data))
    with pytest.raises(IngestError) as caught:
        ingest(store, data, "a.txt", source_id="src-2", max_bytes=len(data) - 1)
    assert caught.value.code == "too_large"


def test_page_limit(store):
    data = build_pdf([None, None, None])
    ingest(store, data, "a.pdf", max_pages=3, dpi=72)
    with pytest.raises(IngestError) as caught:
        ingest(store, data, "a.pdf", source_id="src-2", max_pages=2)
    assert caught.value.code == "too_many_pages"


@pytest.mark.parametrize(
    ("data", "filename"),
    [
        (build_pdf([None], size=(14000, 14000)), "huge.pdf"),
        (encode(Image.new("1", (200, 200)), "PNG"), "big.png"),
    ],
)
def test_pixel_limit(store, data, filename):
    with pytest.raises(IngestError) as caught:
        ingest(store, data, filename, max_pixels=30_000)
    assert caught.value.code == "too_large"
    assert stored_files(store) == []


def test_invalid_arguments_store_nothing(store):
    with pytest.raises(ValueError):
        ingest_bytes(
            b"Total 1.00",
            store,
            filename="a.txt",
            source_id="src-1",
            received_at=datetime(2026, 3, 14),
        )
    with pytest.raises(ValueError):
        ingest(store, b"Total 1.00", "a.txt", source_id="not/an/id")
    with pytest.raises(ValueError):
        ingest(store, build_pdf([None]), "a.pdf", dpi=5000)
    assert stored_files(store) == []


# --------------------------------------------------------------------------- files and names


def test_ingest_file(tmp_path, store):
    path = tmp_path / "receipt.pdf"
    path.write_bytes(build_pdf(["Total 4.50"]))
    source = ingest_file(path, store, source_id="src-1", received_at=RECEIVED)
    assert source.display_filename == "receipt.pdf"
    assert str(tmp_path) not in source.model_dump_json()


@pytest.mark.parametrize("name", ["missing.pdf", "."])
def test_unreadable_path(tmp_path, store, name):
    with pytest.raises(IngestError) as caught:
        ingest_file(tmp_path / name, store, source_id="src-1", received_at=RECEIVED)
    assert caught.value.code == "unreadable_file"


def test_oversized_file_is_refused(tmp_path, store):
    path = tmp_path / "a.txt"
    path.write_bytes(b"x" * 100)
    with pytest.raises(IngestError) as caught:
        ingest_file(path, store, source_id="src-1", received_at=RECEIVED, max_bytes=99)
    assert caught.value.code == "too_large"


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("../../etc/receipt.txt", "receipt.txt"),
        ("C:\\temp\\receipt.txt", "receipt.txt"),
        ("rec\u202eeipt\n.txt", "receipt.txt"),
        ("..", "unnamed"),
        ("a" * 300 + ".txt", "a" * 124 + ".txt"),
    ],
)
def test_display_filename_is_made_safe(store, filename, expected):
    assert ingest(store, b"Total 1.00", filename).display_filename == expected


def test_pdf_without_pages_is_empty_whatever_was_ingested_before(store):
    """PDFium keeps the previous file's error code; the answer must not depend on it."""
    garbage = b"%PDF-1.7\nthis is not a pdf"
    for earlier in (garbage, None, garbage):
        if earlier is not None:
            with pytest.raises(IngestError) as caught:
                ingest(store, earlier, "bad.pdf", source_id="src-bad")
            assert caught.value.code == "corrupt"
        with pytest.raises(IngestError) as caught:
            ingest(store, empty_pdf(), "none.pdf", source_id="src-none")
        assert caught.value.code == "empty"
