"""Prepare real word data with cross-source deduplication and unseen-name holdout.

No model labels or synthetic handwriting enter this dataset. RxHandBD contains
general medical text, so only the Kaggle medicine-labeled rows count toward the
medicine-name benchmark. Test images never enter training or validation.
"""

import argparse
import hashlib
import json
import random
import re
import sys
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import audit_expanded_data as rx
from scripts import train_medicine_ocr as original
from scripts.evaluate import normalized

COMMON_TARGETS = ("Dolo", "Crocin", "Calpol", "Paracetamol", "Cetirizine", "Amoxicillin",
                  "Azithromycin", "Ibuprofen", "Pantoprazole", "Metformin")


def common_coverage(splits, targets=COMMON_TARGETS):
    """Count human-labeled text mentioning a target; never manufacture labels."""
    return {name: {split: sum(contains_name(row["text"], {normalized(name)}) for row in rows)
                   for split, rows in splits.items()} for name in targets}


def contains_name(text, names):
    text = normalized(text)
    return any(re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text) for name in names)


def clean_rows(rows):
    """Compare decoded pixels as well as file bytes, excluding label conflicts."""
    from PIL import Image, ImageOps

    grouped = defaultdict(list)
    for record in rows:
        row = dict(record)
        with Image.open(row["image"]) as image:
            rgba = ImageOps.exif_transpose(image).convert("RGBA")
            rgb = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB")
            digest = hashlib.sha256(str(rgb.size).encode() + rgb.tobytes()).hexdigest()
        row["sha256"] = hashlib.sha256(Path(row["image"]).read_bytes()).hexdigest()
        row["pixel_sha256"] = digest
        grouped[digest].append(row)
    kept, removed = [], []
    priority = {"test": 0, "validation": 1, "train": 2}
    for group in grouped.values():
        # Case differences alone do not constitute a transcription conflict.
        if len({normalized(r["text"]) for r in group}) > 1:
            removed.extend(dict(r, reason="conflicting_labels") for r in group)
            continue
        group.sort(key=lambda r: (priority[r["split"]], r["source"], r["image"]))
        kept.append(group[0])
        removed.extend(dict(r, reason="duplicate_pixels") for r in group[1:])
    return kept, removed


def make_splits(rows, seed=42, open_fraction=0.15, validation_fraction=0.15):
    if not 0 < open_fraction < 1 or not 0 < validation_fraction < 1:
        raise ValueError("Fractions must be strictly between zero and one.")
    rows, removed = clean_rows(rows)
    names = sorted({normalized(r["medicine_name"]) for r in rows if r.get("medicine_name")})
    if len(names) < 2:
        raise ValueError("At least two verified medicine names are required.")
    rng = random.Random(seed)
    rng.shuffle(names)
    held_out = set(names[:min(len(names)-1, max(1, round(len(names)*open_fraction)))])
    splits = {"train": [], "validation": [], "test": []}
    rx_train = []
    for row in rows:
        row["upstream_split"] = row["split"]
        if row.get("medicine_name") and normalized(row["medicine_name"]) in held_out:
            row["split"] = "test"
            row["evaluation_group"] = "open_vocabulary_medicines"
        elif contains_name(row["text"], held_out):
            # Also exclude strength-bearing variants and case variants in RxHandBD.
            removed.append(dict(row, reason="mentions_held_out_medicine"))
            continue
        elif row["source"] == "rxhandbd" and row["split"] == "train":
            rx_train.append(row)
            continue
        splits[row["split"]].append(row)
    rng.shuffle(rx_train)
    count = min(len(rx_train)-1, max(1, round(len(rx_train)*validation_fraction))) if len(rx_train)>1 else 0
    for i, row in enumerate(rx_train):
        row["split"] = "validation" if i < count else "train"
        splits[row["split"]].append(row)
    trained_names = {normalized(r["medicine_name"]) for r in splits["train"] if r.get("medicine_name")}
    trained_text = {normalized(r["text"]) for r in splits["train"]}
    for row in splits["test"]:
        if row.get("medicine_name"):
            row["evaluation_group"] = ("closed_vocabulary_medicines" if normalized(row["medicine_name"]) in trained_names
                                       else "open_vocabulary_medicines")
        else:
            row["evaluation_group"] = ("seen_medical_text" if normalized(row["text"]) in trained_text
                                       else "unseen_medical_text")
    if any(not values for values in splits.values()):
        raise ValueError("A split is empty after cleaning; inspect source data.")
    if any(contains_name(r["text"], held_out) for r in splits["train"] + splits["validation"]):
        raise ValueError("Held-out medicine appears in training or validation text.")
    report = {
        "seed": seed, "held_out_medicine_names": sorted(held_out),
        "counts": {name: len(values) for name, values in splits.items()},
        "by_source": {name: dict(Counter(r["source"] for r in values)) for name, values in splits.items()},
        "test_groups": dict(Counter(r["evaluation_group"] for r in splits["test"])),
        "common_medicine_coverage": common_coverage(splits),
        "removed": removed,
        "limitations": ["No writer/source-prescription IDs; writer independence is unverified.",
                        "Pixel hashes do not detect resized or slightly altered duplicates.",
                        "Medicine-name holdout covers verified MEDICINE_NAME labels, not untyped RxHandBD instructions.",
                        "Held-out names may have appeared in the upstream pretrained model; unseen refers to this fine-tuning run.",
                        "Name holdout changes upstream split counts. Test data never selects checkpoints."],
    }
    return splits, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("data/expanded/run_v2"))
    parser.add_argument("--kaggle-root", type=Path)
    parser.add_argument("--rx-archive", type=Path)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    destination = args.output.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    if args.kaggle_root:
        root = args.kaggle_root
    else:
        import kagglehub
        root = Path(kagglehub.dataset_download("mamun1113/doctors-handwritten-prescription-bd-dataset"))
    original.OUTPUT = destination / "original_audit"
    records = []
    for split, rows in original.read_splits(root).items():
        records.extend(dict(r, split=split, source="original_kaggle", medicine_name=r["text"]) for r in rows)
    archive = args.rx_archive or destination / "RxHandBD.zip"
    if not archive.exists():
        print("Downloading pinned RxHandBD v1…", flush=True)
        temporary = archive.with_suffix(".partial")
        with urllib.request.urlopen(rx.DOWNLOAD, timeout=120) as response, temporary.open("wb") as stream:
            import shutil
            shutil.copyfileobj(response, stream)
        temporary.replace(archive)
    audit = rx.audit_archive(archive, destination / "rxhandbd")
    records.extend(dict(r, source="rxhandbd", medicine_name=None) for r in audit["records"])
    splits, report = make_splits(records, seed=args.seed)
    (destination / "splits.json").write_text(json.dumps(splits, indent=2), encoding="utf-8")
    (destination / "data_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    for name, values in splits.items():
        (destination / f"{name}.json").write_text(json.dumps(values, indent=2), encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k != "removed"}, indent=2))
    print("Prepared:", destination / "splits.json")
    print("No training has run yet.")


if __name__ == "__main__":
    main()
