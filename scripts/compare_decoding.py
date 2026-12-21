"""Local development probe only. Do not run on a locked test partition."""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.evaluate import metrics


def samples(folder):
    from PIL import Image, ImageDraw

    for line in (folder / "answers.txt").read_text(encoding="utf8").splitlines():
        match = re.fullmatch(r"(0[1-8]\.(?:jpg|png))\s+(.+)", line)
        if match:
            filename, reference = match.groups()
            with Image.open(folder / filename) as image:
                yield filename, reference, image.convert("RGB")
    for phrase in ("Patient name", "Review in 7 days", "BP 120/80", "Follow up", "Date", "Oral fluids"):
        image = Image.new("RGB", (330, 55), "white")
        ImageDraw.Draw(image).text((10, 7), phrase, fill="black", font_size=30)
        yield "negative", phrase, image


def report(rows, modes=("greedy","beam3")):
    result = {}
    for mode in modes:
        for group, prefixes in (("page_crops", ("01.", "02.", "03.", "04.")),
                                ("practice", ("05.", "06.", "07.", "08."))):
            records = [{"reference": row["reference"], "prediction": row[mode]}
                       for row in rows if row["file"].startswith(prefixes)]
            result[f"{group}_{mode}"] = metrics(records)
        negatives = [row for row in rows if row["file"] == "negative"]
        result[f"negative_{mode}"] = dict(examples=len(negatives), candidates=sum(
            bool(row[mode + "_candidate"]) for row in negatives))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--crop-steps", nargs="*", choices=("contrast","gray","denoise","upscale"),
                        default=[], help="Evaluate proposed preprocessing without changing the app")
    parser.add_argument("--greedy-only", action="store_true")
    args = parser.parse_args()
    from prescription.crop import crop_cleanup
    import torch
    from transformers import TrOCRProcessor, VisionEncoderDecoderModel
    from transformers.modeling_outputs import BaseModelOutput
    from app import Application
    from prescription.catalog import resolve

    data = list(samples(args.folder))
    if len({name[:2] for name, _, _ in data if name != "negative"}) != 8 or len(data) != 14:
        parser.error("Expected exactly eight numbered development crops in answers.txt")
    app = Application(model_dir=args.checkpoint)
    proc = TrOCRProcessor.from_pretrained(args.checkpoint, local_files_only=True, use_fast=False)
    model = VisionEncoderDecoderModel.from_pretrained(args.checkpoint, local_files_only=True).eval()
    rows = []
    modes = [("greedy",1)] if args.greedy_only else [("greedy",1),("beam3",3)]
    with torch.inference_mode():
        for i in range(0, len(data), 2):
            batch = data[i:i+2]
            pixels = proc(images=[crop_cleanup(x[2],args.crop_steps) for x in batch], return_tensors="pt").pixel_values
            hidden = model.get_encoder()(pixels).last_hidden_state
            readings = [dict(file=f, reference=r) for f, r, _ in batch]
            for mode, beams in modes:
                ids = model.generate(encoder_outputs=BaseModelOutput(last_hidden_state=hidden),
                                     num_beams=beams, max_new_tokens=32, do_sample=False)
                for row, text in zip(readings, proc.batch_decode(ids, skip_special_tokens=True)):
                    row[mode] = text
                    row[mode + "_candidate"] = resolve(app.store, app.matcher, text)["candidate"]
            for row in readings:
                print(json.dumps(row), flush=True)
            rows.extend(readings)
    print(json.dumps(report(rows,[mode for mode,_ in modes]), indent=2))


if __name__ == "__main__":
    main()
