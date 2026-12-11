import importlib.util
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

SPEC = importlib.util.spec_from_file_location("evaluation", Path(__file__).resolve().parents[1] / "scripts/evaluate.py")
evaluation = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(evaluation)


def test_scores_closed_and_open_separately_and_defaults_to_case_insensitive():
    training = [{"text": "Ketotab"}]
    predictions = [
        {"reference": "KETOTAB", "prediction": "ketotab"},
        {"reference": "Atrizin", "prediction": "Atrizine"},
    ]
    report = evaluation.evaluate(predictions, training)
    assert set(report) == {"case_sensitive", "prediction_type", "closed_vocabulary", "open_vocabulary"}
    assert report["closed_vocabulary"]["exact_match"] == 1
    assert report["closed_vocabulary"]["cer"] == 0
    assert report["open_vocabulary"]["exact_match"] == 0
    assert report["open_vocabulary"]["cer"] == pytest.approx(1 / 7)
    assert report["open_vocabulary"]["wer"] == 1
    assert evaluation.evaluate(predictions, training, True)["closed_vocabulary"]["exact_match"] == 0


def test_empty_open_group_is_na_not_a_mixed_headline_score():
    report = evaluation.evaluate([{"text": "Aceta", "prediction": "Aceta"}], [{"text": "Aceta"}])
    assert report["open_vocabulary"] == {"examples": 0, "exact_match": None, "cer": None, "wer": None}


def test_name_membership_ignores_boundary_punctuation_but_scoring_keeps_it():
    report = evaluation.evaluate([{"text": "Aceta.", "prediction": "Aceta"}], [{"text": "ACETA"}])
    assert report["open_vocabulary"]["examples"] == 0
    assert report["closed_vocabulary"]["exact_match"] == 0
    assert report["closed_vocabulary"]["cer"] == pytest.approx(1 / 6)


def test_word_insertions_can_exceed_one_hundred_percent():
    score = evaluation.metrics([{"reference": "Aceta", "prediction": "wrong extra words"}])
    assert score["wer"] == 3


def test_held_out_whole_names_never_leak_even_case_variants_or_strengths():
    rows = [
        {"image": f"{name}_{index}.png", "medicine_name": name, "text": f"{name} {index}"}
        for name in ("Ketotab", "Atrizin", "Aceta", "Napa") for index in range(5)
    ]
    rows.append({"image": "case_variant.png", "medicine_name": "KETOTAB", "text": "KETOTAB 20"})
    parts = evaluation.split_by_name(rows, open_fraction=.5)
    names = lambda records: {evaluation.medicine_identity(row) for row in records}
    assert names(parts["open_test"]).isdisjoint(names(parts["train"]))
    assert names(parts["closed_test"]) <= names(parts["train"])
    assert names(parts["closed_test"]).isdisjoint(names(parts["open_test"]))
    assert sum(map(len, parts.values())) == len(rows)
    assert parts == evaluation.split_by_name(rows, open_fraction=.5)


def test_split_preserves_case_sensitive_ground_truth():
    rows = [{"medicine_name": name} for name in ("Aceta", "Napa", "Atrizin")]
    parts = evaluation.split_by_name(rows)
    assert {row["reference"] for records in parts.values() for row in records} == {"Aceta", "Napa", "Atrizin"}


def test_numeric_strengths_require_canonical_names_before_unseen_claims():
    with pytest.raises(ValueError, match="canonical medicine_name"):
        evaluation.split_by_name([{"text": "m-lucas 10"}, {"text": "m-lucas 20"}])
    with pytest.raises(ValueError, match="canonical medicine_name"):
        evaluation.evaluate([{"text": "m-lucas 20", "prediction": "m-lucas 20"}], [{"text": "m-lucas 10"}])


def test_image_conflicts_rejected_before_splitting():
    with pytest.raises(ValueError, match="conflicting"):
        evaluation.split_by_name([{"image": "same.png", "text": "Aceta"}, {"image": "same.png", "text": "Napa"}])


def test_conflicting_transcriptions_of_one_image_are_rejected_even_for_same_medicine():
    with pytest.raises(ValueError, match="conflicting"):
        evaluation.split_by_name([
            {"image": "same.png", "medicine_name": "Aceta", "text": "Aceta 10"},
            {"image": "same.png", "medicine_name": "Aceta", "text": "Aceta 20"},
        ])


def test_duplicate_images_removed_before_partitioning():
    rows = [{"image": "same.png", "text": "Aceta"}] * 3 + [{"image": "other.png", "text": "Napa"}]
    assert sum(map(len, evaluation.split_by_name(rows).values())) == 2


def test_cli_reports_only_two_groups_and_honors_case_sensitive(tmp_path, capsys):
    train = tmp_path / "train.json"
    train.write_text(json.dumps([{"text": "Aceta"}]))
    predictions = tmp_path / "predictions.csv"
    predictions.write_text("reference,prediction\nAceta,aceta\nAtrizin,Atrizine\n")
    output = tmp_path / "report.json"
    evaluation.main(["score", "--train", str(train), "--predictions", str(predictions), "--case-sensitive", "--output", str(output)])
    printed = capsys.readouterr().out
    assert "CLOSED vocabulary" in printed and "OPEN vocabulary" in printed
    assert "overall" not in printed.casefold()
    assert json.loads(output.read_text())["closed_vocabulary"]["exact_match"] == 0


def test_split_cli_only_resplits_existing_training_partition(tmp_path):
    source = tmp_path / "data.json"
    source.write_text(json.dumps({"train": [{"text": "Aceta"}, {"text": "Napa"}], "test": [{"text": "Frozen test medicine"}]}))
    output = tmp_path / "split"
    evaluation.main(["split", "--input", str(source), "--output-dir", str(output)])
    records = [row for path in output.glob("*.json") for row in json.loads(path.read_text())]
    assert not any(row["text"] == "Frozen test medicine" for row in records)


def test_existing_checkpoint_archive_reports_actual_training_partition(tmp_path):
    archive = tmp_path / "checkpoint.zip"
    with ZipFile(archive, "w") as bundle:
        bundle.writestr("clean_splits.json", json.dumps({"train": [{"text": "Aceta"}], "test": [{"text": "Atrizin"}]}))
        bundle.writestr("test_predictions.csv", "correct_name,prediction\nAtrizin,Atrizine\n")
    report = evaluation.evaluate(evaluation.read_rows(archive), evaluation.read_rows(archive, "train"))
    assert report["closed_vocabulary"]["examples"] == 0
    assert report["open_vocabulary"]["examples"] == 1


def test_original_label_csv_resolves_images_in_its_words_folder(tmp_path):
    images = tmp_path / "testing_words"
    images.mkdir()
    (images / "0.png").write_bytes(b"fixture image")
    labels = tmp_path / "testing_labels.csv"
    labels.write_text("IMAGE,MEDICINE_NAME,GENERIC_NAME\n0.png,Aceta,Paracetamol\n")
    rows = evaluation.read_rows(labels)
    assert rows[0]["image"] == str((images / "0.png").resolve())


@pytest.mark.parametrize("rows", [[], [{"text": "Only name"}]])
def test_name_split_rejects_insufficient_names(rows):
    with pytest.raises(ValueError):
        evaluation.split_by_name(rows)
