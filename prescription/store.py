"""SQLite records for reference names and explicitly reviewed crop labels."""

import csv
import io
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile
from prescription.reference import NOTE_FIELDS, INFORMATION_FIELDS, normalize_name


class Store:
    def __init__(self, root, medicine_names):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.images = root / "review_images"
        self.images.mkdir(exist_ok=True)
        self.database = root / "reader.sqlite3"
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS medicines (name TEXT NOT NULL, key TEXT PRIMARY KEY)")
            db.execute("CREATE TABLE IF NOT EXISTS predictions (id TEXT PRIMARY KEY, prediction TEXT NOT NULL, corrected TEXT, created_at TEXT NOT NULL, source TEXT NOT NULL, result_json TEXT)")
            if "result_json" not in {row[1] for row in db.execute("PRAGMA table_info(predictions)")}:
                db.execute("ALTER TABLE predictions ADD COLUMN result_json TEXT")
            db.execute("CREATE TABLE IF NOT EXISTS medicine_reference (name_key TEXT PRIMARY KEY, name TEXT NOT NULL, generic_name TEXT NOT NULL, source TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS reference_notes(name_key TEXT PRIMARY KEY, notes TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS medicine_information (name_key TEXT PRIMARY KEY, ingredients TEXT NOT NULL, uses TEXT NOT NULL, dosage TEXT NOT NULL, precautions TEXT NOT NULL, source TEXT NOT NULL)")
            db.executemany("INSERT OR IGNORE INTO medicines VALUES (?, ?)", [(n, n.casefold()) for n in medicine_names])

    @contextmanager
    def connect(self):
        database = sqlite3.connect(self.database)
        try:
            with database:
                yield database
        finally:
            database.close()

    def add_medicine(self, name):
        name = " ".join(name.split())
        if not name or len(name) > 120 or any(ord(c) < 32 for c in name):
            raise ValueError("Enter a medicine name between 1 and 120 characters.")
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO medicines VALUES (?, ?)", (name, name.casefold()))

    def medicines(self):
        with self.connect() as db:
            return [r[0] for r in db.execute("SELECT name FROM medicines ORDER BY key")]

    def import_reference(self, entries, *, replace=False):
        """Only the bundled/imported reference can authorize a match, not user notes."""
        with self.connect() as db:
            if replace:
                db.execute("DELETE FROM medicine_information")
            db.execute("DELETE FROM reference_notes")
            db.execute("DELETE FROM medicine_reference")
            for entry in entries:
                key = normalize_name(entry["medicine_name"])
                db.execute("INSERT INTO medicine_reference VALUES (?, ?, ?, ?)",
                           (key, entry["medicine_name"], entry["generic_name"], entry["source"]))
                notes={k:entry[k] for k in NOTE_FIELDS if entry.get(k)}
                if notes:
                    db.execute("INSERT INTO reference_notes VALUES (?,?)",(key,json.dumps(notes)))
                if any(entry[field] for field in INFORMATION_FIELDS):
                    db.execute("INSERT INTO medicine_information VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(name_key) DO UPDATE SET ingredients=excluded.ingredients, uses=excluded.uses, dosage=excluded.dosage, precautions=excluded.precautions, source=excluded.source",
                               (key, *(entry[field] for field in INFORMATION_FIELDS), entry["source"]))

    def reference_entries(self):
        with self.connect() as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute("SELECT r.name, r.generic_name, r.source, n.notes,                 i.ingredients, i.uses, i.dosage, i.precautions, i.source AS information_source                 FROM medicine_reference r LEFT JOIN reference_notes n USING(name_key)                 LEFT JOIN medicine_information i USING(name_key) ORDER BY r.name_key")]

    def lookup_information(self, name):
        """Stage 4 is an exact SQL lookup. OCR text is never used to generate facts."""
        if name is None:
            return None
        with self.connect() as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT n.notes, r.name, r.generic_name, r.source AS name_source, i.ingredients, i.uses, i.dosage, i.precautions, i.source AS information_source FROM medicine_reference r LEFT JOIN reference_notes n USING(name_key) LEFT JOIN medicine_information i USING(name_key) WHERE r.name_key=?", (normalize_name(name),)).fetchone()
            if row and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='source'").fetchone():
                urls=set((row["name_source"] or "").split(" | ")+(row["information_source"] or "").split(" | "))
                for meta,enabled in db.execute("SELECT metadata,enabled FROM source"):
                    if not enabled and json.loads(meta)["url"] in urls:
                        return None
                for brand, in db.execute("SELECT brand FROM product WHERE enabled=0"):
                    if normalize_name(name).split()[0]==normalize_name(brand):
                        return None
        if row is None:
            return None
        result = {field: row[field] for field in INFORMATION_FIELDS if row[field]}
        if row["notes"]:
            result.update(json.loads(row["notes"]))
        if row["generic_name"]:
            result["generic_name"] = row["generic_name"]
            result["name_source"] = row["name_source"]
        if not result:
            return None
        if row["information_source"]:
            result["information_source"] = row["information_source"]
        return result

    def record_prediction(self, prediction, png, source="uploaded_image", result=None):
        record_id = uuid4().hex
        (self.images / f"{record_id}.png").write_bytes(png)
        with self.connect() as db:
            db.execute("INSERT INTO predictions (id, prediction, corrected, created_at, source, result_json) VALUES (?, ?, NULL, ?, ?, ?)",
                       (record_id, prediction, datetime.now(timezone.utc).isoformat(), source, json.dumps(result) if result is not None else None))
        return record_id

    def review(self, record_id, corrected):
        corrected = " ".join(corrected.split())
        if not corrected or len(corrected) > 120:
            raise ValueError("Enter the reviewed medicine name (up to 120 characters).")
        with self.connect() as db:
            record = db.execute("SELECT source FROM predictions WHERE id=?", (record_id,)).fetchone()
            if record and record[0] in {"typed_demo", "handwriting_demo"}:
                raise ValueError("Practice samples are excluded from training-label collection.")
            changed = db.execute("UPDATE predictions SET corrected=? WHERE id=?", (corrected, record_id)).rowcount
            if not changed:
                raise ValueError("This recognition result could not be found. Read the crop again.")

    def records(self):
        with self.connect() as db:
            db.row_factory = sqlite3.Row
            records = [dict(row) for row in db.execute("SELECT * FROM predictions ORDER BY created_at DESC")]
        for row in records:
            row["result"] = json.loads(row.pop("result_json")) if row.get("result_json") else None
            row.pop("result_json", None)
        return records

    def export(self):
        output = io.BytesIO()
        labels = io.StringIO(newline="")
        writer = csv.writer(labels)
        writer.writerow(["image", "text", "model_prediction", "reviewed_at_export"])
        with ZipFile(output, "w", ZIP_DEFLATED) as archive:
            for row in self.records():
                if row["corrected"] is None:
                    continue
                filename = f"images/{row['id']}.png"
                archive.write(self.images / f"{row['id']}.png", filename)
                writer.writerow([filename, row["corrected"], row["prediction"], True])
            archive.writestr("labels.csv", labels.getvalue())
            archive.writestr("README.txt", "User-reviewed medicine-name crops. Labels need independent verification before training. Deduplicate against existing data and split by source prescription/writer before evaluation. Adding a label does not retrain the model. No test images should be reused for training.\n")
        return output.getvalue()
