"""Fine-tune the complete TrOCR base model on audited multi-source word data.

Independent of notebook memory. Resume with --resume. Only validation CER
selects checkpoints; test reports distinguish medicine names from medical text.
"""

import argparse
import csv
import hashlib
import json
import math
import random
import shutil
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.evaluate import metrics
from scripts.export_ocr_checkpoint import export_checkpoint
from scripts.train_medicine_ocr import aligned_token_loss

MODEL_ID = "microsoft/trocr-base-handwritten"


def optimizer_groups(model):
    # Include a possible encoder-to-decoder projection, not just decoder weights.
    return [{"params": [p for name,p in model.named_parameters() if name.startswith("encoder.")], "lr":1e-5},
            {"params": [p for name,p in model.named_parameters() if not name.startswith("encoder.")], "lr":3e-5}]


def validate_manifest(splits):
    from PIL import Image, ImageOps
    if set(splits)-{"train","validation","test"}:
        raise ValueError("Keep calibration and locked final pages outside training")
    seen = set()
    files = {}
    owners = {}
    signatures = {}
    for split in ("train", "validation", "test"):
        if not splits.get(split):
            raise ValueError(f"Missing or empty {split} split.")
        for row in splits[split]:
            if not isinstance(row.get("text"), str) or not row["text"].strip():
                raise ValueError("Every image needs a nonblank human transcription.")
            digest = row.get("pixel_sha256")
            if not digest or digest in seen:
                raise ValueError("Missing pixel audit or duplicate image across/within splits.")
            seen.add(digest)
            if row.get("locked") or row.get("split") in ("final","calibration") or (row.get("synthetic") and split!="train"):
                raise ValueError("Forbidden partition or synthetic leakage")
            for field in ("patient","prescription","page","doctor","clinic","original","source_id","writer_id"):
                if row.get(field) and owners.setdefault((field,row[field]),split)!=split:
                    raise ValueError("Cross-partition group "+field)
            if not Path(row["image"]).is_file():
                raise ValueError(f"Missing image: {row['image']}")

            path=Path(row["image"])
            raw=hashlib.sha256(path.read_bytes()).hexdigest()
            with Image.open(path) as im:
                rgba=ImageOps.exif_transpose(im).convert("RGBA")
                rgb=Image.alpha_composite(Image.new("RGBA",rgba.size,"white"),rgba).convert("RGB")
                pixels=hashlib.sha256(str(rgb.size).encode()+rgb.tobytes()).hexdigest()
            if pixels!=digest or raw!=row.get("sha256",raw) or raw in files:
                raise ValueError("Changed or duplicate file. Rebuild the manifest.")
            files[raw]=pixels
            # Normalize scale and right-angle rotation for an additional
            # duplicate check. Flat artifacts have no useful stroke pattern.
            gray=rgb.convert("L")
            if gray.getextrema()[1]-gray.getextrema()[0]>=12:
                for angle in (0,90,180,270):
                    orientation=gray.rotate(angle,expand=True).resize((48,48)).tobytes()
                    average=sum(orientation)/len(orientation)
                    relative=bytes(min(255,max(0,round(v-average)+128))//16 for v in orientation)
                    fingerprint=hashlib.sha256(relative).hexdigest()
                    if signatures.setdefault(fingerprint,split)!=split:
                        raise ValueError("Cross-partition resized or rotated image; review common source.")

    return hashlib.sha256(json.dumps(files,sort_keys=True).encode()).hexdigest()


def accumulation_window(step, batches, accumulation):
    return min(accumulation, batches - (step // accumulation) * accumulation)


def grouped_scores(readings, field):
    groups = defaultdict(list)
    for row in readings:
        groups[row[field]].append(row)
    return {name: metrics(rows) for name, rows in sorted(groups.items())}


def selection_score(report):
    values = [entry["cer"] for entry in report.values()]
    if not values or not all(isinstance(x, (int, float)) and math.isfinite(x) for x in values):
        raise ValueError("Invalid per-source validation CER.")
    return sum(values) / len(values)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("outputs/expanded_ocr_v3"))
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--batch-size", type=int, default=2)
    parser.add_argument("--accumulation", type=int, default=8)
    parser.add_argument("--patience", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--development-test", action="store_true",help="Explicitly evaluate the development test partition after training.")
    parser.add_argument("--start-from", type=Path, help="Continue from a local best_model with a fresh optimizer")
    args = parser.parse_args()
    if min(args.epochs, args.batch_size, args.accumulation, args.patience) < 1:
        raise ValueError("Epochs, batch size, accumulation and patience must be positive.")

    import torch
    from PIL import Image, ImageEnhance, ImageOps
    from torch.utils.data import DataLoader, Dataset
    from tqdm.auto import tqdm
    from transformers import TrOCRProcessor, VisionEncoderDecoderModel, set_seed

    if not torch.cuda.is_available():
        raise RuntimeError("A CUDA GPU is required. Choose a T4 GPU in Colab, then retry.")
    set_seed(args.seed)
    device = torch.device("cuda")
    manifest_bytes = args.manifest.read_bytes()
    digest = hashlib.sha256(manifest_bytes).hexdigest()
    splits = json.loads(manifest_bytes)
    fingerprint=validate_manifest(splits)
    output = args.output.resolve()
    recovery = output / "last_state.pt"
    best_dir = output / "best_model"
    if output.exists() and any(output.iterdir()) and not args.resume:
        raise ValueError("Output is not empty. Use --resume or a new output folder.")
    if args.resume and not recovery.is_file():
        raise ValueError("No recovery checkpoint found. Resume needs last_state.pt.")
    output.mkdir(parents=True, exist_ok=True)
    initial = str(args.start_from.resolve()) if args.start_from else MODEL_ID
    processor = TrOCRProcessor.from_pretrained(initial, use_fast=False)
    model = VisionEncoderDecoderModel.from_pretrained(initial).to(device)
    model.loss_function = aligned_token_loss
    tokenizer = processor.tokenizer
    start = tokenizer.cls_token_id if tokenizer.cls_token_id is not None else tokenizer.bos_token_id
    for config in (model.config, model.generation_config):
        config.decoder_start_token_id = start
        config.pad_token_id = tokenizer.pad_token_id
        config.eos_token_id = tokenizer.eos_token_id
    model.generation_config.num_beams = 1
    model.generation_config.max_length = 32
    # Keep inference preprocessing identical to prescription/recognizer.py.
    # Augmentation is applied only to training images, before that processor.
    class Words(Dataset):
        def __init__(self, rows, augment=False):
            self.rows, self.augment = rows, augment
            self.tokens = [tokenizer(r["text"], truncation=False).input_ids for r in rows]
            if max(map(len, self.tokens)) > 32:
                raise ValueError("A label exceeds 32 tokens; revise the length limit explicitly.")

        def __len__(self):
            return len(self.rows)

        def __getitem__(self, i):
            with Image.open(self.rows[i]["image"]) as original:
                rgba = ImageOps.exif_transpose(original).convert("RGBA")
                image = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB")
            if self.augment:
                image = image.rotate(random.uniform(-3, 3), resample=Image.Resampling.BICUBIC, expand=True, fillcolor="white")
                image = ImageEnhance.Contrast(image).enhance(random.uniform(0.85, 1.15))
                image = ImageEnhance.Brightness(image).enhance(random.uniform(0.9, 1.1))
                image = ImageOps.expand(image, border=random.randint(0, max(1, min(image.size)//12)), fill="white")
            pixels = processor(images=image, return_tensors="pt").pixel_values[0]
            return pixels, self.tokens[i], self.rows[i]

    def collate(batch):
        length = max(len(item[1]) for item in batch)
        return {"pixel_values": torch.stack([item[0] for item in batch]),
                "labels": torch.tensor([item[1]+[-100]*(length-len(item[1])) for item in batch]),
                "rows": [item[2] for item in batch]}

    loaders = {name: DataLoader(Words(rows, name=="train"), batch_size=args.batch_size,
                               shuffle=name=="train", collate_fn=collate, num_workers=0,
                               pin_memory=True) for name, rows in splits.items()}
    # Both the image encoder and text decoder learn; no frozen-image shortcut.
    optimizer = torch.optim.AdamW(optimizer_groups(model), weight_decay=0.01)
    steps = math.ceil(len(loaders["train"])/args.accumulation) * args.epochs
    warmup = max(1, round(steps*0.05))
    def schedule(step):
        if step < warmup:
            return (step+1)/warmup
        return 0.1+0.9*0.5*(1+math.cos(math.pi*min(1, (step-warmup)/max(1, steps-warmup))))
    scheduler = torch.optim.lr_scheduler.LambdaLR(optimizer, schedule)
    scaler = torch.amp.GradScaler("cuda")
    settings = {"files_sha256":fingerprint, "trainer_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "model": MODEL_ID, "manifest_sha256": digest, "epochs": args.epochs,
                "loss_alignment": "encoder_decoder_unshifted_v1",
                "batch_size": args.batch_size, "accumulation": args.accumulation, "seed": args.seed}
    history, best, best_epoch, stale, start_epoch = [], float("inf"), None, 0, 1
    if args.start_from:
        settings["initial_checkpoint"] = initial
    if args.resume:
        state = torch.load(recovery, map_location="cpu", weights_only=True)
        if state["settings"] != settings:
            raise ValueError("Resume settings or data differ from the saved run.")
        model.load_state_dict(state["model"])
        optimizer.load_state_dict(state["optimizer"])
        scheduler.load_state_dict(state["scheduler"])
        scaler.load_state_dict(state["scaler"])
        history, best, best_epoch, stale = state["history"], state["best"], state["best_epoch"], state["stale"]
        start_epoch = state["epoch"]+1
        random.setstate(state["python_rng"])
        torch.set_rng_state(state["torch_rng"])
        torch.cuda.set_rng_state_all(state["cuda_rng"])
        del state
    (output / "run_settings.json").write_text(json.dumps(settings, indent=2))
    shutil.copyfile(args.manifest, output / "training_manifest.json")

    @torch.inference_mode()
    def evaluate(name):
        model.eval()
        readings = []
        for batch in tqdm(loaders[name], desc=name, mininterval=5):
            # Float32 matches the deployed inference path and avoids fp16 decoding overflow.
            tokens = model.generate(batch["pixel_values"].to(device), max_new_tokens=32,
                                    num_beams=1, do_sample=False)
            predictions = processor.batch_decode(tokens, skip_special_tokens=True)
            readings.extend(dict(row, reference=row["text"], prediction=text.strip())
                            for row, text in zip(batch["rows"], predictions))
        return readings

    if not args.resume:
        initial_readings = evaluate("validation")
        baseline = grouped_scores(initial_readings, "source")
        (output / "baseline_validation.json").write_text(json.dumps(baseline, indent=2))
        if args.start_from:
            best, best_epoch = selection_score(baseline), 0
            model.save_pretrained(best_dir)
            processor.save_pretrained(best_dir)
            (output / "best_validation_readings.json").write_text(json.dumps(initial_readings, indent=2))
    print("GPU:", torch.cuda.get_device_name(0), flush=True)
    print("Training on", len(splits["train"]), "real word images; full encoder and decoder enabled.", flush=True)
    for epoch in range(start_epoch, args.epochs+1):
        if stale >= args.patience:
            break
        model.train()
        optimizer.zero_grad(set_to_none=True)
        total_loss, updates = 0.0, 0
        for step, batch in enumerate(tqdm(loaders["train"], desc=f"epoch {epoch}", mininterval=5)):
            with torch.autocast("cuda", dtype=torch.float16):
                loss = model(pixel_values=batch["pixel_values"].to(device), labels=batch["labels"].to(device)).loss
            if not torch.isfinite(loss):
                raise RuntimeError("Non-finite loss. The previous completed epoch is recoverable.")
            total_loss += loss.item()
            scaler.scale(loss/accumulation_window(step, len(loaders["train"]), args.accumulation)).backward()
            if (step+1)%args.accumulation==0 or step+1==len(loaders["train"]):
                scaler.unscale_(optimizer)
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                before = scaler.get_scale()
                scaler.step(optimizer)
                scaler.update()
                if scaler.get_scale() >= before:
                    scheduler.step()
                    updates += 1
                optimizer.zero_grad(set_to_none=True)
        if updates == 0:
            raise RuntimeError("No optimizer updates succeeded.")
        readings = evaluate("validation")
        validation = grouped_scores(readings, "source")
        score = selection_score(validation)
        history.append({"epoch": epoch, "loss": total_loss/len(loaders["train"]),
                        "updates": updates, "validation": validation, "selection_cer": score})
        if score < best:
            best, best_epoch, stale = score, epoch, 0
            model.save_pretrained(best_dir)
            processor.save_pretrained(best_dir)
            (output / "best_validation_readings.json").write_text(json.dumps(readings, indent=2))
        else:
            stale += 1
        temporary = recovery.with_suffix(".partial")
        torch.save({"settings": settings, "epoch": epoch, "model": model.state_dict(),
                    "optimizer": optimizer.state_dict(), "scheduler": scheduler.state_dict(),
                    "scaler": scaler.state_dict(), "history": history, "best": best,
                    "best_epoch": best_epoch, "stale": stale, "python_rng": random.getstate(),
                    "torch_rng": torch.get_rng_state(), "cuda_rng": torch.cuda.get_rng_state_all()}, temporary)
        temporary.replace(recovery)
        (output / "history.json").write_text(json.dumps(history, indent=2))
        print(json.dumps(history[-1], indent=2), flush=True)
    # Release optimizer state before loading the selected model for final tests.
    del optimizer, scheduler, model
    torch.cuda.empty_cache()
    model = VisionEncoderDecoderModel.from_pretrained(best_dir, local_files_only=True).to(device)
    if not args.development_test:
        archive=export_checkpoint(output,evaluated=False)
        print("Validation-selected archive",archive,flush=True)
        return
    # The historical test key is a development partition only.
    readings = evaluate("test")
    report = {"partition":"development evaluation only", "model_id": MODEL_ID, "best_epoch": best_epoch,
              "selection": "mean validation CER across sources; no test-based selection",
              "test": grouped_scores(readings, "evaluation_group"),
              "prediction_type": "raw OCR, case-insensitive; no fuzzy correction",
              "limits": "Unseen refers to this fine-tuning run. Writer independence unverified. Word crops only; no page detection score."}
    (output / "results.json").write_text(json.dumps(report, indent=2))
    with (output / "test_predictions.csv").open("w", newline="", encoding="utf-8") as stream:
        fields = ["image", "source", "medicine_name", "evaluation_group", "reference", "prediction"]
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(readings)
    archive = export_checkpoint(output, evaluated=True)
    print(json.dumps(report, indent=2))
    print("Candidate model archive:", archive, flush=True)
    print("The local website has NOT been changed. Compare the candidate on real held-out handwriting before deployment.")


if __name__ == "__main__":
    main()
