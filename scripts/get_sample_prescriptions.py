"""Fetch 20 labelled handwritten medicine crops for an accuracy check.

Unlike scripts/get_test_photos.py this needs no private model archive: it reads
the labels straight from the public Kaggle dataset, so a fresh checkout can
build an evaluation set. Images are written to data/sample_prescriptions/
(git-ignored, like data/test_photos) with expected_names.csv. The images are
NOT redistributed in this repo; run this script to reproduce them.

Setup:  python -m pip install -r requirements-data.txt   # installs kagglehub
        # and a Kaggle token at ~/.kaggle/kaggle.json or ./kaggle.json
Run:    python scripts/get_sample_prescriptions.py
Then:   python scripts/evaluate_samples.py data/sample_prescriptions

Source: Doctor's Handwritten Prescription BD, mamun1113 on Kaggle
        https://www.kaggle.com/datasets/mamun1113/doctors-handwritten-prescription-bd-dataset
"""

import csv
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COUNT = 20
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}


def pick_columns(fieldnames):
    lower = {name.lower(): name for name in fieldnames}
    image = next((lower[k] for k in lower if "image" in k or k.endswith("file")), None)
    name = next((lower[k] for k in lower if "medicine" in k or k == "name" or "label" in k or k == "text"), None)
    if not image or not name:
        raise SystemExit(f"Could not find image/name columns in {fieldnames}")
    return image, name


def main():
    try:
        import kagglehub
    except ImportError:
        raise SystemExit("Install the downloader first: python -m pip install -r requirements-data.txt")

    dataset = Path(kagglehub.dataset_download("mamun1113/doctors-handwritten-prescription-bd-dataset"))
    test_csv = next(dataset.rglob("testing_labels.csv"))
    images = {p.name: p for p in test_csv.parent.rglob("*") if p.suffix.lower() in IMAGE_SUFFIXES}

    destination = ROOT / "data/sample_prescriptions"
    destination.mkdir(parents=True, exist_ok=True)
    with test_csv.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        image_col, name_col = pick_columns(reader.fieldnames)
        selected, seen = [], set()
        for row in reader:
            name = (row.get(name_col) or "").strip()
            filename = (row.get(image_col) or "").replace("\\", "/").split("/")[-1]
            if not name or name in seen or filename not in images:
                continue
            seen.add(name)
            output_name = f"{len(selected) + 1:02d}_{re.sub(r'[^A-Za-z0-9_-]', '_', name)}{images[filename].suffix}"
            shutil.copyfile(images[filename], destination / output_name)
            selected.append((output_name, name, "doctors-handwritten-prescription-bd (Kaggle)"))
            if len(selected) == COUNT:
                break

    if len(selected) < COUNT:
        print(f"Warning: only {len(selected)} distinct labelled images were found.")
    with (destination / "expected_names.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["image", "correct_name", "source"])
        writer.writerows(selected)
    print(f"Saved {len(selected)} labelled crops to {destination}")
    print("Score them with:  python scripts/evaluate_samples.py data/sample_prescriptions")


if __name__ == "__main__":
    main()
