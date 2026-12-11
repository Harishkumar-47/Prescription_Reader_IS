"""Download real benchmark handwriting crops, preserving their test-set status.

Run: python3 -m pip install -r requirements-data.txt
     python3 scripts/get_test_photos.py
"""

import csv
import json
import re
import shutil
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]


def main():
    try:
        import kagglehub
    except ImportError:
        raise SystemExit("Install the downloader first: python3 -m pip install -r requirements-data.txt")

    with ZipFile(ROOT / "prescription_ai_model.zip") as archive:
        test_rows = json.loads(archive.read("clean_splits.json"))["test"]

    dataset = Path(kagglehub.dataset_download(
        "mamun1113/doctors-handwritten-prescription-bd-dataset"
    ))
    test_csv = next(dataset.rglob("testing_labels.csv"))
    images = {p.name: p for p in test_csv.parent.rglob("*") if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg"}}
    destination = ROOT / "data/test_photos"
    destination.mkdir(parents=True, exist_ok=True)
    selected = []
    names_seen = set()
    for row in test_rows:
        name = row["text"]
        if name in names_seen:
            continue
        filename = row["image"].replace("\\", "/").split("/")[-1]
        if filename not in images:
            raise SystemExit(f"Test image {filename} is missing from the downloaded dataset.")
        names_seen.add(name)
        safe_name = re.sub(r"[^A-Za-z0-9_-]", "_", name)
        output_name = f"{len(selected) + 1:02d}_{safe_name}{images[filename].suffix}"
        shutil.copyfile(images[filename], destination / output_name)
        selected.append((output_name, name, "existing_model_test_set"))
        if len(selected) == 12:
            break

    with (destination / "expected_names.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["image", "correct_name", "source"])
        writer.writerows(selected)
    (destination / "README.txt").write_text(
        "Real handwriting crops from mamun1113/doctors-handwritten-prescription-bd-dataset on Kaggle. "
        "These belong to the current model's test set. Use for demonstrations only; do not add "
        "their reviewed labels to future training data. Expected names are in expected_names.csv. "
        "Original source: https://www.kaggle.com/datasets/mamun1113/doctors-handwritten-prescription-bd-dataset\n",
        encoding="utf-8"
    )
    with ZipFile(ROOT / "handwriting_test_photos.zip", "w", ZIP_DEFLATED) as archive:
        for filename in [row[0] for row in selected] + ["expected_names.csv", "README.txt"]:
            archive.write(destination / filename, filename)
    print(f"Saved {len(selected)} real handwriting images to {destination}")
    print(f"ZIP: {ROOT / 'handwriting_test_photos.zip'}")


if __name__ == "__main__":
    main()
