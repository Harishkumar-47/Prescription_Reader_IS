import base64
import importlib.machinery
import io
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image

from prescription.detector import OptionalDetector
from scripts.train_detector import validate_classes


def test_absent_weights_require_no_optional_library(tmp_path):
    detector = OptionalDetector(tmp_path / "absent.pt")
    assert detector.state()["mode"] == "manual"
    assert detector.detect(None)["regions"] == []


def fake_module(monkeypatch, yolo):
    module = SimpleNamespace(YOLO=yolo, __spec__=importlib.machinery.ModuleSpec("ultralytics", None))
    monkeypatch.setitem(sys.modules, "ultralytics", module)


def encoded_page():
    stream = io.BytesIO()
    Image.new("RGB", (100, 80), "white").save(stream, "PNG")
    return base64.b64encode(stream.getvalue()).decode()


def test_optional_trained_detector_boxes_are_clamped_sorted_and_validated(tmp_path, monkeypatch):
    weights = tmp_path / "medicine.pt"
    weights.write_bytes(b"fixture checkpoint")
    coordinates = Mock()
    coordinates.cpu.return_value.tolist.return_value = [[50, 50, 99, 79], [-10, -3, 50, 20], [30, 30, 20, 20], [float("nan"), 0, 10, 20]]
    model = Mock(names={0: "medicine_name"})
    model.predict.return_value = [SimpleNamespace(boxes=SimpleNamespace(xyxy=coordinates))]
    fake_module(monkeypatch, Mock(return_value=model))
    detector = OptionalDetector(weights)
    assert detector.state()["mode"] == "automatic_available"
    result = detector.detect(encoded_page())
    assert result["mode"] == "automatic"
    assert result["regions"] == [{"x": 0, "y": 0, "w": 50, "h": 20}, {"x": 50, "y": 50, "w": 49, "h": 29}]


@pytest.mark.parametrize("failure", ["wrong_classes", "inference_failure"])
def test_broken_or_generic_detector_falls_back_to_manual(tmp_path, monkeypatch, failure):
    weights = tmp_path / "medicine.pt"
    weights.write_bytes(b"fixture")
    model = Mock(names={0: "person"} if failure == "wrong_classes" else {0: "medicine_name"})
    model.predict.side_effect = RuntimeError("broken detector")
    fake_module(monkeypatch, Mock(return_value=model))
    detector = OptionalDetector(weights)
    assert detector.detect(encoded_page())["mode"] == "manual"
    assert detector.state()["mode"] == "manual"


@pytest.mark.parametrize("config", [None, {}, {"names": ["person"]}, {"names": ["medicine", "doctor"]}])
def test_training_rejects_non_medicine_region_datasets(config):
    with pytest.raises(ValueError):
        validate_classes(config)


def test_training_accepts_single_medicine_class():
    validate_classes({"names": {0: "medicine_name"}})
