"""Seed local reference names from source label columns, without generating facts."""

import argparse
import csv
import json
import sys
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from prescription.reference import MISSING_GENERIC_VALUES, REFERENCE_FIELDS, normalize_name


def build_reference(label_paths, checkpoint=None):
    entries = {}
    if checkpoint:
        with ZipFile(checkpoint) as archive:
            splits = json.loads(archive.read("clean_splits.json"))
        for records in splits.values():
            for record in records:
                name = record["text"].strip()
                entries[normalize_name(name)] = {
                    **dict.fromkeys(REFERENCE_FIELDS, ""), "medicine_name": name,
                    "source": "Kaggle MEDICINE_NAME labels retained in prescription_ai_model.zip",
                }
    for label_path in label_paths:
        with Path(label_path).open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if not {"MEDICINE_NAME", "GENERIC_NAME"}.issubset(reader.fieldnames or []):
                raise ValueError(f"{label_path} must have MEDICINE_NAME and GENERIC_NAME columns.")
            for row in reader:
                name = (row["MEDICINE_NAME"] or "").strip()
                generic = (row["GENERIC_NAME"] or "").strip()
                if normalize_name(generic) in MISSING_GENERIC_VALUES:
                    generic = ""
                if not name:
                    raise ValueError(f"Blank medicine name in {label_path}")
                key = normalize_name(name)
                old = entries.get(key, {})
                if old.get("generic_name") and generic and normalize_name(old["generic_name"]) != normalize_name(generic):
                    raise ValueError(f"Conflicting generic names for {name}; review the source labels.")
                entries[key] = {
                    **dict.fromkeys(REFERENCE_FIELDS, ""), **old,
                    "medicine_name": old.get("medicine_name", name),
                    "generic_name": generic or old.get("generic_name", ""),
                    "source": row.get("source") or str(label_path),
                }
    return sorted(entries.values(), key=lambda row: normalize_name(row["medicine_name"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--labels", nargs="+", type=Path, default=[ROOT / "data/reference_seed_labels.csv"])
    parser.add_argument("--checkpoint", type=Path, default=ROOT / "prescription_ai_model.zip")
    parser.add_argument("--output", type=Path, default=ROOT / "data/medicines.csv")
    args = parser.parse_args()
    rows = build_reference(args.labels, args.checkpoint)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=REFERENCE_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} reference names to {args.output}. Clinical information remains empty.")


if __name__ == "__main__":
    main()
