"""Score the reader on a folder of labelled prescription crops.

Reads every image named in <folder>/expected_names.csv (columns: image,
correct_name), runs the active OCR engine, matches against the local catalog,
and reports three rates:

  read exact   raw OCR text equals the expected name (normalised)
  matched      the catalog matched the expected name (the useful end-to-end rate)
  mismatched   the catalog confidently returned a DIFFERENT name (worst case)

Default engine is the hosted vision model (needs an API key; see
prescription/vision_recognizer.py). Use --model-dir to score a local TrOCR
checkpoint instead. Match and lookup use data/medicines.csv plus
data/india_medicines.csv when present.

Run:  PRESCRIPTION_VISION_PROVIDER=anthropic ANTHROPIC_API_KEY=... \
          python scripts/evaluate_samples.py data/sample_prescriptions
"""

import argparse
import base64
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from prescription.matching import MedicineMatcher  # noqa: E402
from prescription.reference import load_reference, normalize_name  # noqa: E402


def build_matcher():
    reference = load_reference(ROOT / "data/medicines.csv")
    extra = ROOT / "data/india_medicines.csv"
    if extra.is_file():
        seen = {normalize_name(r["medicine_name"]) for r in reference}
        reference += [r for r in load_reference(extra) if normalize_name(r["medicine_name"]) not in seen]
    return MedicineMatcher(reference), len(reference)


def build_recognizer(model_dir):
    if model_dir:
        from prescription.recognizer import Recognizer
        return Recognizer(Path(model_dir))
    from prescription.vision_recognizer import VisionRecognizer
    return VisionRecognizer()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--model-dir", help="Score a local TrOCR checkpoint instead of the vision engine")
    parser.add_argument("--output", type=Path, help="Write the per-image report as JSON")
    args = parser.parse_args()

    expected = args.folder / "expected_names.csv"
    with expected.open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    matcher, names = build_matcher()
    recognizer = build_recognizer(args.model_dir)
    print(f"Catalog: {names:,} names | engine: {'TrOCR ' + args.model_dir if args.model_dir else 'vision'}\n")

    results, read_exact, matched, mismatched = [], 0, 0, 0
    for row in rows:
        image_path = args.folder / row["image"]
        correct = row["correct_name"]
        raw = matched_name = error = None
        try:
            raw, _ = recognizer.predict(base64.b64encode(image_path.read_bytes()).decode())
            matched_name = matcher.match(raw)["medicine_name"]
        except Exception as exc:  # report, do not abort the whole run
            error = f"{type(exc).__name__}: {exc}"
        ok_read = raw is not None and normalize_name(raw) == normalize_name(correct)
        ok_match = matched_name is not None and normalize_name(matched_name) == normalize_name(correct)
        wrong = matched_name is not None and not ok_match
        read_exact += ok_read
        matched += ok_match
        mismatched += wrong
        flag = "OK " if ok_match else ("~  " if ok_read else ("!! " if wrong else "   "))
        print(f"{flag}{row['image']:<28} want={correct!r:<22} read={raw!r:<24} match={matched_name!r}{' ERR '+error if error else ''}")
        results.append(dict(image=row["image"], correct=correct, raw=raw, matched=matched_name, read_exact=ok_read, matched_ok=ok_match, mismatched=wrong, error=error))

    total = len(rows) or 1
    print(f"\nread exact : {read_exact}/{len(rows)} ({read_exact/total:.0%})")
    print(f"matched    : {matched}/{len(rows)} ({matched/total:.0%})")
    print(f"mismatched : {mismatched}/{len(rows)} ({mismatched/total:.0%})")
    if args.output:
        args.output.write_text(json.dumps(dict(summary=dict(read_exact=read_exact, matched=matched, mismatched=mismatched, total=len(rows)), results=results), indent=2))
        print(f"\nWrote {args.output}")


if __name__ == "__main__":
    main()
