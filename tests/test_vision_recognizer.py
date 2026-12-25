"""Vision OCR engine: request shape, response parsing, failures. No network."""

import base64
import io
import json
import os
import urllib.error
from unittest import mock

import pytest

PIL = pytest.importorskip("PIL")
from PIL import Image

from prescription.vision_recognizer import VisionRecognizer


def tiny_png():
    buffer = io.BytesIO()
    Image.new("RGB", (40, 20), "white").save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode()


class FakeResponse:
    def __init__(self, payload):
        self._bytes = json.dumps(payload).encode()

    def read(self):
        return self._bytes

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_anthropic_request_and_parse():
    captured = {}

    def fake_urlopen(request, timeout=None):
        captured["url"] = request.full_url
        captured["headers"] = {k.lower(): v for k, v in request.headers.items()}
        captured["body"] = json.loads(request.data)
        return FakeResponse({"content": [{"type": "text", "text": "Augmentin 625 "}]})

    engine = VisionRecognizer(provider="anthropic", model="claude-sonnet-5-6")
    with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "sk-test"}), \
         mock.patch("urllib.request.urlopen", fake_urlopen):
        text, png = engine.predict(tiny_png())

    assert text == "Augmentin 625"  # trimmed
    assert png[:8] == b"\x89PNG\r\n\x1a\n"  # a real PNG is returned for the record store
    assert captured["url"].endswith("/v1/messages")
    assert captured["headers"]["x-api-key"] == "sk-test"
    content = captured["body"]["messages"][0]["content"]
    assert content[0]["type"] == "image" and content[0]["source"]["type"] == "base64"
    assert content[1]["type"] == "text"  # image before text, per the vision guide


def test_openai_request_and_parse():
    def fake_urlopen(request, timeout=None):
        assert request.full_url.endswith("/chat/completions")
        assert request.headers["Authorization"] == "Bearer key-test"
        block = json.loads(request.data)["messages"][0]["content"][0]
        assert block["image_url"]["url"].startswith("data:image/png;base64,")
        return FakeResponse({"choices": [{"message": {"content": "Dolo 650"}}]})

    engine = VisionRecognizer(provider="openai", model="gpt-4o")
    with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "key-test"}), \
         mock.patch("urllib.request.urlopen", fake_urlopen):
        text, _ = engine.predict(tiny_png())
    assert text == "Dolo 650"


def test_gemini_uses_free_ai_studio_endpoint_and_key():
    def fake_urlopen(request, timeout=None):
        assert request.full_url == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
        assert request.headers["Authorization"] == "Bearer gem-key"
        assert json.loads(request.data)["model"] == "gemini-3.5-flash-lite"
        return FakeResponse({"choices": [{"message": {"content": "Paracetamol 500"}}]})

    engine = VisionRecognizer(provider="gemini")
    assert engine.model == "gemini-3.5-flash-lite"
    with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "gem-key"}, clear=True), \
         mock.patch("urllib.request.urlopen", fake_urlopen):
        text, _ = engine.predict(tiny_png())
    assert text == "Paracetamol 500"


def test_transient_503_is_retried_then_succeeds():
    calls = []

    def fake_urlopen(request, timeout=None):
        calls.append(1)
        if len(calls) == 1:
            raise urllib.error.HTTPError(request.full_url, 503, "overloaded", {}, None)
        return FakeResponse({"choices": [{"message": {"content": "Dolo 650"}}]})

    engine = VisionRecognizer(provider="gemini")
    with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "gem-key"}, clear=True), \
         mock.patch("time.sleep", lambda *a: None), \
         mock.patch("urllib.request.urlopen", fake_urlopen):
        text, _ = engine.predict(tiny_png())
    assert text == "Dolo 650"
    assert len(calls) == 2  # first 503 retried, second succeeded


def test_missing_key_is_a_clear_runtime_error():
    engine = VisionRecognizer(provider="anthropic")
    with mock.patch.dict(os.environ, {}, clear=True):
        with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
            engine.predict(tiny_png())


def test_bad_upload_is_rejected_before_any_request():
    engine = VisionRecognizer(provider="anthropic")
    called = []
    with mock.patch("urllib.request.urlopen", lambda *a, **k: called.append(1)):
        with pytest.raises(ValueError):
            engine.predict("not-base64!!")
    assert not called  # validation happens before the network call


def test_parse_medicines_tolerates_code_fence_and_prose():
    raw = ('Here is the list:\n```json\n'
           '[{"name":"Diclofenac","strength":"50mg","form":"tablet","frequency":"1-0-1","uncertain":false,"use":"NSAID painkiller"},'
           '{"name":"","strength":"","form":"","frequency":"","uncertain":false}]\n```')
    meds = VisionRecognizer._parse_medicines(raw)
    assert len(meds) == 1  # the empty-name row is dropped
    assert meds[0] == {"name": "Diclofenac", "strength": "50mg", "form": "tablet",
                       "frequency": "1-0-1", "uncertain": False, "use": "NSAID painkiller",
                       "composition": "", "uses": "", "side_effects": "", "precautions": ""}


def test_parse_medicines_empty_when_no_array():
    assert VisionRecognizer._parse_medicines("no medicines legible") == []


def test_extract_medicines_whole_page_via_gemini():
    array = json.dumps([{"name": "Omeprazole", "form": "capsule", "uncertain": True,
                         "use": "acid reducer (PPI)", "composition": "Omeprazole 20mg",
                         "uses": "acidity and ulcers", "side_effects": "headache, nausea",
                         "precautions": "take before food"}])

    def fake_urlopen(request, timeout=None):
        body = json.loads(request.data)
        assert body["max_tokens"] > 1000  # a list needs more room than one crop
        assert "JSON array" in body["messages"][0]["content"][1]["text"]
        return FakeResponse({"choices": [{"message": {"content": array}}]})

    engine = VisionRecognizer(provider="gemini")
    with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "gem-key"}, clear=True), \
         mock.patch("urllib.request.urlopen", fake_urlopen):
        meds = engine.extract_medicines(tiny_png())
    assert meds == [{"name": "Omeprazole", "strength": "", "form": "capsule",
                     "frequency": "", "uncertain": True, "use": "acid reducer (PPI)",
                     "composition": "Omeprazole 20mg", "uses": "acidity and ulcers",
                     "side_effects": "headache, nausea", "precautions": "take before food"}]
