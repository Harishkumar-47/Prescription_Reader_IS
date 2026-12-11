import csv
import sqlite3
from unittest.mock import Mock

import pytest

from prescription.detector import OptionalDetector
from prescription.matching import MedicineMatcher
from prescription.pipeline import PrescriptionPipeline
from prescription.reference import REFERENCE_FIELDS, load_reference
from prescription.store import Store


def make_reference(tmp_path, **overrides):
    row = {**dict.fromkeys(REFERENCE_FIELDS, ""), "medicine_name": "Ketotab", **overrides}
    path = tmp_path / "medicines.csv"
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=REFERENCE_FIELDS)
        writer.writeheader()
        writer.writerow(row)
    return path


def make_pipeline(tmp_path, raw="Ketotabf", **info):
    reference = load_reference(make_reference(tmp_path, **info))
    store = Store(tmp_path / "app", [])
    store.import_reference(reference)
    reader = Mock()
    reader.predict.return_value = (raw, b"fixture image")
    pipeline = PrescriptionPipeline(OptionalDetector(tmp_path / "missing.pt"), reader, MedicineMatcher(reference), store)
    return pipeline, store


def test_read_then_match_then_lookup_with_missing_information(tmp_path):
    pipeline, store = make_pipeline(tmp_path)
    result = pipeline.read_region("encoded")
    assert result["raw_text"] == "Ketotabf"
    assert result["medicine_name"] == "Ketotab"
    assert result["information"] is None
    assert result["information_message"] == "no information available"
    assert result["review_required"] is True
    saved = store.records()[0]
    assert saved["prediction"] == "Ketotabf"
    assert saved["result"]["medicine_name"] == "Ketotab"


def test_information_is_only_returned_from_exact_local_db_lookup(tmp_path):
    pipeline, store = make_pipeline(tmp_path, uses="literal stored description", source="fixture reference")
    result = pipeline.read_region("encoded")
    assert result["information"]["uses"] == "literal stored description"
    assert "dosage" not in result["information"]
    with store.connect() as db:
        db.execute("UPDATE medicine_information SET uses='changed only in SQLite'")
    assert pipeline.read_region("encoded")["information"]["uses"] == "changed only in SQLite"
    assert store.lookup_information("Ketotabf") is None


def test_abstention_does_not_look_up_or_generate_information(tmp_path):
    pipeline, store = make_pipeline(tmp_path, raw="zzzzxxxxqqqq")
    store.lookup_information = Mock(side_effect=AssertionError("Lookup must not run for unreadable text"))
    result = pipeline.read_region("encoded")
    assert result["status"] == "unreadable"
    assert result["medicine_name"] is None
    assert result["information"] is None


def test_reference_loader_rejects_unattributed_facts_and_conflicts(tmp_path):
    with pytest.raises(ValueError, match="source"):
        load_reference(make_reference(tmp_path, uses="unsourced information"))
    path = make_reference(tmp_path)
    with path.open("a") as stream:
        stream.write("Ketotab,Conflicting generic,,,,,source\n")
    with pytest.raises(ValueError, match="Conflicting"):
        load_reference(path)


def test_reference_loader_handles_absent_reference_and_rejects_bad_schema(tmp_path):
    assert load_reference(tmp_path / "missing.csv") == []
    path = tmp_path / "wrong.csv"
    path.write_text("name\nKetotab\n")
    with pytest.raises(ValueError, match="columns"):
        load_reference(path)


def test_legacy_sqlite_predictions_are_preserved_during_migration(tmp_path):
    root = tmp_path / "old"
    root.mkdir()
    with sqlite3.connect(root / "reader.sqlite3") as db:
        db.execute("CREATE TABLE predictions (id TEXT PRIMARY KEY, prediction TEXT, corrected TEXT, created_at TEXT, source TEXT)")
        db.execute("INSERT INTO predictions VALUES ('old', 'raw only', NULL, 'date', 'uploaded_image')")
    store = Store(root, [])
    assert store.records()[0]["prediction"] == "raw only"
    assert store.records()[0]["result"] is None


def test_reference_information_survives_restart_when_not_replaced_by_csv(tmp_path):
    pipeline, store = make_pipeline(tmp_path, uses="curated stored fact", source="fixture reference")
    reference = load_reference(make_reference(tmp_path))
    store.import_reference(reference)
    assert store.lookup_information("Ketotab")["uses"] == "curated stored fact"
