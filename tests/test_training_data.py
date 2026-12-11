"""Data-integrity checks runnable without GPU or training dependencies."""

import contextlib
import csv
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "training", Path(__file__).resolve().parents[1] / "scripts/train_medicine_ocr.py"
)
training = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(training)


class SplitCleaningTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.old_output = training.OUTPUT
        training.OUTPUT = self.root / "audit"
        self.addCleanup(setattr, training, "OUTPUT", self.old_output)
        self.rows = {name: [(b"unique-" + name.encode(), "Aceta")]
                     for name in ("Training", "Validation", "Testing")}

    def read(self):
        for name, rows in self.rows.items():
            folder = self.root / name
            folder.mkdir(exist_ok=True)
            with (folder / "labels.csv").open("w", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(["IMAGE", "MEDICINE_NAME", "GENERIC_NAME"])
                for i, (content, text) in enumerate(rows):
                    filename = f"{i}.png"
                    (folder / filename).write_bytes(content)
                    writer.writerow([filename, text, "Wrong OCR target"])
        with contextlib.redirect_stdout(io.StringIO()):
            return training.read_splits(self.root)

    def test_preserves_unique_rows_and_uses_visible_name(self):
        result = self.read()
        self.assertEqual([len(v) for v in result.values()], [1, 1, 1])
        self.assertTrue(all(v[0]["text"] == "Aceta" for v in result.values()))

    def test_duplicate_kept_in_test_only_and_source_files_unchanged(self):
        for rows in self.rows.values():
            rows.append((b"shared-image", "Same"))
        result = self.read()
        self.assertEqual([len(v) for v in result.values()], [1, 1, 2])
        self.assertTrue((self.root / "Training/1.png").exists())
        sets = [{hashlib_sha(row["image"]) for row in v} for v in result.values()]
        self.assertFalse(sets[0] & sets[1] or sets[0] & sets[2] or sets[1] & sets[2])

    def test_conflicts_removed_from_every_split(self):
        self.rows["Training"].append((b"conflict", "Drug A"))
        self.rows["Testing"].append((b"conflict", "Drug B"))
        result = self.read()
        self.assertEqual([len(v) for v in result.values()], [1, 1, 1])
        audit = json.loads((training.OUTPUT / "data_audit.json").read_text())
        self.assertEqual(len(audit["removed_rows"]), 2)
        self.assertTrue(all(r["reason"] == "conflicting_labels" for r in audit["removed_rows"]))

    def test_within_split_duplicates_removed(self):
        self.rows["Training"].append(self.rows["Training"][0])
        result = self.read()
        self.assertEqual(len(result["train"]), 1)

    def test_empty_split_after_cleaning_is_rejected(self):
        self.rows["Training"] = list(self.rows["Testing"])
        with self.assertRaisesRegex(ValueError, "train empty"):
            self.read()

    def test_error_metrics(self):
        self.assertEqual(training.score_text(["Aceta"], ["Aceta"])["exact_match_accuracy"], 1)
        self.assertAlmostEqual(training.score_text(["Acet"], ["Aceta"])["cer"], 0.2)


def hashlib_sha(path):
    import hashlib
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


if __name__ == "__main__":
    unittest.main()
