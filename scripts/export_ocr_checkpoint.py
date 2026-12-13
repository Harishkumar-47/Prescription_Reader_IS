"""Package a saved OCR checkpoint without a GPU or the training datasets."""

import argparse
import json
import sys
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from prescription.artifacts import checkpoint_ready


def export_checkpoint(run_dir, evaluated=False):
    run_dir = Path(run_dir)
    checkpoint = run_dir / "best_model"
    if not checkpoint_ready(checkpoint):
        raise ValueError("No complete best_model checkpoint is available.")
    reports = ["run_settings.json", "history.json"]
    if evaluated:
        reports += ["results.json", "test_predictions.csv", "training_manifest.json"]
    if any(not (run_dir / name).is_file() for name in reports):
        raise ValueError("Required reports are missing. Export a validation preview or finish evaluation.")
    name = "expanded_ocr_candidate.zip" if evaluated else "expanded_ocr_validation_preview.zip"
    archive = run_dir / name
    partial = archive.with_suffix(".partial")
    try:
        # Store the weights directly to avoid compressing or duplicating the checkpoint directory.
        with ZipFile(partial, "w") as bundle:
            for path in sorted(checkpoint.iterdir()):
                if path.is_file() and path.suffix in {".json", ".txt", ".model", ".safetensors"}:
                    bundle.write(path, f"model/{path.name}")
            for name in reports:
                bundle.write(run_dir / name, name)
            bundle.writestr("export_status.json", json.dumps({
                "held_out_evaluation_included": evaluated,
                "scope": "Word crops",
            }, indent=2))
        partial.replace(archive)
    finally:
        partial.unlink(missing_ok=True)
    return archive


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--evaluated", action="store_true", help="Include completed held-out evaluation.")
    args = parser.parse_args()
    print(export_checkpoint(args.run_dir, evaluated=args.evaluated))
