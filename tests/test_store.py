from datetime import UTC, datetime

import pytest

from intake_engine.schema import PageRepresentation, SourceDocument
from intake_engine.store import LocalStore, StoreError, blob_ref, sha256_hex

ORIGINAL = b"synthetic receipt\nTotal 4.50\n"
RECEIVED = datetime(2026, 3, 14, 12, 0, tzinfo=UTC)


def make_source(source_id="src-1", content=ORIGINAL, **overrides) -> SourceDocument:
    digest = sha256_hex(content)
    values = dict(
        source_id=source_id,
        content_sha256=digest,
        display_filename="synthetic.txt",
        media_type="text/plain",
        byte_size=len(content),
        page_count=1,
        received_at=RECEIVED,
        original_ref=blob_ref(digest),
        representations=[
            PageRepresentation(
                representation_id="p1-text",
                page=1,
                kind="text",
                origin="original",
                content_sha256=digest,
            )
        ],
    )
    values.update(overrides)
    return SourceDocument(**values)


def test_round_trip_and_representation_read(tmp_path):
    store = LocalStore(tmp_path / "store")
    source = make_source()
    store.put_source(source, [ORIGINAL])

    reopened = LocalStore(tmp_path / "store")
    assert reopened.get_source("src-1") == source
    assert reopened.read("src-1", "p1-text") == ORIGINAL
    assert reopened.get_bytes(source.original_ref) == ORIGINAL


def test_everything_is_written_under_root(tmp_path):
    root = tmp_path / "store"
    LocalStore(root).put_source(make_source(), [ORIGINAL])

    files = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert files and all(root in p.parents for p in files)
    assert not [p for p in files if p.name.startswith(".tmp-")]
    assert all(p.stat().st_mode & 0o077 == 0 for p in files)


def test_content_is_addressed_by_hash_and_stored_once(tmp_path):
    store = LocalStore(tmp_path)
    assert store.put_bytes(b"abc") == sha256_hex(b"abc")
    store.put_bytes(b"abc")
    assert len([p for p in (tmp_path / "blobs").rglob("*") if p.is_file()]) == 1


def test_saving_the_same_document_twice_is_a_no_op(tmp_path):
    store = LocalStore(tmp_path)
    store.put_source(make_source(), [ORIGINAL])
    store.put_source(make_source(), [ORIGINAL])
    assert store.get_source("src-1") == make_source()


def test_a_stored_document_is_never_overwritten(tmp_path):
    store = LocalStore(tmp_path)
    store.put_source(make_source(), [ORIGINAL])
    with pytest.raises(StoreError) as caught:
        store.put_source(make_source(display_filename="other.txt"), [ORIGINAL])
    assert caught.value.code == "conflict"
    assert store.get_source("src-1").display_filename == "synthetic.txt"


def test_source_ids_differing_only_in_case_stay_distinct(tmp_path):
    store = LocalStore(tmp_path)
    store.put_source(make_source("Doc"), [ORIGINAL])
    store.put_source(make_source("doc", display_filename="lower.txt"), [ORIGINAL])
    assert store.get_source("Doc").display_filename == "synthetic.txt"
    assert store.get_source("doc").display_filename == "lower.txt"


def test_document_with_unstored_content_is_refused(tmp_path):
    store = LocalStore(tmp_path)
    with pytest.raises(StoreError) as caught:
        store.put_source(make_source())
    assert caught.value.code == "missing_blob"
    with pytest.raises(StoreError):
        store.get_source("src-1")


@pytest.mark.parametrize(
    ("source_id", "representation_id"),
    [("absent", "p1-text"), ("src-1", "p9-text"), ("../../etc/passwd", "p1-text")],
)
def test_unknown_references_are_typed_errors(tmp_path, source_id, representation_id):
    store = LocalStore(tmp_path)
    store.put_source(make_source(), [ORIGINAL])
    with pytest.raises(StoreError) as caught:
        store.read(source_id, representation_id)
    assert caught.value.code == "not_found"


def test_non_hash_content_reference_is_rejected(tmp_path):
    with pytest.raises(StoreError) as caught:
        LocalStore(tmp_path).get_bytes("../../etc/passwd")
    assert caught.value.code == "not_found"


def test_damaged_content_is_detected_and_repaired_on_rewrite(tmp_path):
    store = LocalStore(tmp_path)
    store.put_source(make_source(), [ORIGINAL])
    blob = next(p for p in (tmp_path / "blobs").rglob("*") if p.is_file())
    blob.write_bytes(b"tampered")

    with pytest.raises(StoreError) as caught:
        store.read("src-1", "p1-text")
    assert caught.value.code == "corrupt"

    store.put_bytes(ORIGINAL)
    assert store.read("src-1", "p1-text") == ORIGINAL


def test_damaged_document_is_a_typed_error(tmp_path):
    store = LocalStore(tmp_path)
    store.put_source(make_source(), [ORIGINAL])
    next((tmp_path / "sources").glob("*.json")).write_text("{", encoding="utf-8")
    with pytest.raises(StoreError) as caught:
        store.get_source("src-1")
    assert caught.value.code == "corrupt"
