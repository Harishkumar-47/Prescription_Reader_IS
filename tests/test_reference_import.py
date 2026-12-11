import csv
import importlib.util
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

SPEC = importlib.util.spec_from_file_location("reference_import", Path(__file__).resolve().parents[1] / "scripts/import_medicines.py")
importer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(importer)


def test_import_uses_brand_and_generic_columns_without_creating_facts(tmp_path):
    path = tmp_path / "labels.csv"
    path.write_text("IMAGE,MEDICINE_NAME,GENERIC_NAME\n0.png,Aceta,Paracetamol\n1.png,Aceta,Paracetamol\n")
    rows = importer.build_reference([path])
    assert len(rows) == 1
    assert rows[0]["medicine_name"] == "Aceta"
    assert rows[0]["generic_name"] == "Paracetamol"
    assert all(rows[0][field] == "" for field in ("ingredients", "uses", "dosage", "precautions"))


def test_import_rejects_conflicting_generics_and_invalid_columns(tmp_path):
    path = tmp_path / "labels.csv"
    path.write_text("MEDICINE_NAME,GENERIC_NAME\nAceta,First generic\nAceta,Second generic\n")
    with pytest.raises(ValueError, match="Conflicting"):
        importer.build_reference([path])
    path.write_text("text\nAceta\n")
    with pytest.raises(ValueError, match="columns"):
        importer.build_reference([path])


def test_missing_generic_markers_are_not_promoted_to_drug_names(tmp_path):
    path = tmp_path / "labels.csv"
    path.write_text("MEDICINE_NAME,GENERIC_NAME\nKetotab,N/A\n")
    assert importer.build_reference([path])[0]["generic_name"] == ""


def test_checkpoint_names_are_seeded_and_original_generic_columns_enrich_them(tmp_path):
    archive = tmp_path / "checkpoint.zip"
    with ZipFile(archive, "w") as bundle:
        bundle.writestr("clean_splits.json", json.dumps({"train": [{"text": "Aceta"}], "test": [{"text": "Ketotab"}]}))
    labels = tmp_path / "labels.csv"
    labels.write_text("MEDICINE_NAME,GENERIC_NAME\nAceta,Paracetamol\n")
    rows = importer.build_reference([labels], checkpoint=archive)
    assert {row["medicine_name"] for row in rows} == {"Aceta", "Ketotab"}
    assert next(row for row in rows if row["medicine_name"] == "Aceta")["generic_name"] == "Paracetamol"
    assert next(row for row in rows if row["medicine_name"] == "Ketotab")["generic_name"] == ""
