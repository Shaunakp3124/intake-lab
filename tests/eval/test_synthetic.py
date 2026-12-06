import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

from eval.labels import LabelSet
from eval.synthetic.facts import DEFAULT_SEED, document_seed, sample_smoke
from eval.synthetic.generate import generate
from eval.synthetic.render import render_photo

DATASET = Path(__file__).resolve().parents[2] / "data" / "synthetic" / "smoke-v1"


def test_committed_labels_load():
    labels = LabelSet.model_validate_json((DATASET / "labels.json").read_bytes())
    assert labels.dataset_version == "smoke-v1"
    fixtures = {fixture.fixture_id: fixture for fixture in labels.fixtures}
    assert len(fixtures) == 11
    assert all(fixture.origin == "synthetic" for fixture in fixtures.values())
    assert all(fixture.split == "development" for fixture in fixtures.values())
    assert fixtures["email-receipt"].records == fixtures["email-receipt-rendered"].records
    assert fixtures["marketing-letter"].records == fixtures["corrupt-source"].records == ()
    assert not fixtures["marketing-letter"].expected_source_failure
    assert fixtures["corrupt-source"].expected_source_failure
    assert labels.expected_links is not None
    assert {link.key for link in labels.expected_links} == {
        ("payment_of", ("bank-statement", "invoice-payment"), ("invoice-discount", "sale")),
        ("payment_of", ("bank-statement", "receipt-payment"), ("receipt-tip", "sale")),
    }


def test_manifest_hashes_match_documents_and_labels():
    manifest = json.loads((DATASET / "manifest.json").read_bytes())
    labels = LabelSet.model_validate_json((DATASET / "labels.json").read_bytes())
    documents = DATASET / "documents"
    entries = {entry["fixture_id"]: entry for entry in manifest["fixtures"]}
    assert len(entries) == len(manifest["fixtures"])
    assert entries.keys() == {fixture.fixture_id for fixture in labels.fixtures}
    assert {entry["file_name"] for entry in entries.values()} == {
        path.name for path in documents.iterdir()
    }
    for fixture in labels.fixtures:
        entry = entries[fixture.fixture_id]
        digest = sha256((documents / entry["file_name"]).read_bytes()).hexdigest()
        assert entry["content_sha256"] == digest == fixture.content_sha256
        assert entry["source_id"] == fixture.source_id
        assert entry["split"] == fixture.split


def test_regeneration_matches_committed_bytes(tmp_path):
    generate(tmp_path, DEFAULT_SEED)
    expected_paths = {
        path.relative_to(DATASET)
        for path in DATASET.rglob("*")
        if path.is_file() and path.name != ".DS_Store"  # macOS Finder metadata, not data
    }
    regenerated_paths = {
        path.relative_to(tmp_path) for path in tmp_path.rglob("*") if path.is_file()
    }
    assert regenerated_paths == expected_paths
    for path in sorted(expected_paths):
        assert (tmp_path / path).read_bytes() == (DATASET / path).read_bytes(), path


def test_masked_value_cannot_affect_released_pixels():
    facts = sample_smoke(DEFAULT_SEED)
    sale = facts.sales["receipt-photo"]
    seed = document_seed(DEFAULT_SEED, "receipt-photo")
    another_amount = replace(sale, base=199_999)
    assert sale.total != another_amount.total
    assert render_photo(sale, facts.rotation, seed) == render_photo(
        another_amount, facts.rotation, seed
    )
