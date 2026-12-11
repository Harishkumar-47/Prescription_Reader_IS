"""Check the new importer with small image fixtures, not downloaded data."""

import hashlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

SPEC = importlib.util.spec_from_file_location(
    "expanded_data", Path(__file__).resolve().parents[1] / "scripts/audit_expanded_data.py"
)
expanded = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(expanded)


@unittest.skipUnless(importlib.util.find_spec("PIL"), "Pillow is needed for image verification")
class ExpandedDataTests(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.image = io.BytesIO()
        Image.new("RGB", (20, 10), "white").save(self.image, "JPEG")
        self.other = io.BytesIO()
        Image.new("RGB", (20, 10), "blue").save(self.other, "JPEG")

    def archive(self, test_label="B", missing=False):
        path = self.root / "sample.zip"
        with ZipFile(path, "w") as bundle:
            bundle.writestr("Train_Label.csv", "Images,Text\nP0001.jpg,A\nP0002.jpg,B\n")
            bundle.writestr("Test_Labels.csv", f"Images,Text\nP0003.jpg,{test_label}\n")
            bundle.writestr("Train_Set/P0001.jpg", self.other.getvalue())
            bundle.writestr("Train_Set/P0002.jpg", self.image.getvalue())
            if not missing:
                bundle.writestr("Test_Set/P0003.jpg", self.image.getvalue())
        return path

    def audit(self, path):
        with patch.object(expanded, "EXPECTED_MD5", hashlib.md5(path.read_bytes()).hexdigest()), patch.object(expanded, "EXPECTED_COUNTS", {"train": 2, "test": 1}):
            return expanded.audit_archive(path, self.root / "prepared")

    def test_preserves_labels_and_detects_overlap(self):
        report = self.audit(self.archive())
        self.assertEqual(report["raw_counts"], {"train": 2, "test": 1})
        self.assertEqual(report["cross_split_duplicate_groups"], 1)
        self.assertEqual(report["conflicting_label_groups"], 0)
        self.assertTrue(all(Path(row["image"]).is_file() for row in report["records"]))
        saved = json.loads((self.root / "prepared/audit.json").read_text())
        self.assertEqual(saved["unique_text_entries"], 2)

    def test_flags_conflicting_text_and_unseen_test_labels(self):
        report = self.audit(self.archive(test_label="C"))
        self.assertEqual(report["conflicting_label_groups"], 1)
        self.assertEqual(report["test_images_with_text_not_in_train"], 1)

    def test_rejects_missing_images(self):
        with self.assertRaisesRegex(ValueError, "Missing/duplicate"):
            self.audit(self.archive(missing=True))

    def test_rejects_wrong_release_checksum(self):
        with self.assertRaisesRegex(ValueError, "checksum"):
            expanded.audit_archive(self.archive(), self.root / "prepared")


if __name__ == "__main__":
    unittest.main()
