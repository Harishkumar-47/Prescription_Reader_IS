"""Extend a frozen split with audited mrdude20 handwriting, preserving test groups."""
import argparse
import csv
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.prepare_expanded_training import clean_rows, contains_name, normalized

SOURCE = "mrdude20/doctor-handwriting-recognition-dataset"


def extend(splits, root):
    tables = list(root.rglob("*.csv"))
    if len(tables) != 1:
        raise ValueError("Expected one filename,label table.")
    images = list(root.rglob("*.jpg"))
    by_name = {path.name: path for path in images}
    if len(by_name) != len(images):
        raise ValueError("Ambiguous image filenames.")
    rows = []
    with tables[0].open(encoding="utf-8-sig", newline="") as stream:
        for entry in csv.DictReader(stream):
            path = by_name[entry["filename"]]
            text = entry["label"].strip()
            if not text:
                raise ValueError("Empty transcription.")
            rows.append(dict(image=str(path.resolve()), text=text, source=SOURCE,
                             medicine_name=None, split="train"))
    unique, _ = clean_rows(rows)
    occupied = {r["pixel_sha256"] for group in splits.values() for r in group}
    excluded = {normalized(r["text"]) for r in splits["validation"] + splits["test"]}
    held = {normalized(r["medicine_name"]) for r in splits["test"]
            if r["evaluation_group"] == "open_vocabulary_medicines"}
    eligible = [r for r in unique if r["pixel_sha256"] not in occupied
                and normalized(r["text"]) not in excluded and not contains_name(r["text"], held)]
    labels = sorted({normalized(row["text"]) for row in eligible})
    if len(labels) < 2:
        raise ValueError("Insufficient independent labels after filtering.")
    random.Random(42).shuffle(labels)
    validation = set(labels[:max(1, round(len(labels) * 0.2))])
    result = {key: list(group) for key, group in splits.items()}
    for row in eligible:
        if normalized(row["text"]) in validation:
            row["split"] = "validation"
        result[row["split"]].append(row)
    return result


if __name__ == "__main__":
    import kagglehub
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    splits = json.loads(args.manifest.read_text())
    result = extend(splits, Path(kagglehub.dataset_download(SOURCE)))
    with args.output.open("x") as stream:
        json.dump(result, stream, indent=2)
    for key, rows in result.items():
        added = rows[len(splits[key]):]
        print(key, len(added), "additional crops,", len({normalized(r["text"]) for r in added}), "labels")
