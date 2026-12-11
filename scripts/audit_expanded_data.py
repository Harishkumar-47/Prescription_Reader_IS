"""Download and audit pinned RxHandBD word-recognition data before retraining.

No model is trained here. Full-page medicine-region detection is a separate task.
"""

import csv
import hashlib
import io
import json
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

SOURCE = "https://zenodo.org/records/18478741"
DOWNLOAD = SOURCE + "/files/RxHandBD.zip?download=1"
EXPECTED_MD5 = "c096859fcccb33655edaf34e4c1e7a06"
EXPECTED_COUNTS = {"train": 4463, "test": 1115}


def audit_archive(path, destination):
    """Verify upstream archive, label references and split overlap without relabeling."""
    from PIL import Image

    if hashlib.md5(path.read_bytes()).hexdigest() != EXPECTED_MD5:
        raise ValueError("The archive checksum differs from the pinned Zenodo release. Stop and inspect the source version.")
    destination.mkdir(parents=True, exist_ok=True)
    records = []
    with ZipFile(path) as archive:
        filenames = archive.namelist()
        for filename in filenames:
            member = Path(filename)
            if member.is_absolute() or ".." in member.parts or "\\" in filename:
                raise ValueError("Unsafe archive path.")
        # Inspect CSV names instead of assuming the dataset card's example filenames.
        tables = {"train": [], "test": []}
        for filename in filenames:
            basename = Path(filename).name.casefold()
            if basename.endswith(".csv"):
                for split in tables:
                    if split in basename:
                        tables[split].append(filename)
        for split, candidates in tables.items():
            if len(candidates) != 1:
                raise ValueError(f"Expected one {split} CSV; found {candidates}")
            reader = csv.DictReader(io.StringIO(archive.read(candidates[0]).decode("utf-8-sig")))
            fields = {name.strip().casefold(): name for name in reader.fieldnames or []}
            if not {"images", "text"}.issubset(fields):
                raise ValueError(f"Unexpected label columns: {reader.fieldnames}")
            images = defaultdict(list)
            for filename in filenames:
                p = Path(filename)
                if p.suffix.casefold() in {".jpg", ".jpeg", ".png"} and split in str(p.parent).casefold():
                    images[p.name].append(filename)
            used = set()
            for row in reader:
                filename = row[fields["images"]].strip()
                text = row[fields["text"]].strip()
                if not text or len(images.get(filename, [])) != 1 or filename in used:
                    raise ValueError(f"Missing/duplicate image or blank label: {filename}")
                used.add(filename)
                raw = archive.read(images[filename][0])
                with Image.open(io.BytesIO(raw)) as image:
                    width, height = image.size
                    image.verify()
                target = destination / "images" / split / filename
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(raw)
                records.append({
                    "image": str(target.resolve()), "text": text, "split": split,
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "width": width, "height": height,
                    "source": "rxhandbd_zenodo_v1",
                    "source_prescription_id": None, "writer_id": None,
                })

    counts = dict(Counter(row["split"] for row in records))
    if counts != EXPECTED_COUNTS:
        raise ValueError(f"Unexpected split counts: {counts}")
    grouped = defaultdict(list)
    for row in records:
        grouped[row["sha256"]].append(row)
    cross_split = [rows for rows in grouped.values() if len({r["split"] for r in rows}) > 1]
    conflicts = [rows for rows in grouped.values() if len({r["text"] for r in rows}) > 1]
    train_names = {r["text"] for r in records if r["split"] == "train"}
    report = {
        "source": SOURCE, "license": "MIT (Zenodo v1)", "archive_md5": EXPECTED_MD5,
        "raw_counts": counts, "unique_text_entries": len({r["text"] for r in records}),
        "unique_train_entries": len(train_names),
        "test_images_with_text_not_in_train": sum(r["split"] == "test" and r["text"] not in train_names for r in records),
        "cross_split_duplicate_groups": len(cross_split),
        "conflicting_label_groups": len(conflicts),
        "records": records,
        "limitations": [
            "Words include medicines, clinical terms and instructions; distinct text entries are not all medicine names.",
            "Word recognition labels do not identify medicine locations on full prescription pages.",
            "Writer and source-prescription IDs are unavailable; independence is unverified.",
            "Reserve the upstream test images; create validation from upstream training and audit overlap with all other data before training.",
        ],
    }
    (destination / "audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main():
    destination = Path("data/expanded/rxhandbd")
    destination.mkdir(parents=True, exist_ok=True)
    archive = destination / "RxHandBD.zip"
    if not archive.exists():
        temporary = archive.with_suffix(".partial")
        print("Downloading the pinned RxHandBD dataset (about 33 MB)…", flush=True)
        urllib.request.urlretrieve(DOWNLOAD, temporary)
        temporary.replace(archive)
    print("Checking images, labels and duplicate hashes…", flush=True)
    report = audit_archive(archive, destination)
    print("Upstream training images:", report["raw_counts"]["train"])
    print("Reserved test images:", report["raw_counts"]["test"])
    print("Distinct medical text entries:", report["unique_text_entries"])
    print("Test images with text not seen in training:", report["test_images_with_text_not_in_train"])
    print("Cross-split duplicate groups:", report["cross_split_duplicate_groups"])
    print("Conflicting-label groups:", report["conflicting_label_groups"])
    print("Audit saved to:", destination / "audit.json")
    print("This prepares word-recognition data only. No new model has been trained yet.")


if __name__ == "__main__":
    main()
