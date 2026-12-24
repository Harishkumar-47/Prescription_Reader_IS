"""Expand the local name reference with a large public Indian medicine list.

Downloads the MIT-licensed Indian Medicine Dataset
(https://github.com/junioralive/Indian-Medicine-Dataset, ~250k products) and
writes data/india_medicines.csv: the brand/product name as a matching name, a
cleaned single-salt generic alias where one is unambiguous, and the source.
app.py loads this file automatically on the next start and merges it with the
curated data/medicines.csv (curated entries win on a name clash).

No clinical facts are invented: only names and salt metadata are kept, matching
how README.md treats a generic mapping as dataset metadata, not advice.

Run:  python scripts/expand_catalog.py
Then restart the app. The file is git-ignored; it is data, not source.
"""

import csv
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from prescription.reference import normalize_name  # noqa: E402

SOURCE_URL = "https://raw.githubusercontent.com/junioralive/Indian-Medicine-Dataset/main/DATA/indian_medicine_data.csv"
ATTRIBUTION = "junioralive/Indian-Medicine-Dataset (MIT)"
OUTPUT = ROOT / "data/india_medicines.csv"


def clean_generic(comp1, comp2):
    """A single clean salt name, else blank. Drop strengths and combinations."""
    if (comp2 or "").strip():
        return ""  # combination: skip rather than emit a noisy alias
    salt = re.sub(r"\(.*?\)", "", comp1 or "").strip()
    if 3 <= len(salt) <= 60 and not re.search(r"\d", salt) and re.fullmatch(r"[A-Za-z][A-Za-z .'-]+", salt):
        return salt
    return ""


def main(url=SOURCE_URL, output=OUTPUT):
    print(f"Downloading {url} …", flush=True)
    with urllib.request.urlopen(url, timeout=120) as response:
        text = response.read().decode("utf-8", "replace")
    reader = csv.DictReader(text.splitlines())
    if "name" not in (reader.fieldnames or []):
        raise SystemExit("Unexpected dataset format: no 'name' column.")

    rows, seen = [], set()
    for row in reader:
        name = (row.get("name") or "").strip()
        key = normalize_name(name)
        if not key or len(key) > 120 or key in seen:
            continue
        seen.add(key)
        rows.append((name, clean_generic(row.get("short_composition1"), row.get("short_composition2")), ATTRIBUTION))

    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["medicine_name", "generic_name", "source"])
        writer.writerows(rows)
    print(f"Wrote {len(rows):,} unique medicine names to {output}", flush=True)
    print("Restart the app to load them.", flush=True)


if __name__ == "__main__":
    main()
