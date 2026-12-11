"""Disposable training-only check of token alignment and free generation."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.train_medicine_ocr import aligned_token_loss


def select_probe_rows(rows, per_source=4):
    if per_source < 1 or any(row.get("split") != "train" for row in rows):
        raise ValueError("Probe requires training rows and a positive sample count.")
    selected, seen, counts = [], set(), {}
    for row in rows:
        source = row["source"]
        text = " ".join(row["text"].casefold().split())
        if text not in seen and counts.get(source, 0) < per_source:
            selected.append(row)
            seen.add(text)
            counts[source] = counts.get(source, 0) + 1
    if len(selected) < 2:
        raise ValueError("Probe needs at least two distinct training labels.")
    return selected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("outputs/alignment_probe.json"))
    parser.add_argument("--steps", type=int, default=200)
    args = parser.parse_args()
    if args.steps < 1:
        raise ValueError("Steps must be positive.")
    import torch
    from PIL import Image, ImageOps
    from transformers import TrOCRProcessor, VisionEncoderDecoderModel, set_seed
    if not torch.cuda.is_available():
        raise RuntimeError("The training probe requires a CUDA GPU.")
    set_seed(42)
    rows = select_probe_rows(json.loads(args.manifest.read_text())["train"])
    name = "microsoft/trocr-base-handwritten"
    processor = TrOCRProcessor.from_pretrained(name, use_fast=False)
    model = VisionEncoderDecoderModel.from_pretrained(name).cuda()
    model.loss_function = aligned_token_loss
    tokenizer = processor.tokenizer
    start = tokenizer.cls_token_id if tokenizer.cls_token_id is not None else tokenizer.bos_token_id
    for config in (model.config, model.generation_config):
        config.decoder_start_token_id = start
        config.pad_token_id = tokenizer.pad_token_id
        config.eos_token_id = tokenizer.eos_token_id
    images = []
    for row in rows:
        with Image.open(row["image"]) as original:
            rgba = ImageOps.exif_transpose(original).convert("RGBA")
            images.append(Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB"))
    pixels = processor(images=images, return_tensors="pt").pixel_values.cuda()
    labels = tokenizer([row["text"] for row in rows], padding=True, return_tensors="pt").input_ids.cuda()
    labels[labels == tokenizer.pad_token_id] = -100
    optimizer = torch.optim.AdamW(model.parameters(), lr=5e-5)
    scaler = torch.amp.GradScaler("cuda")
    readings, correct = [], 0
    for step in range(1, args.steps + 1):
        model.train()
        indices = [(2*(step-1)+offset) % len(rows) for offset in range(2)]
        optimizer.zero_grad(set_to_none=True)
        with torch.autocast("cuda", dtype=torch.float16):
            out = model(pixel_values=pixels[indices], labels=labels[indices], use_cache=False)
            expected = aligned_token_loss(out.logits, labels[indices])
        if not torch.allclose(out.loss, expected, atol=1e-6):
            raise RuntimeError("Model loss is not aligned with encoder-decoder targets.")
        scaler.scale(out.loss).backward()
        scaler.unscale_(optimizer)
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        scaler.step(optimizer)
        scaler.update()
        if step % 50 == 0 or step == args.steps:
            model.eval()
            with torch.inference_mode():
                decoded = []
                for index in range(0, len(rows), 2):
                    generated = model.generate(pixels[index:index+2], max_new_tokens=32, num_beams=1, do_sample=False)
                    decoded.extend(processor.batch_decode(generated, skip_special_tokens=True))
            readings = [{"reference": row["text"], "prediction": text} for row, text in zip(rows, decoded)]
            correct = sum(" ".join(r["reference"].casefold().split()) == " ".join(r["prediction"].casefold().split()) for r in readings)
            print(f"Training-only probe step {step}: {correct}/{len(rows)} reproduced; loss {out.loss.item():.4f}", flush=True)
            print(json.dumps(readings), flush=True)
            if correct == len(rows):
                break
    report = {"scope": "Training-only overfit check. Not generalization performance. Disposable weights are not exported.",
              "steps": step, "correct": correct, "examples": len(rows), "readings": readings}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2))
    if correct / len(rows) < 0.75:
        raise RuntimeError("Training-path probe failed; investigate before full training.")
    print("Training-path probe passed. Full training must start from fresh pretrained weights.", flush=True)


if __name__ == "__main__":
    main()
