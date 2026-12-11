"""Read the user's model archive without importing training libraries."""

import json
import shutil
import tempfile
from pathlib import Path
from zipfile import ZipFile


def prepare_model(archive, destination, force=False):
    required = {"config.json", "processor_config.json", "tokenizer.json", "model.safetensors"}
    if not force and all((destination / name).is_file() for name in required):
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(archive) as bundle:
        entries = []
        for entry in bundle.infolist():
            path = Path(entry.filename)
            if path.is_absolute() or ".." in path.parts or "\\" in entry.filename:
                raise ValueError("The model archive contains an unsafe file path.")
            if path.parts and path.parts[0] == "medicine_ocr_best" and not entry.is_dir():
                if len(path.parts) != 2 or entry.file_size > 600_000_000:
                    raise ValueError("Unexpected file in model archive.")
                entries.append(entry)
        if not required.issubset({Path(e.filename).name for e in entries}):
            raise ValueError("The archive is missing model or processor files.")
        if sum(e.file_size for e in entries) > 1_000_000_000:
            raise ValueError("Model archive is too large.")
        with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
            staged = Path(temporary) / "model"
            staged.mkdir()
            for entry in entries:
                with bundle.open(entry) as source, (staged / Path(entry.filename).name).open("wb") as target:
                    shutil.copyfileobj(source, target)
            if destination.exists():
                shutil.rmtree(destination)
            shutil.move(str(staged), str(destination))
    return destination


def read_summary(archive):
    with ZipFile(archive) as bundle:
        splits = json.loads(bundle.read("clean_splits.json"))
        results = json.loads(bundle.read("final_results.json"))
        history = json.loads(bundle.read("medicine_ocr_best/training_history.json"))
    names = sorted({row["text"] for row in splits["train"]}, key=str.casefold)
    return {
        "counts": {name: len(rows) for name, rows in splits.items()},
        "medicines": names,
        "epochs": len(history["history"]),
        "best_epoch": history["best_epoch"],
        "before": results["before_training"],
        "after": results["after_training"],
        "history": history["history"],
    }
