"""Fine-tune TrOCR on Kaggle medicine-name crops; run with a CUDA GPU.

This evaluates word recognition, not complete prescription interpretation.
"""

import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path


MODEL_ID = "microsoft/trocr-small-handwritten"
EPOCHS = 8
MAX_LENGTH = 64
OUTPUT = Path("outputs/medicine_ocr")
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}


def aligned_token_loss(logits, labels, vocab_size=None, num_items_in_batch=None, ignore_index=-100, **kwargs):
    """Encoder-decoder inputs are already shifted; never shift targets again.

    Transformers 4.57 can route VisionEncoderDecoderModel to ForCausalLMLoss,
    which shifts these labels a second time. Use token-wise cross-entropy at
    the same positions, independently of the installed Transformers version.
    """
    import torch.nn.functional as functional

    if logits.shape[:-1] != labels.shape:
        raise ValueError("OCR logits and target tokens must have matching positions.")
    targets = labels.to(logits.device).reshape(-1)
    reduction = "mean" if num_items_in_batch is None else "sum"
    loss = functional.cross_entropy(logits.float().reshape(-1, logits.shape[-1]), targets,
                                    ignore_index=ignore_index, reduction=reduction)
    if num_items_in_batch is not None:
        if num_items_in_batch <= 0:
            raise ValueError("The target-token count must be positive.")
        loss = loss / num_items_in_batch
    return loss


def read_splits(root):
    """Resolve labels within each upstream split; never use generic-name labels."""
    splits = {}
    seen = defaultdict(list)
    for split, folder in [("train", "Training"), ("validation", "Validation"), ("test", "Testing")]:
        tables = [p for p in root.rglob("*.csv") if folder.lower() in [s.lower() for s in p.parts]]
        if len(tables) != 1:
            raise ValueError(f"Expected one CSV in {folder}; found {tables}. Inspect dataset_inventory.json.")
        table = tables[0]
        images = defaultdict(list)
        for path in table.parent.rglob("*"):
            if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS:
                images[path.name].append(path)
        rows = []
        used_paths = set()
        with table.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            columns = {name.strip().upper(): name for name in reader.fieldnames or []}
            if not {"IMAGE", "MEDICINE_NAME"}.issubset(columns):
                raise ValueError(f"Unexpected columns in {table}: {reader.fieldnames}")
            for row_number, row in enumerate(reader, start=2):
                filename = row[columns["IMAGE"]].strip().replace("\\", "/").split("/")[-1]
                text = row[columns["MEDICINE_NAME"]].strip()
                candidates = images.get(filename, [])
                if not text or len(candidates) != 1:
                    raise ValueError(f"Blank label or ambiguous/missing image at {table}:{row_number}")
                path = candidates[0]
                if path in used_paths:
                    raise ValueError(f"Image labeled twice: {path}")
                used_paths.add(path)
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                seen[digest].append((split, str(path.resolve()), text))
                rows.append({"image": str(path.resolve()), "text": text})
        if not rows:
            raise ValueError(f"No labeled rows for {split}")
        splits[split] = rows
        print(f"{split}: {len(rows)} labeled images", flush=True)

    overlap = [items for items in seen.values() if len({x[0] for x in items}) > 1]
    conflicts = [items for items in seen.values() if len({x[2] for x in items}) > 1]
    # Keep a single consistent copy, prioritizing held-out data. Conflicting
    # transcriptions cannot be resolved automatically: exclude every copy.
    priority = {"test": 0, "validation": 1, "train": 2}
    keep = set()
    removed = []
    for digest, items in seen.items():
        if len({item[2] for item in items}) > 1:
            removed.extend({"sha256": digest, "split": s, "image": p, "text": t,
                            "reason": "conflicting_labels"} for s, p, t in items)
            continue
        winner = min(items, key=lambda item: (priority[item[0]], item[1]))
        keep.add(winner[1])
        removed.extend({"sha256": digest, "split": s, "image": p, "text": t,
                        "reason": "duplicate", "kept_image": winner[1]}
                       for s, p, t in items if p != winner[1])
    cleaned = {name: [row for row in rows if row["image"] in keep]
               for name, rows in splits.items()}
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "data_audit.json").write_text(json.dumps({
        "cross_split_exact_duplicates": overlap,
        "conflicting_labels_for_identical_images": conflicts,
        "within_split_duplicate_groups": sum(
            any(sum(item[0] == split for item in items) > 1 for split in splits)
            for items in seen.values()),
        "policy": "Exclude conflicting labels; keep one consistent image, prioritizing test, validation, train. Original files unchanged.",
        "original_counts": {name: len(rows) for name, rows in splits.items()},
        "cleaned_counts": {name: len(rows) for name, rows in cleaned.items()},
        "removed_rows": removed,
        "limitation": "No writer IDs checked; hashes do not detect resized duplicates.",
    }, indent=2))
    print(f"Excluded {len(removed)} duplicate/conflicting rows; original files unchanged.", flush=True)
    for name, rows in cleaned.items():
        print(f"Cleaned {name}: {len(rows)} images", flush=True)
        if not rows:
            raise ValueError(f"Cleaning left {name} empty. Review outputs/medicine_ocr/data_audit.json; more independent data is needed.")
    return cleaned


def edit_distance(a, b):
    previous = list(range(len(b) + 1))
    for i, left in enumerate(a, 1):
        current = [i]
        for j, right in enumerate(b, 1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (left != right)))
        previous = current
    return previous[-1]


def score_text(predictions, references):
    if not references or len(predictions) != len(references):
        raise ValueError("Expected equally sized, nonempty predictions and references")
    # Normalize whitespace only; preserve spelling, capitalization, digits and units.
    predictions = [" ".join(x.split()) for x in predictions]
    references = [" ".join(x.split()) for x in references]
    return {
        "cer": sum(edit_distance(p, r) for p, r in zip(predictions, references)) / max(1, sum(map(len, references))),
        "wer": sum(edit_distance(p.split(), r.split()) for p, r in zip(predictions, references)) / max(1, sum(len(r.split()) for r in references)),
        "exact_match_accuracy": sum(p == r for p, r in zip(predictions, references)) / len(references),
    }


def main():
    import kagglehub
    import numpy as np
    import torch
    from PIL import Image
    from torch.utils.data import Dataset
    from transformers import (
        EarlyStoppingCallback, Seq2SeqTrainer, Seq2SeqTrainingArguments,
        TrOCRProcessor, VisionEncoderDecoderModel, default_data_collator, set_seed,
    )

    if not torch.cuda.is_available():
        raise RuntimeError("Select Runtime > Change runtime type > T4 GPU in Colab, then rerun.")
    set_seed(42)
    print("GPU:", torch.cuda.get_device_name(0), flush=True)
    root = Path(kagglehub.dataset_download("mamun1113/doctors-handwritten-prescription-bd-dataset"))
    splits = read_splits(root)
    processor = TrOCRProcessor.from_pretrained(MODEL_ID)
    model = VisionEncoderDecoderModel.from_pretrained(MODEL_ID)
    model.loss_function = aligned_token_loss
    tokenizer = processor.tokenizer
    start_id = tokenizer.cls_token_id
    if start_id is None:
        start_id = tokenizer.bos_token_id
    model.config.decoder_start_token_id = start_id
    model.config.pad_token_id = tokenizer.pad_token_id
    model.config.eos_token_id = tokenizer.eos_token_id
    model.generation_config.decoder_start_token_id = start_id
    model.generation_config.pad_token_id = tokenizer.pad_token_id
    model.generation_config.eos_token_id = tokenizer.eos_token_id
    model.generation_config.max_length = MAX_LENGTH
    model.generation_config.num_beams = 1

    class WordDataset(Dataset):
        def __init__(self, rows):
            self.rows = rows
            self.labels = []
            for row in rows:
                tokens = tokenizer(row["text"], padding="max_length", max_length=MAX_LENGTH, truncation=False).input_ids
                if len(tokens) > MAX_LENGTH:
                    raise ValueError("Label exceeds MAX_LENGTH; increase it before training.")
                self.labels.append(torch.tensor([t if t != tokenizer.pad_token_id else -100 for t in tokens]))
                with Image.open(row["image"]) as image:
                    image.verify()

        def __len__(self):
            return len(self.rows)

        def __getitem__(self, index):
            with Image.open(self.rows[index]["image"]) as image:
                # Composite transparent word crops onto white rather than black.
                rgba = image.convert("RGBA")
                background = Image.new("RGBA", rgba.size, "white")
                rgb = Image.alpha_composite(background, rgba).convert("RGB")
                pixels = processor(images=rgb, return_tensors="pt").pixel_values[0]
            return {"pixel_values": pixels, "labels": self.labels[index]}

    datasets = {name: WordDataset(rows) for name, rows in splits.items()}
    (OUTPUT / "split_manifest.json").write_text(json.dumps(splits, indent=2))

    def decode_predictions(result):
        predictions = result.predictions
        if isinstance(predictions, tuple):
            predictions = predictions[0]
        predictions = np.where(predictions < 0, tokenizer.pad_token_id, predictions)
        labels = np.where(result.label_ids == -100, tokenizer.pad_token_id, result.label_ids)
        return tokenizer.batch_decode(predictions, skip_special_tokens=True), tokenizer.batch_decode(labels, skip_special_tokens=True)

    def metrics(result):
        return score_text(*decode_predictions(result))

    args = Seq2SeqTrainingArguments(
        output_dir=str(OUTPUT / "checkpoints"),
        num_train_epochs=EPOCHS,
        per_device_train_batch_size=2,
        per_device_eval_batch_size=4,
        gradient_accumulation_steps=4,
        learning_rate=3e-5,
        weight_decay=0.01,
        warmup_ratio=0.1,
        fp16=True,
        eval_strategy="epoch",
        save_strategy="epoch",
        save_total_limit=2,
        load_best_model_at_end=True,
        metric_for_best_model="cer",
        greater_is_better=False,
        predict_with_generate=True,
        generation_max_length=MAX_LENGTH,
        generation_num_beams=1,
        logging_steps=50,
        report_to="none",
        dataloader_num_workers=0,
        seed=42,
    )
    trainer = Seq2SeqTrainer(
        model=model, args=args,
        train_dataset=datasets["train"], eval_dataset=datasets["validation"],
        processing_class=processor,
        data_collator=default_data_collator,
        compute_metrics=metrics,
        callbacks=[EarlyStoppingCallback(early_stopping_patience=3)],
    )
    print("Measuring pretrained baseline on the test split...", flush=True)
    baseline = trainer.predict(datasets["test"], metric_key_prefix="baseline")
    (OUTPUT / "baseline_metrics.json").write_text(json.dumps(baseline.metrics, indent=2))
    print("Training; checkpoint selection uses validation CER...", flush=True)
    trainer.train()
    export = OUTPUT / "model"
    trainer.save_model(str(export))
    processor.save_pretrained(str(export))
    print("Evaluating the selected checkpoint on the same test split...", flush=True)
    trained = trainer.predict(datasets["test"], metric_key_prefix="finetuned")
    predictions, references = decode_predictions(trained)
    with (OUTPUT / "test_predictions.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["image", "reference", "prediction"])
        writer.writerows((row["image"], reference, prediction) for row, reference, prediction in zip(splits["test"], references, predictions))
    results = {
        "model_id": MODEL_ID,
        "baseline": baseline.metrics,
        "finetuned": trained.metrics,
        "best_checkpoint": trainer.state.best_model_checkpoint,
        "split_counts": {name: len(rows) for name, rows in splits.items()},
        "scope": "Medicine-name crops only. Exact duplicates removed with held-out priority; conflicting labels excluded. Writer independence is unverified. No full-prescription accuracy measured. Cleaned benchmark differs from original upstream splits.",
    }
    (OUTPUT / "results.json").write_text(json.dumps(results, indent=2))
    print(json.dumps(results, indent=2))
    print(f"Saved model and processor: {export}")


if __name__ == "__main__":
    main()
