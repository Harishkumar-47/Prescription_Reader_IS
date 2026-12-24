import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from zipfile import ZipFile, ZipInfo

import pytest

from app import Application
from prescription.artifacts import checkpoint_ready, prepare_model
from prescription.recognizer import Recognizer


def test_preload_reuses_the_same_checkpoint(tmp_path, monkeypatch):
    (tmp_path/"model.safetensors").write_bytes(b"checkpoint fixture")
    reader = Recognizer(tmp_path)
    model = Mock()
    model.to.return_value = model
    model.eval.return_value = model
    processor = object()

    def load_processor(*args, **kwargs):
        assert reader.loading
        return processor

    load = Mock(side_effect=load_processor)
    weights = Mock(return_value=model)
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(
        device=str, cuda=SimpleNamespace(is_available=lambda: False)))
    monkeypatch.setitem(sys.modules, "transformers", SimpleNamespace(
        TrOCRProcessor=SimpleNamespace(from_pretrained=load),
        VisionEncoderDecoderModel=SimpleNamespace(from_pretrained=weights)))

    reader.load()
    reader.load()

    assert reader.model is model and reader.processor is processor and reader.digest
    assert not reader.loading
    load.assert_called_once()
    weights.assert_called_once()


def bundle(tmp_path, prefix="model", sharded=False, **extra):
    path=tmp_path/(prefix+".zip")
    files={"config.json":"{}", "preprocessor_config.json":"{}", "vocab.json":"{}", "merges.txt":"#version: 0.2"}
    if sharded:
        files.update({"model.safetensors.index.json":json.dumps({"weight_map":{"encoder":"part-1.safetensors","decoder":"part-2.safetensors"}}),
                      "part-1.safetensors":"weights1", "part-2.safetensors":"weights2"})
    else:
        files["model.safetensors"]="weights"
    files.update(extra)
    with ZipFile(path,"w") as archive:
        for name,text in files.items():
            archive.writestr(f"{prefix}/{name}",text)
        archive.writestr("results.json",'{"test":"not installed in the model directory"}')
    return path


@pytest.mark.parametrize("prefix",["model","medicine_ocr_best","best_model"])
def test_install_supported_exports_without_requiring_transformers5_processor_file(tmp_path,prefix):
    target=prepare_model(bundle(tmp_path,prefix),tmp_path/"installed")
    assert checkpoint_ready(target)
    assert not (target/"results.json").exists()
    assert not (target/"processor_config.json").exists()
    # An already installed checkpoint does not need the archive to remain present.
    assert prepare_model(tmp_path/"missing.zip",target)==target


def test_sharded_checkpoint_requires_every_safe_shard(tmp_path):
    target=prepare_model(bundle(tmp_path,sharded=True),tmp_path/"installed")
    assert checkpoint_ready(target)
    (target/"part-2.safetensors").unlink()
    assert not checkpoint_ready(target)
    (target/"model.safetensors.index.json").write_text(json.dumps({"weight_map":{"a":"../outside.safetensors"}}))
    assert not checkpoint_ready(target)
    (target/"model.safetensors.index.json").write_text(json.dumps({"weight_map":{"a":["invalid"]}}))
    assert not checkpoint_ready(target)


def test_invalid_candidate_does_not_replace_working_model(tmp_path):
    target=prepare_model(bundle(tmp_path),tmp_path/"installed")
    before=(target/"model.safetensors").read_bytes()
    invalid=tmp_path/"bad.zip"
    with ZipFile(invalid,"w") as archive:
        archive.writestr("model/config.json","{}")
    with pytest.raises(ValueError,match="missing"):
        prepare_model(invalid,target,force=True)
    assert (target/"model.safetensors").read_bytes()==before


def test_failed_atomic_replacement_restores_previous_checkpoint(tmp_path,monkeypatch):
    source=bundle(tmp_path)
    target=prepare_model(source,tmp_path/"installed")
    rename=Path.rename
    def fail_staged(self,destination):
        if self.name=="model":
            raise OSError("simulated rename failure")
        return rename(self,destination)
    monkeypatch.setattr(Path,"rename",fail_staged)
    with pytest.raises(OSError,match="simulated"):
        prepare_model(source,target,force=True)
    assert checkpoint_ready(target)


def test_unreviewed_incomplete_directory_and_size_limits(tmp_path):
    target=tmp_path/"incomplete";target.mkdir();(target/"notes.txt").write_text("keep")
    with pytest.raises(ValueError,match="incomplete"):
        prepare_model(bundle(tmp_path),target)
    assert (target/"notes.txt").read_text()=="keep"
    with patch("prescription.artifacts.MAX_WEIGHT_FILE_BYTES",1):
        with pytest.raises(ValueError,match="Unexpected"):
            prepare_model(bundle(tmp_path),tmp_path/"too-big")
    with patch("prescription.artifacts.MAX_MODEL_BYTES",1):
        with pytest.raises(ValueError,match="too large"):
            prepare_model(bundle(tmp_path),tmp_path/"total-too-big")


def test_reject_symbolic_links_and_ambiguous_prefixes(tmp_path):
    path=tmp_path/"symlink.zip"
    link=ZipInfo("model/tokenizer.json");link.create_system=3;link.external_attr=(0o120777<<16)
    with ZipFile(path,"w") as archive: archive.writestr(link,"/outside")
    with pytest.raises(ValueError,match="unsafe"):
        prepare_model(path,tmp_path/"linked")
    path=bundle(tmp_path)
    with ZipFile(path,"a") as archive: archive.writestr("best_model/extra.json","{}")
    with pytest.raises(ValueError,match="one model"):
        prepare_model(path,tmp_path/"ambiguous")


def test_fresh_checkout_serves_setup_state_without_weights(tmp_path,monkeypatch):
    application=Application(tmp_path)
    assert application.state()["model_available"] is False
    assert application.state()["detection"]["mode"]=="manual"
    monkeypatch.setattr("prescription.recognizer.missing_dependencies",lambda:[])
    with pytest.raises(RuntimeError,match="model is not installed"):
        application.action("/api/recognize",{"image":"ignored"})
    assert application.store.records()==[]


def test_explicit_candidate_does_not_replace_the_default_model(tmp_path):
    default=prepare_model(bundle(tmp_path),tmp_path/"models/medicine_ocr_best")
    candidate=prepare_model(bundle(tmp_path,"best_model"),tmp_path/"candidate")
    application=Application(tmp_path,model_dir=candidate)
    assert application.model_available
    assert application.recognizer.model_path==candidate
    assert checkpoint_ready(default)
