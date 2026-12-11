"""Evaluate raw OCR separately for seen and unseen medicine names.

Commands: score precomputed predictions, read images with a checkpoint, or split
data by whole medicine names. No combined headline score is produced.
"""

import argparse
import base64
import csv
import hashlib
import io
import json
import random
import sys
import unicodedata
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from prescription.reference import normalize_name


def normalized(text, case_sensitive=False):
    value = " ".join(unicodedata.normalize("NFKC", text).split())
    return value if case_sensitive else value.casefold()


def reference_text(row):
    for key in ("reference", "correct_name", "text", "MEDICINE_NAME", "medicine_name"):
        if key in row and isinstance(row[key], str) and row[key].strip():
            return row[key]
    raise ValueError("Each record needs a nonempty reference, correct_name, text or MEDICINE_NAME.")


def medicine_identity(row):
    # Explicit canonical names allow strength variants / brand aliases to share a group.
    explicit = row.get("medicine_name") or row.get("MEDICINE_NAME")
    name = explicit or reference_text(row)
    if not isinstance(name, str) or not name.strip():
        raise ValueError("medicine_name must be nonempty text.")
    if not explicit and any(character.isdigit() for character in name):
        raise ValueError("Labels containing numbers need an explicit canonical medicine_name; strength variants must not be treated as unseen medicines.")
    # Name membership remains insensitive to case even when OCR scoring is case-sensitive.
    identity = normalize_name(name)
    if not identity:
        raise ValueError("A medicine name cannot consist only of punctuation.")
    return identity


def read_rows(path, partition=None):
    path = Path(path)
    if path.suffix.lower() == ".zip":
        with ZipFile(path) as archive:
            if partition:
                rows = json.loads(archive.read("clean_splits.json"))[partition]
            else:
                rows = list(csv.DictReader(io.StringIO(archive.read("test_predictions.csv").decode("utf-8-sig"))))
    elif path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
    else:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            if partition and partition in data:
                rows = data[partition]
            elif isinstance(data.get("records"), list):
                rows = data["records"]
            else:
                raise ValueError("Choose a partition from a split manifest, or supply a JSON list / records list.")
        else:
            rows = data
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("Expected a list of record objects.")
    if partition:
        rows = [row for row in rows if row.get("split", partition) == partition]
    for row in rows:
        reference_text(row)
        image = row.get("image") or row.get("IMAGE")
        if isinstance(image, str) and image and not Path(image).is_absolute():
            # Support both relative manifests and the original Kaggle *_words folders.
            candidates = [path.parent / image, path.parent / f"{path.stem.split('_labels')[0]}_words" / image, Path(image)]
            resolved = next((candidate for candidate in candidates if candidate.is_file()), candidates[0])
            row["image"] = str(resolved.resolve())
    return rows


def edit_distance(a, b):
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, left in enumerate(a, 1):
        current = [i]
        for j, right in enumerate(b, 1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j-1] + (left != right)))
        previous = current
    return previous[-1]


def metrics(rows, case_sensitive=False):
    if not rows:
        return {"examples": 0, "exact_match": None, "cer": None, "wer": None}
    pairs = []
    for row in rows:
        prediction = row.get("prediction")
        if not isinstance(prediction, str):
            raise ValueError("Each scored record requires prediction text; an empty prediction is allowed.")
        pairs.append((normalized(prediction, case_sensitive), normalized(reference_text(row), case_sensitive)))
    return {
        "examples": len(pairs),
        "exact_match": sum(prediction == reference for prediction, reference in pairs) / len(pairs),
        "cer": sum(edit_distance(prediction, reference) for prediction, reference in pairs) / sum(len(reference) for _, reference in pairs),
        "wer": sum(edit_distance(prediction.split(), reference.split()) for prediction, reference in pairs) / sum(len(reference.split()) for _, reference in pairs),
    }


def evaluate(predictions, training, case_sensitive=False):
    if not training:
        raise ValueError("Training-name provenance is empty; seen/unseen membership cannot be established.")
    names = {medicine_identity(row) for row in training}
    closed = [row for row in predictions if medicine_identity(row) in names]
    opened = [row for row in predictions if medicine_identity(row) not in names]
    return {
        "case_sensitive": case_sensitive,
        "prediction_type": "raw OCR; no fuzzy correction",
        "closed_vocabulary": metrics(closed, case_sensitive),
        "open_vocabulary": metrics(opened, case_sensitive),
    }


def split_by_name(rows, open_fraction=0.2, closed_fraction=0.2, seed=42):
    """Hold out every example of selected names; deduplicate before partitioning."""
    if not 0 < open_fraction < 1 or not 0 <= closed_fraction < 1:
        raise ValueError("open_fraction must be between 0 and 1; closed_fraction must be in [0, 1).")
    groups = {}
    seen_images = {}
    for index, row in enumerate(rows):
        name = medicine_identity(row)
        image = row.get("image") or row.get("IMAGE")
        if image:
            path = Path(image)
            identity = ("sha256", hashlib.sha256(path.read_bytes()).hexdigest()) if path.is_file() else ("path", str(path))
        else:
            identity = ("row", index)
        annotation = (name, normalized(reference_text(row), case_sensitive=True))
        if identity in seen_images:
            if seen_images[identity] != annotation:
                raise ValueError("The same image has conflicting medicine names or transcriptions. Resolve it before splitting.")
            continue
        seen_images[identity] = annotation
        groups.setdefault(name, []).append(dict(row))
    names = sorted(groups)
    if len(names) < 2:
        raise ValueError("At least two distinct medicine names are needed for a name-held-out split.")
    rng = random.Random(seed)
    rng.shuffle(names)
    count = max(1, min(len(names)-1, round(len(names)*open_fraction)))
    held_out = set(names[:count])
    result = {"train": [], "closed_test": [], "open_test": []}
    for name in sorted(groups):
        samples = groups[name]
        rng.shuffle(samples)
        if name in held_out:
            result["open_test"].extend(samples)
            continue
        take = 0
        if closed_fraction and len(samples) > 1:
            take = min(len(samples)-1, max(1, round(len(samples)*closed_fraction)))
        result["closed_test"].extend(samples[:take])
        result["train"].extend(samples[take:])
    # Update stale source partition labels; they must not survive a deliberate new split.
    for partition, records in result.items():
        for row in records:
            row.setdefault("reference", reference_text(row))
            row["split"] = partition
            row["medicine_name"] = medicine_identity(row)
    assert not ({medicine_identity(row) for row in result["train"]} & held_out)
    return result


def infer_rows(rows, model_dir):
    from prescription.recognizer import Recognizer
    reader = Recognizer(Path(model_dir))
    output = []
    for index, row in enumerate(rows, 1):
        image = row.get("image") or row.get("IMAGE")
        if not isinstance(image, str):
            raise ValueError("Image inference needs image paths in the manifest.")
        encoded = base64.b64encode(Path(image).read_bytes()).decode()
        prediction, _ = reader.predict(encoded)
        output.append({**row, "prediction": prediction})
        print(f"Read {index}/{len(rows)}", file=sys.stderr)
    return output


def print_report(report):
    for key, title in (("closed_vocabulary", "CLOSED vocabulary (names seen in fine-tuning)"), ("open_vocabulary", "OPEN vocabulary (names absent from fine-tuning)")):
        score = report[key]
        print(f"\n{title}\nExamples: {score['examples']}")
        for label, metric in (("Exact-match", "exact_match"), ("CER", "cer"), ("WER", "wer")):
            value = score[metric]
            print(f"{label}: " + ("N/A — no examples" if value is None else f"{value:.2%}"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    split = commands.add_parser("split", help="Create a new fine-tuning split holding out entire names")
    split.add_argument("--input", type=Path, required=True)
    split.add_argument("--output-dir", type=Path, required=True)
    split.add_argument("--partition", default="train", help="Use only this partition of already-split data")
    split.add_argument("--open-fraction", type=float, default=0.2)
    split.add_argument("--closed-fraction", type=float, default=0.2)
    split.add_argument("--seed", type=int, default=42)
    for command in ("score", "read"):
        child = commands.add_parser(command)
        child.add_argument("--train", type=Path, required=True, help="Manifest actually used to fine-tune this checkpoint")
        child.add_argument("--case-sensitive", action="store_true")
        child.add_argument("--output", type=Path)
        if command == "score":
            child.add_argument("--predictions", type=Path, required=True)
        else:
            child.add_argument("--test", type=Path, required=True)
            child.add_argument("--partition", default="test")
            child.add_argument("--model-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "split":
        parts = split_by_name(read_rows(args.input, args.partition), args.open_fraction, args.closed_fraction, args.seed)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        for name, records in parts.items():
            (args.output_dir / f"{name}.json").write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
        print("New split created. Retrain on train.json before claiming open-vocabulary performance.")
        for name, records in parts.items():
            print(f"{name}: {len(records)} examples, {len({medicine_identity(row) for row in records})} names")
        return
    training = read_rows(args.train, "train")
    predictions = read_rows(args.predictions) if args.command == "score" else infer_rows(read_rows(args.test, args.partition), args.model_dir)
    report = evaluate(predictions, training, args.case_sensitive)
    report["training_manifest"] = str(args.train)
    print_report(report)
    if args.output:
        args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError) as error:
        raise SystemExit(str(error))
