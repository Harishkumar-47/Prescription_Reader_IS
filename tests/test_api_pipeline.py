import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import Application

SPEC = importlib.util.spec_from_file_location("http_test_helpers", Path(__file__).with_name("test_app.py"))
helpers = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(helpers)


@pytest.fixture
def http_app():
    case = helpers.AppTests()
    case.setUp()
    (case.root / "data/medicines.csv").write_text("medicine_name,generic_name,source\nKetotab,,fixture\nAtrizin,,fixture\n")
    try:
        yield case
    finally:
        case.doCleanups()


@pytest.mark.parametrize("raw,expected", [("Ketotabf", "Ketotab"), ("Atrizine", "Atrizin"), ("zzzzqqqqxxxx", None)])
def test_http_read_match_abstain_lookup_response(http_app, raw, expected):
    http_app.app = Application(http_app.root, recognizer=SimpleNamespace(predict=lambda _: (raw, b"image fixture")))
    status, body = http_app.request("POST", "/api/recognize", {"image": "fixture"})
    result = json.loads(body)
    assert status == 200
    assert result["raw_text"] == raw
    assert result["medicine_name"] == expected
    assert result["status"] == ("unreadable" if expected is None else "matched")
    assert result["information"] is None
    assert result["information_message"] == "no information available"
    assert result["review_required"] is True


def test_http_detection_degrades_to_manual(http_app):
    status, body = http_app.request("POST", "/api/detect", {"image": "fixture"})
    assert status == 200
    assert json.loads(body)["mode"] == "manual"
