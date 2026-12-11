"""Download and validate the separate 200-page medicine-box dataset (Mendeley v2).

These are location labels, not medicine transcriptions. No detector is trained
here. Split full pages after pixel deduplication, rather than splitting boxes.
"""

import argparse
import hashlib
import json
import math
import random
import shutil
import urllib.request
from pathlib import Path
from zipfile import ZipFile

SOURCE = "https://data.mendeley.com/datasets/k62rfd23kz/2"
DOWNLOAD = "https://data.mendeley.com/public-files/datasets/k62rfd23kz/files/28517918-d3a5-4416-a607-6fcf7529e289/file_downloaded"
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}


def validate_boxes(text):
    boxes = []
    for line in text.splitlines():
        if not line.strip():
            continue
        fields = line.split()
        if len(fields) != 5 or fields[0] != "0":
            raise ValueError("Expected class 0 and four normalized YOLO coordinates.")
        try:
            x, y, w, h = map(float, fields[1:])
        except ValueError as exc:
            raise ValueError("Invalid box coordinates.") from exc
        if not all(math.isfinite(v) for v in (x,y,w,h)) or not (0<w<=1 and 0<h<=1 and 0<=x<=1 and 0<=y<=1):
            raise ValueError("Invalid or nonfinite normalized box.")
        if x-w/2 < -1e-5 or x+w/2 > 1+1e-5 or y-h/2 < -1e-5 or y+h/2 > 1+1e-5:
            raise ValueError("Box extends beyond its page.")
        boxes.append((x,y,w,h))
    return boxes


def prepare(archive_path, output, seed=42):
    from PIL import Image, ImageOps

    output = Path(output)
    if output.exists() and any(output.iterdir()):
        raise ValueError("Choose an empty detector output directory.")
    output.mkdir(parents=True, exist_ok=True)
    extracted = output / "upstream"
    with ZipFile(archive_path) as archive:
        for member in archive.infolist():
            path = Path(member.filename)
            if path.is_absolute() or ".." in path.parts or "\\" in member.filename or (member.external_attr>>16)&0o170000==0o120000:
                raise ValueError("Unsafe archive path or symbolic link.")
        if sum(m.file_size for m in archive.infolist()) > 2_000_000_000:
            raise ValueError("Unexpected archive size.")
        archive.extractall(extracted)
    images = sorted(p for p in extracted.rglob("*") if p.is_file() and p.suffix.casefold() in IMAGE_SUFFIXES and "__MACOSX" not in p.parts)
    labels = {}
    for path in extracted.rglob("*.txt"):
        if "labels" in [part.casefold() for part in path.parts]:
            if path.stem in labels:
                raise ValueError("Ambiguous label filenames.")
            labels[path.stem] = path
    pages, seen, excluded = [], {}, []
    for image_path in images:
        if image_path.stem not in labels:
            raise ValueError(f"Missing medicine-box annotation: {image_path.name}")
        label = labels[image_path.stem]
        text = label.read_text(encoding="utf-8-sig")
        boxes = validate_boxes(text)
        with Image.open(image_path) as image:
            # Rotating images alone would invalidate the source bounding boxes.
            if image.getexif().get(274, 1) != 1:
                raise ValueError("EXIF-oriented page needs explicit box coordinate review.")
            rgb = image.convert("RGB")
            digest = hashlib.sha256(str(rgb.size).encode()+rgb.tobytes()).hexdigest()
        signature = sorted(boxes)
        if digest in seen:
            if signature != seen[digest]:
                raise ValueError("An identical page has conflicting box annotations.")
            excluded.append(str(image_path))
            continue
        seen[digest] = signature
        pages.append({"image": str(image_path), "label": str(label), "sha256": digest, "boxes": len(boxes)})
    if len(pages)<3:
        raise ValueError("At least three independent annotated pages are required.")
    random.Random(seed).shuffle(pages)
    n = max(1, round(len(pages)*0.1))
    splits = {"test": pages[:n], "val": pages[n:2*n], "train": pages[2*n:]}
    for split, rows in splits.items():
        for directory in [output/"images"/split, output/"labels"/split]:
            directory.mkdir(parents=True, exist_ok=True)
        for row in rows:
            stem = row["sha256"]
            shutil.copyfile(row["image"], output/"images"/split/(stem+Path(row["image"]).suffix.lower()))
            shutil.copyfile(row["label"], output/"labels"/split/(stem+".txt"))
    config = {"path":str(output.resolve()), "train":"images/train", "val":"images/val", "test":"images/test", "names":["medicine_name"]}
    # JSON is a YAML subset, so no extra dependency is needed to write data.yaml.
    (output/"data.yaml").write_text(json.dumps(config, indent=2))
    report = {"source":SOURCE, "license":"CC BY 4.0", "seed":seed,
              "archive_sha256":hashlib.sha256(Path(archive_path).read_bytes()).hexdigest(),
              "counts":{name:len(rows) for name,rows in splits.items()}, "splits":splits,
              "duplicate_pages_excluded":excluded,
              "limits":"Whole-page split; writer IDs unavailable. Pixel hashing does not detect resized duplicates. Boxes carry no text transcription."}
    (output/"data_report.json").write_text(json.dumps(report,indent=2))
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive",type=Path,default=Path("data/expanded/medicine_pages.zip"))
    parser.add_argument("--output",type=Path,default=Path("data/expanded/detector_v2"))
    args=parser.parse_args()
    if not args.archive.exists():
        args.archive.parent.mkdir(parents=True,exist_ok=True)
        temporary=args.archive.with_suffix(".partial")
        with urllib.request.urlopen(DOWNLOAD,timeout=120) as response, temporary.open("wb") as stream:
            shutil.copyfileobj(response,stream)
        temporary.replace(args.archive)
    report=prepare(args.archive,args.output)
    print(json.dumps({k:v for k,v in report.items() if k!="splits"},indent=2))
    print("Detector data:",args.output/"data.yaml")


if __name__=="__main__":
    main()
