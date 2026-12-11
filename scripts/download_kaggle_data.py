"""Download selected prescription datasets and inventory their actual contents.

Install: python -m pip install 'kagglehub>=0.4.3,<2'
Run from the project root: python scripts/download_kaggle_data.py
"""

import csv
import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path


DATASETS = {
    "medicine_words": "mamun1113/doctors-handwritten-prescription-bd-dataset",
    "prescription_pages": "mehaksingal/illegible-medical-prescription-images-dataset",
}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}


def inventory(root):
    """Inspect files without assuming unverified annotation column names."""
    files = sorted(p for p in root.rglob("*") if p.is_file())
    images = [p for p in files if p.suffix.lower() in IMAGE_EXTENSIONS]
    csv_tables = []
    for path in files:
        if path.suffix.lower() != ".csv":
            continue
        entry = {"path": str(path.relative_to(root))}
        try:
            with path.open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.reader(stream)
                entry["columns"] = next(reader, [])
                entry["rows"] = sum(1 for row in reader if any(row))
        except (UnicodeError, csv.Error) as exc:
            entry["inspection_error"] = type(exc).__name__
        csv_tables.append(entry)

    hashes = defaultdict(list)
    for path in images:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        hashes[digest].append(str(path.relative_to(root)))

    return {
        "root": str(root.resolve()),
        "file_count": len(files),
        "image_count": len(images),
        "file_extensions": dict(Counter(p.suffix.lower() for p in files)),
        "csv_tables": csv_tables,
        "annotation_candidates": [
            str(p.relative_to(root)) for p in files
            if p.suffix.lower() in {".csv", ".xlsx", ".json", ".jsonl", ".txt", ".xml"}
        ],
        "license_files": [
            str(p.relative_to(root)) for p in files
            if "license" in p.name.lower() or "licence" in p.name.lower()
        ],
        "exact_duplicate_image_groups": [paths for paths in hashes.values() if len(paths) > 1],
        "image_sha256": dict(hashes),
    }


def main():
    import kagglehub

    destination = Path("data/raw")
    destination.mkdir(parents=True, exist_ok=True)
    report = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "datasets": {},
        "notes": [
            "Word crops support medicine-name recognition, not full-prescription extraction.",
            "Inspect page annotations before treating page images as supervised training data.",
            "Keep upstream splits; audit duplicates and writer/source overlap before evaluation.",
            "Exact file hashes do not detect resized duplicates or prove writer independence.",
            "Verify each dataset's current license on its Kaggle page; licenses were not verified here.",
        ],
    }
    failures = []
    for name, handle in DATASETS.items():
        print(f"Downloading {handle}", flush=True)
        entry = {"handle": handle, "url": f"https://www.kaggle.com/datasets/{handle}"}
        try:
            downloaded = kagglehub.dataset_download(
                handle, output_dir=str(destination / name)
            )
            entry.update(inventory(Path(downloaded)))
            entry["status"] = "downloaded"
            print(f"  {entry['image_count']} images; {len(entry['csv_tables'])} CSV tables")
        except Exception as exc:
            entry.update(status="failed", error_type=type(exc).__name__)
            failures.append(name)
            print(f"  Failed ({type(exc).__name__}). Check internet and Kaggle access.")
        report["datasets"][name] = entry

    report_path = Path("data/dataset_inventory.json")
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Inventory saved to {report_path}")
    if failures:
        raise SystemExit(
            "Downloads incomplete: " + ", ".join(failures)
            + ". If Kaggle requests authentication, run kagglehub.login() privately and retry."
        )


if __name__ == "__main__":
    main()
