"""Continue the prepared Colab training session using `%run -i`.

Requires the model, processor, loaders, optimizer, scaler, expanded_splits,
validation_metrics and evaluate_expanded objects from the step-by-step notebook.
This script does not use test images for checkpoint selection.
"""

import csv
import hashlib
import json
import math
import random
from pathlib import Path

import torch
from tqdm.auto import tqdm


EXP_MAX_EPOCHS = 8  # Total epochs, including the completed first epoch.
EXP_PATIENCE = 3
EXP_ACCUMULATION = 8
EXP_MODEL_NAME = "microsoft/trocr-base-handwritten"
exp_root = Path("expanded_training")
exp_best = exp_root / "best_model"
exp_last = exp_root / "last_state.pt"

exp_required = [
    "model", "processor", "loaders", "optimizer", "scaler", "device",
    "expanded_splits", "validation_metrics", "evaluate_expanded",
]
exp_missing = [name for name in exp_required if name not in globals()]
if exp_missing:
    raise RuntimeError(
        "Run this in the prepared Colab notebook with `%run -i "
        "continue_expanded_training.py`. Missing notebook objects: "
        + ", ".join(exp_missing)
    )
if not torch.cuda.is_available():
    raise RuntimeError("Select a T4 GPU runtime before continuing training.")
if not Path("expanded_splits.json").is_file():
    raise RuntimeError("expanded_splits.json is missing. Restore the prepared data first.")

exp_root.mkdir(exist_ok=True)
exp_manifest_hash = hashlib.sha256(Path("expanded_splits.json").read_bytes()).hexdigest()
exp_scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(
    optimizer, mode="min", factor=0.5, patience=1, min_lr=1e-6
)


def expanded_selection_score(metrics):
    """Give each data source equal weight when selecting a checkpoint."""
    values = [row["character_error_rate"] for row in metrics["by_source"].values()]
    if not values or not all(math.isfinite(value) for value in values):
        raise ValueError("Validation returned an invalid character error rate.")
    return sum(values) / len(values)


def expanded_save_best(epoch, metrics, readings=None):
    print(f"Saving best model from epoch {epoch}…", flush=True)
    model.save_pretrained(exp_best)
    processor.save_pretrained(exp_best)
    report = {
        "epoch": epoch,
        "base_model": EXP_MODEL_NAME,
        "selection": "mean of per-source validation character error rates",
        "validation": metrics,
        "counts": {name: len(rows) for name, rows in expanded_splits.items()},
        "scope": "Word and short-text recognition only. Full-page medicine detection is not trained by this script.",
        "limitations": "Medical text labels include instructions and strengths, not just medicine names. Writer independence is unverified.",
    }
    (exp_best / "model_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    if readings is not None:
        with (exp_best / "validation_readings.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=["image", "source", "reference", "prediction"])
            writer.writeheader()
            writer.writerows(readings)


def expanded_save_recovery(epoch):
    print("Saving recovery checkpoint (several GB)…", flush=True)
    temporary = exp_last.with_suffix(".tmp")
    torch.save({
        "format": 1,
        "base_model": EXP_MODEL_NAME,
        "manifest_sha256": exp_manifest_hash,
        "epoch": epoch,
        "model": model.state_dict(),
        "optimizer": optimizer.state_dict(),
        "scaler": scaler.state_dict(),
        "scheduler": exp_scheduler.state_dict(),
        "best_score": exp_best_score,
        "best_epoch": exp_best_epoch,
        "stale_epochs": exp_stale,
        "history": exp_history,
        "python_rng": random.getstate(),
        "torch_rng": torch.get_rng_state(),
        "cuda_rng": torch.cuda.get_rng_state_all(),
    }, temporary)
    temporary.replace(exp_last)
    (exp_root / "history.json").write_text(json.dumps({
        "best_epoch": exp_best_epoch,
        "best_source_balanced_cer": exp_best_score,
        "history": exp_history,
    }, indent=2), encoding="utf-8")


if exp_last.exists():
    print("Restoring the last completed epoch…", flush=True)
    exp_saved = torch.load(exp_last, map_location="cpu", weights_only=True)
    if exp_saved["manifest_sha256"] != exp_manifest_hash or exp_saved["base_model"] != EXP_MODEL_NAME:
        raise RuntimeError("The checkpoint belongs to different data or a different model. Stop and review the training folder.")
    model.load_state_dict(exp_saved["model"])
    optimizer.load_state_dict(exp_saved["optimizer"])
    scaler.load_state_dict(exp_saved["scaler"])
    exp_scheduler.load_state_dict(exp_saved["scheduler"])
    exp_best_score = exp_saved["best_score"]
    exp_best_epoch = exp_saved["best_epoch"]
    exp_stale = exp_saved["stale_epochs"]
    exp_history = exp_saved["history"]
    exp_start = exp_saved["epoch"] + 1
    random.setstate(exp_saved["python_rng"])
    torch.set_rng_state(exp_saved["torch_rng"])
    torch.cuda.set_rng_state_all(exp_saved["cuda_rng"])
    del exp_saved
    torch.cuda.empty_cache()
else:
    # This branch expects the epoch-1 model and optimizer still in notebook memory.
    exp_best_score = expanded_selection_score(validation_metrics)
    exp_best_epoch = 1
    exp_stale = 0
    exp_start = 2
    exp_history = [{
        "epoch": 1,
        "training_loss": globals().get("average_training_loss"),
        "validation": validation_metrics,
        "selection_score": exp_best_score,
    }]
    exp_scheduler.step(exp_best_score)
    expanded_save_best(1, validation_metrics, globals().get("validation_readings"))
    expanded_save_recovery(1)

print(f"Continuing from epoch {exp_start}, up to {EXP_MAX_EPOCHS} total epochs.", flush=True)
for exp_epoch in range(exp_start, EXP_MAX_EPOCHS + 1):
    if exp_stale >= EXP_PATIENCE:
        break
    model.train()
    optimizer.zero_grad(set_to_none=True)
    exp_total_loss = 0.0
    exp_updates = 0
    exp_batches = len(loaders["train"])
    exp_progress = tqdm(loaders["train"], desc=f"Expanded training epoch {exp_epoch}")
    for exp_step, exp_batch in enumerate(exp_progress):
        exp_window = min(EXP_ACCUMULATION, exp_batches - (exp_step // EXP_ACCUMULATION) * EXP_ACCUMULATION)
        with torch.autocast(device_type="cuda", dtype=torch.float16):
            exp_output = model(
                pixel_values=exp_batch["pixel_values"].to(device),
                labels=exp_batch["labels"].to(device),
            )
            exp_raw_loss = exp_output.loss
            exp_loss = exp_raw_loss / exp_window
        if not torch.isfinite(exp_raw_loss):
            raise RuntimeError("Non-finite loss detected. Stop and share the error; the previous completed epoch is saved.")
        scaler.scale(exp_loss).backward()
        exp_total_loss += exp_raw_loss.item()
        if (exp_step + 1) % EXP_ACCUMULATION == 0 or exp_step + 1 == exp_batches:
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            exp_previous_scale = scaler.get_scale()
            scaler.step(optimizer)
            scaler.update()
            exp_updates += int(scaler.get_scale() >= exp_previous_scale)
            optimizer.zero_grad(set_to_none=True)
        exp_progress.set_postfix(loss=f"{exp_raw_loss.item():.4f}")
    if exp_updates == 0:
        raise RuntimeError("No optimizer updates succeeded. Stop and share this message.")

    exp_metrics, exp_readings = evaluate_expanded(
        loaders["validation"], f"Validating expanded epoch {exp_epoch}"
    )
    exp_score = expanded_selection_score(exp_metrics)
    exp_scheduler.step(exp_score)
    exp_history.append({
        "epoch": exp_epoch,
        "training_loss": exp_total_loss / exp_batches,
        "validation": exp_metrics,
        "selection_score": exp_score,
        "successful_updates": exp_updates,
        "next_learning_rate": optimizer.param_groups[0]["lr"],
    })
    print(f"\nEpoch {exp_epoch} completed.", flush=True)
    for exp_source, exp_source_metrics in exp_metrics["by_source"].items():
        print(f"  {exp_source}: exact match {exp_source_metrics['exact_match_accuracy']:.2%}, character errors {exp_source_metrics['character_error_rate']:.2%}", flush=True)
    if exp_score < exp_best_score:
        exp_best_score = exp_score
        exp_best_epoch = exp_epoch
        exp_stale = 0
        expanded_save_best(exp_epoch, exp_metrics, exp_readings)
    else:
        exp_stale += 1
        print(f"No improvement for {exp_stale} epoch(s).", flush=True)
    expanded_save_recovery(exp_epoch)

print("\nTRAINING FINISHED", flush=True)
print("Best epoch:", exp_best_epoch)
print("Best model:", exp_best)
print("Recovery checkpoint:", exp_last)
print("Test images have not been used for checkpoint selection.")
if exp_stale >= EXP_PATIENCE:
    print("Stopped early because validation stopped improving.")
