import math
import pytest

from prescription.matching import MedicineMatcher
from prescription.reference import load_reference


def entries(*names):
    return [{"medicine_name": name} for name in names]


@pytest.mark.parametrize("raw,expected", [("Ketotabf", "Ketotab"), ("Atrizine", "Atrizin"), ("  KETOTAB. ", "Ketotab")])
def test_near_miss_names(raw, expected):
    matcher = MedicineMatcher(entries("Ketotab", "Atrizin", "Paracetamol"))
    result = matcher.match(raw)
    assert result["status"] == "matched"
    assert result["medicine_name"] == expected


@pytest.mark.parametrize("raw", ["", "   ", "zzzzqqqqxxxx", "123456", "???", "ke", "take Ketotab every morning for ten days"])
def test_abstention_never_returns_a_candidate(raw):
    result = MedicineMatcher(entries("Ketotab", "Atrizin")).match(raw)
    assert result["status"] == "unreadable"
    assert result["medicine_name"] is None


def test_near_ties_abstain_even_above_threshold():
    result = MedicineMatcher(entries("Ketotab", "Ketotaf")).match("Ketotabf")
    assert result["status"] == "unreadable"
    assert result["reason"] == "ambiguous_reference_match"


def test_threshold_is_configurable_and_short_names_require_exact_match():
    assert MedicineMatcher(entries("Ketotab"), threshold=99).match("Ketotabf")["status"] == "unreadable"
    assert MedicineMatcher(entries("Ace"), threshold=0).match("Aced")["status"] == "unreadable"
    assert MedicineMatcher(entries("Ace")).match("ACE")["medicine_name"] == "Ace"


@pytest.mark.parametrize("threshold", [-1, 101, math.nan, math.inf])
def test_invalid_threshold_rejected(threshold):
    with pytest.raises(ValueError):
        MedicineMatcher(entries("Ketotab"), threshold=threshold)


def test_empty_reference_abstains():
    assert MedicineMatcher([]).match("Ketotab")["status"] == "unreadable"


def test_bundled_reference_contains_required_brands_and_generic_names():
    from pathlib import Path
    reference = load_reference(Path(__file__).resolve().parents[1] / "data/medicines.csv")
    matcher = MedicineMatcher(reference)
    assert matcher.match("Ketotabf")["medicine_name"] == "Ketotab"
    assert matcher.match("Atrizine")["medicine_name"] == "Atrizin"
    assert matcher.match("paracetamol")["medicine_name"] == "Paracetamol"
def test_fuzzy_matching_does_not_change_or_supply_strength_digits():
    matcher = MedicineMatcher([{"medicine_name": "Paracetamol 650"}])
    assert matcher.match("Paracetamol 550")["status"] == "unreadable"
    assert matcher.match("Paracetamol")["status"] == "unreadable"
    assert matcher.match("Paracetamo1 650")["status"] == "unreadable"
    assert matcher.match("Paracetmol 650")["medicine_name"] == "Paracetamol 650"
