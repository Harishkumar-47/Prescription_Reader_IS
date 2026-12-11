"""Read the user's model archive without importing training libraries."""

import json
import shutil
import tempfile
from pathlib import Path
from zipfile import ZipFile

MAX_WEIGHT_FILE_BYTES = 2_000_000_000
MAX_MODEL_BYTES = 4_000_000_000


def checkpoint_ready(directory):
    """Support both the original small export and the expanded base export."""
    directory = Path(directory)
    if not (directory / "config.json").is_file():
        return False
    if not any((directory / name).is_file() for name in ("processor_config.json", "preprocessor_config.json")):
        return False
    tokenizer = (directory / "tokenizer.json").is_file() or (directory / "sentencepiece.bpe.model").is_file()
    tokenizer = tokenizer or all((directory / name).is_file() for name in ("vocab.json", "merges.txt"))
    if not tokenizer:
        return False
    if (directory / "model.safetensors").is_file():
        return True
    index = directory / "model.safetensors.index.json"
    if not index.is_file():
        return False
    try:
        weights = json.loads(index.read_text(encoding="utf-8")).get("weight_map", {})
        if not isinstance(weights, dict) or not weights:
            return False
        shards = set(weights.values())
        return all(isinstance(name, str) and Path(name).name == name and "\\" not in name
                   and name.endswith(".safetensors") and (directory / name).is_file() for name in shards)
    except (ValueError, OSError, TypeError):
        return False


def prepare_model(archive, destination, force=False):
    destination = Path(destination)
    if not force and checkpoint_ready(destination):
        return destination
    if destination.is_symlink():
        raise ValueError("Install into a real model directory instead of replacing a symbolic link.")
    if destination.exists() and any(destination.iterdir()) and not force:
        raise ValueError("The checkpoint directory is incomplete. Review it before using --force.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(archive) as bundle:
        entries = []
        prefixes = set()
        filenames = set()
        if len(bundle.infolist()) > 256:
            raise ValueError("Unexpected number of files in model archive.")
        for entry in bundle.infolist():
            path = Path(entry.filename)
            mode = entry.external_attr >> 16
            if path.is_absolute() or ".." in path.parts or "\\" in entry.filename or mode & 0o170000 == 0o120000:
                raise ValueError("The model archive contains an unsafe file path.")
            if path.parts and path.parts[0] in {"medicine_ocr_best", "model", "best_model"} and not entry.is_dir():
                if (len(path.parts) != 2 or entry.file_size > MAX_WEIGHT_FILE_BYTES
                        or path.suffix not in {".json", ".txt", ".model", ".safetensors"}):
                    raise ValueError("Unexpected file in model archive.")
                if path.name in filenames:
                    raise ValueError("Duplicate or ambiguous model files in archive.")
                filenames.add(path.name)
                prefixes.add(path.parts[0])
                entries.append(entry)
        if len(prefixes) != 1:
            raise ValueError("Expected one model directory in archive.")
        if sum(e.file_size for e in entries) > MAX_MODEL_BYTES:
            raise ValueError("Model archive is too large.")
        with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
            staged = Path(temporary) / "model"
            staged.mkdir()
            for entry in entries:
                with bundle.open(entry) as source, (staged / Path(entry.filename).name).open("wb") as target:
                    shutil.copyfileobj(source, target)
            if not checkpoint_ready(staged):
                raise ValueError("The archive is missing model, processor, tokenizer or weight-shard files.")
            previous = Path(temporary) / "previous"
            if destination.exists():
                destination.rename(previous)
            try:
                staged.rename(destination)
            except OSError:
                if previous.exists():
                    previous.rename(destination)
                raise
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
