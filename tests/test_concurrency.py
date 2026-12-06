"""Regression: PDFium was called from two modules under different locks.

Rendering one PDF while another thread read the text layer of a different PDF
could change the rendered bytes, so the same file ingested twice gave two
different documents.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from intake_engine.evidence import NativeTextProducer
from intake_engine.ingest import ingest_bytes
from intake_engine.store import LocalStore

DOCUMENTS = Path(__file__).resolve().parents[1] / "data" / "synthetic" / "smoke-v1" / "documents"
NOW = datetime(2026, 12, 5, tzinfo=UTC)
NAMES = ("receipt-itemized.pdf", "bank-statement.pdf", "invoice-discount.pdf", "receipt-tip.pdf")


def _ingest_and_read(root: Path, name: str):
    store = LocalStore(root)
    data = (DOCUMENTS / name).read_bytes()
    source = ingest_bytes(data, store, filename=name, source_id="src-x", received_at=NOW)
    producer = NativeTextProducer(read_original=lambda src: store.get_bytes(src.original_ref))
    bundle = producer.perceive(source, store, perception_run_id="txt", created_at=NOW)
    return source, bundle


def test_concurrent_pdf_work_matches_serial_work(tmp_path):
    serial = {name: _ingest_and_read(tmp_path / f"serial-{name}", name) for name in NAMES}
    jobs = [(index, NAMES[index % len(NAMES)]) for index in range(24)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(
            pool.map(lambda job: (job[1], _ingest_and_read(tmp_path / f"p{job[0]}", job[1])), jobs)
        )
    for name, result in results:
        assert result == serial[name], name
