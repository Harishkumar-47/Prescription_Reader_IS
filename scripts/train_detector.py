"""Optional training entry point for medicine-name boxes, independent of TrOCR."""

import argparse
import shutil
from pathlib import Path


def validate_classes(data):
    if not isinstance(data, dict):
        raise ValueError("Detector configuration must be a YAML mapping.")
    names = data.get("names", [])
    values = list(names.values()) if isinstance(names, dict) else names
    if values not in (["medicine_name"], ["medicine"]):
        raise ValueError("Use a full-page dataset with exactly one medicine_name class.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="YOLO data.yaml with prescription-disjoint train/val/test")
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--device", default="0")
    parser.add_argument("--output", type=Path, default=Path("models/medicine_detector.pt"))
    args = parser.parse_args()
    if not args.data.is_file():
        raise SystemExit("The labeled full-page dataset YAML is missing.")
    if args.output.exists():
        raise SystemExit("Detector weights already exist. Choose a new --output path.")
    import yaml
    from ultralytics import YOLO
    validate_classes(yaml.safe_load(args.data.read_text(encoding="utf-8")))
    model = YOLO("yolo11n.pt")
    model.train(data=str(args.data.resolve()), epochs=args.epochs, imgsz=960, batch=4,
                workers=0, device=args.device, project="outputs/detector", name="medicine_regions", seed=42)
    trained = YOLO(str(model.trainer.best))
    validate_classes({"names": trained.names})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(model.trainer.best, args.output)
    print("Saved medicine-region detector:", args.output)


if __name__ == "__main__":
    main()
