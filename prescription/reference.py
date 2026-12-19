"""Trusted local medicine names and explicitly supplied reference information."""

import csv
import unicodedata
from pathlib import Path

NOTE_FIELDS = ("scope","common_effects","serious_effects")
REFERENCE_FIELDS = ("medicine_name", "generic_name", "ingredients", "uses", "dosage", "precautions", "source") + NOTE_FIELDS
INFORMATION_FIELDS = ("ingredients", "uses", "dosage", "precautions")
MISSING_GENERIC_VALUES = {"", "-", "n/a", "na", "nan", "none", "unknown"}


def normalize_name(text):
    """Preserve internal punctuation, strengths and word order; never substring-match."""
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split()).strip(" .,:;\t\n")


def load_reference(path):
    """Read brand/generic names; no medicine facts are inferred from a name."""
    path = Path(path)
    if not path.is_file():
        return []
    entries = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not {"medicine_name", "generic_name"}.issubset(reader.fieldnames or []):
            raise ValueError("Reference CSV requires medicine_name and generic_name columns.")
        for number, row in enumerate(reader, 2):
            entry = {field: (row.get(field) or "").strip() for field in REFERENCE_FIELDS}
            if normalize_name(entry["generic_name"]) in MISSING_GENERIC_VALUES:
                entry["generic_name"] = ""
            key = normalize_name(entry["medicine_name"])
            if not key or len(key) > 120:
                raise ValueError(f"Invalid reference name at {path}:{number}")
            if any(entry[field] for field in INFORMATION_FIELDS + NOTE_FIELDS) and not entry["source"]:
                raise ValueError(f"Reference information needs a source at {path}:{number}")
            previous = entries.get(key)
            if previous and previous != entry:
                raise ValueError(f"Conflicting reference entries for {entry['medicine_name']}")
            entries[key] = entry

    # Generic names are independent lookup names, not a guess about other brands.
    for entry in list(entries.values()):
        generic = entry["generic_name"]
        key = normalize_name(generic)
        if key and key not in entries:
            entries[key] = {field: "" for field in REFERENCE_FIELDS}
            entries[key].update(medicine_name=generic, generic_name=generic, source=entry["source"])
    return list(entries.values())
