"""Non-HTTP parts of the reviewer service: limits, file names, locking, recovery."""

import json
from pathlib import Path

import pytest

from intake_engine.llm import FakeModelClient
from intake_engine.service import (
    LOCAL_STAGE_LOCK,
    BatchService,
    ServiceError,
    Settings,
    Upload,
    read_upload,
    safe_filename,
)
from tests.test_api import BANK, DOCS, make_handler


@pytest.fixture
def settings(tmp_path):
    return Settings(
        data_dir=tmp_path / "var",
        ledger=tmp_path / "ledger.jsonl",
        env_file=tmp_path / "missing.env",
        demo_replay=tmp_path / "replay",
        workers=3,
    )


def test_file_names_are_display_only():
    assert safe_filename("../../etc/passwd") == "passwd"
    assert safe_filename("C:\\Users\\x\\a.pdf") == "a.pdf"
    assert safe_filename("..") == "unnamed"
    assert safe_filename("a\x00b\u202e.pdf") == "ab.pdf"
    assert len(safe_filename("x" * 400 + ".pdf")) <= 128


def test_oversized_upload_is_hashed_but_not_kept():
    upload = read_upload("big.pdf", [b"a" * 10, b"b" * 10], max_bytes=15)
    assert upload.data is None and upload.byte_size == 20 and len(upload.sha256) == 64
    assert read_upload("ok.pdf", [b"abc"], max_bytes=15).data == b"abc"


def test_oversized_file_stays_in_the_batch_with_a_typed_error(settings):
    service = BatchService(settings, lambda kind, s: FakeModelClient(make_handler()))
    big = Upload("huge.pdf", None, settings.max_file_bytes + 1, "0" * 64)
    batch_id = service.create_batch([big], background=False)
    doc = service.meta(batch_id)["documents"][0]
    assert doc["status"] == "failed"
    assert doc["error"]["kind"] == "too_large"


def test_batch_limits_and_currency_validation(settings):
    service = BatchService(settings, lambda kind, s: FakeModelClient(make_handler()))
    one = Upload("a.txt", b"x", 1, "0" * 64)
    with pytest.raises(ServiceError) as error:
        service.create_batch([])
    assert error.value.code == "no_files"
    with pytest.raises(ServiceError) as error:
        service.create_batch([one] * (settings.max_files + 1))
    assert error.value.code == "too_many_files"
    with pytest.raises(ServiceError) as error:
        service.create_batch([one], currency="dollars", declared_by="me")
    assert error.value.code == "invalid_currency"
    with pytest.raises(ServiceError) as error:
        service.create_batch([one], currency="USD")
    assert error.value.code == "missing_reviewer"


def test_model_calls_run_outside_the_local_stage_lock(settings):
    seen = []
    handler = make_handler()

    def checking(request):
        seen.append(LOCAL_STAGE_LOCK.locked())
        return handler(request)

    service = BatchService(settings, lambda kind, s: FakeModelClient(checking))
    files = ["invoice-discount.pdf", "bank-statement.pdf"]
    uploads = [read_upload(n, [(DOCS / n).read_bytes()], settings.max_file_bytes) for n in files]
    batch_id = service.create_batch(uploads, background=False)
    assert service.meta(batch_id)["status"] == "ready"
    assert seen == [False, False]
    assert not LOCAL_STAGE_LOCK.locked()


def test_interrupted_batches_are_marked_and_not_rerun(settings):
    calls = []

    def factory(kind, s):
        return FakeModelClient(lambda r: calls.append(r) or BANK)

    service = BatchService(settings, factory)
    path = Path(settings.data_dir) / "batches" / "b-20260101-000000-abcdef"
    path.mkdir(parents=True)
    meta = {
        "batch_id": path.name,
        "status": "processing",
        "documents": [
            {"source_id": f"{path.name}-01", "filename": "x.pdf", "status": "processing"}
        ],
    }
    (path / "meta.json").write_text(json.dumps(meta))
    BatchService(settings, factory)
    restored = service.meta(path.name)
    assert restored["status"] == "interrupted"
    assert restored["documents"][0]["status"] == "interrupted"
    assert calls == []
    assert service.state_view(path.name)["ready"] is False


def test_unknown_ids_never_reach_the_file_system(settings):
    service = BatchService(settings)
    for bad in ("..", "../var", "b-1", "b-20260101-000000-abcdef/../../x"):
        with pytest.raises(ServiceError):
            service.meta(bad)
