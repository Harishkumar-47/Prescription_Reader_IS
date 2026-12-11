"""Extract the local trained-model ZIP, or replace the checkpoint after retraining."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from prescription.artifacts import prepare_model

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="Replace the extracted checkpoint")
    parser.add_argument("--archive", type=Path, default=ROOT / "prescription_ai_model.zip")
    parser.add_argument("--destination", type=Path, default=ROOT / "models/medicine_ocr_best")
    args = parser.parse_args()
    result = prepare_model(args.archive, args.destination, args.force)
    print(f"Model ready: {result}")
