from unittest.mock import Mock

import pytest

from app import Application
from prescription.matching import MedicineMatcher
from prescription.pipeline import PrescriptionPipeline


@pytest.mark.parametrize("first,second,expected", [
    ("Ace", "Acee", None),
    ("Ace", "Napa", None),
    ("???", "Ace", None),
    ("Napa", "napa", "Napa"),
    ("Ketotabf", "Ketotab", "Ketotab"),
])
def test_second_reading(first, second, expected):
    reader, verifier, store = Mock(), Mock(), Mock()
    reader.predict.return_value = first, b"png"
    verifier.predict.return_value = second, b"png"
    matcher = MedicineMatcher([{"medicine_name": n} for n in ("Ace", "Napa", "Ketotab")])
    result = PrescriptionPipeline(None, reader, matcher, store, verifier).read_region("crop")
    assert result["medicine_name"] == expected
    if first == "???":
        verifier.predict.assert_not_called()
    else:
        verifier.predict.assert_called_once_with("crop")
    if expected:
        store.lookup_information.assert_called_once_with(expected)
    else:
        store.lookup_information.assert_not_called()
        assert result["status"] == "unreadable" and result["information"] is None
        assert store.record_prediction.call_args.kwargs["result"]["medicine_name"] is None


def test_verification_config(tmp_path, monkeypatch):
    primary, other = tmp_path / "primary", tmp_path / "other"
    with pytest.raises(ValueError, match="different"):
        Application(tmp_path, model_dir=primary, verify_model_dir=primary)
    with pytest.raises(ValueError, match="incomplete"):
        Application(tmp_path, model_dir=primary, verify_model_dir=other)
    monkeypatch.setattr("app.checkpoint_ready", lambda path: True)
    app = Application(tmp_path, model_dir=primary, verify_model_dir=other)
    assert app.pipeline.verifier.model_path == other
