import json
import ast
import base64
import gzip
from pathlib import Path
from zipfile import ZipFile

import pytest
from PIL import Image

from scripts.prepare_expanded_training import clean_rows, common_coverage, contains_name, make_splits
from scripts.prepare_detector_data import prepare, validate_boxes
from scripts.train_expanded_ocr import accumulation_window, grouped_scores, selection_score, validate_manifest, optimizer_groups
from scripts.build_training_notebook import build, FILES, ROOT
from scripts.export_ocr_checkpoint import export_checkpoint
from prescription.artifacts import prepare_model


def test_export_validation_checkpoint_without_test_results(tmp_path):
    checkpoint = tmp_path / "best_model"
    checkpoint.mkdir()
    for name in ("config.json", "preprocessor_config.json", "tokenizer.json", "model.safetensors"):
        (checkpoint / name).write_bytes(b"fixture")
    for name in ("run_settings.json", "history.json"):
        (tmp_path / name).write_text("{}")
    preview = export_checkpoint(tmp_path)
    with ZipFile(preview) as bundle:
        assert not json.loads(bundle.read("export_status.json"))["held_out_evaluation_included"]
        assert "results.json" not in bundle.namelist()
    assert prepare_model(preview, tmp_path / "installed").is_dir()
    with pytest.raises(ValueError, match="Required reports"):
        export_checkpoint(tmp_path, evaluated=True)
    for name in ("results.json", "training_manifest.json", "test_predictions.csv"):
        (tmp_path / name).write_text("fixture")
    with ZipFile(export_checkpoint(tmp_path, evaluated=True)) as bundle:
        assert json.loads(bundle.read("export_status.json"))["held_out_evaluation_included"]
        assert "results.json" in bundle.namelist()


def word(tmp_path, index, text, split="train", source="original_kaggle", medicine=True):
    path=tmp_path/f"{index}.png"
    Image.new("RGB", (20,12), (index%256,index//256,0)).save(path)
    return {"image":str(path), "text":text, "split":split, "source":source,
            "medicine_name":text if medicine else None}


def test_cross_source_pixel_duplicates_and_conflicts(tmp_path):
    a=word(tmp_path,1,"Dolo")
    b=dict(a,source="rxhandbd",split="test")
    copy=tmp_path/"copy.bmp"
    Image.open(a["image"]).save(copy)
    b["image"]=str(copy)
    kept,removed=clean_rows([a,b])
    assert len(kept)==1 and kept[0]["split"]=="test"
    assert removed[0]["reason"]=="duplicate_pixels"
    b["text"]="Other"
    kept,removed=clean_rows([a,b])
    assert not kept and {r["reason"] for r in removed}=={"conflicting_labels"}


def test_name_holdout_excludes_strength_variants_and_test_leakage(tmp_path):
    rows=[]
    for index,name in enumerate(["Dolo","Crocin","Ace","Fexo"]):
        for offset,split in enumerate(["train","validation","test"]):
            rows.append(word(tmp_path,index*10+offset,name,split))
        rows.append(word(tmp_path,100+index,name.upper()+" 650",source="rxhandbd",medicine=False))
    for index in range(20):
        rows.append(word(tmp_path,200+index,"clinical text",source="rxhandbd",medicine=False))
    rows.append(word(tmp_path,250,"different instruction",split="test",source="rxhandbd",medicine=False))
    splits,report=make_splits(rows,open_fraction=.25)
    held=set(report["held_out_medicine_names"])
    assert not any(contains_name(r["text"],held) for r in splits["train"]+splits["validation"])
    opened=[r for r in splits["test"] if r["evaluation_group"]=="open_vocabulary_medicines"]
    assert len(opened)==3
    assert all(r["medicine_name"].casefold() in held for r in opened)
    assert any(r["reason"]=="mentions_held_out_medicine" for r in report["removed"])
    assert all(r["upstream_split"]!="test" for r in splits["train"]+splits["validation"])
    assert sum(len(r) for r in splits.values())+len(report["removed"])==len(rows)
    assert make_splits(rows,open_fraction=.25)[1]["held_out_medicine_names"]==sorted(held)
    digests=[{r["pixel_sha256"] for r in splits[s]} for s in splits]
    assert not (digests[0]&digests[1] or digests[0]&digests[2] or digests[1]&digests[2])
    validate_manifest(splits)


def test_common_medicine_coverage_reports_missing_without_inventing(tmp_path):
    splits={"train":[word(tmp_path,1,"DOLO 650",medicine=False)],"test":[]}
    report=common_coverage(splits,targets=["Dolo","Crocin"])
    assert report=={"Dolo":{"train":1,"test":0},"Crocin":{"train":0,"test":0}}
    assert not contains_name("Dolonex",{"dolo"})


def test_extra_kaggle_words_keep_existing_test_and_exclude_held_names(tmp_path):
    from scripts.add_kaggle_words import extend

    table = ["filename,label"]
    for i, label in enumerate(["Fixal 10", "Nims", "Breeky", "nims", "Other"]):
        Image.new("RGB", (24, 12), (i, 20, 30)).save(tmp_path / f"{i}.jpg", quality=100)
        table.append(f"{i}.jpg,{label}")
    (tmp_path / "labels.csv").write_text("\n".join(table))
    test = dict(text="Fixal", medicine_name="Fixal", pixel_sha256="original",
                evaluation_group="open_vocabulary_medicines")
    splits = {"train": [], "validation": [], "test": [test]}
    extended = extend(splits, tmp_path)
    assert extended["test"] == [test]
    assert not splits["train"]
    train, validation = [{r["text"].lower() for r in extended[key]} for key in ("train", "validation")]
    assert train and validation and train.isdisjoint(validation)
    assert "fixal 10" not in train | validation


def test_invalid_splits_and_training_manifest(tmp_path):
    with pytest.raises(ValueError,match="Fractions"):
        make_splits([],open_fraction=0)
    with pytest.raises(ValueError,match="two verified"):
        make_splits([word(tmp_path,1,"Dolo")])
    with pytest.raises(ValueError,match="empty"):
        validate_manifest({})
    a=word(tmp_path,2,"Dolo")
    a["pixel_sha256"]="same"
    with pytest.raises(ValueError,match="duplicate"):
        validate_manifest({s:[a] for s in ["train","validation","test"]})


def test_partial_accumulation_and_source_selection():
    assert [accumulation_window(i,10,4) for i in range(10)]==[4]*8+[2]*2
    report=grouped_scores([{"source":"a","text":"Ace","prediction":"Ace"},
                           {"source":"b","text":"Ab","prediction":"Ac"}],"source")
    assert selection_score(report)==.25
    with pytest.raises(ValueError,match="Invalid"):
        selection_score({})
    with pytest.raises(ValueError,match="Invalid"):
        selection_score({"a":{"cer":float("nan")}})


def test_optimizer_includes_encoder_decoder_and_projection():
    weights=[object(),object(),object()]
    class Model:
        def named_parameters(self):
            return iter(zip(["encoder.weight","decoder.weight","enc_to_dec_proj.weight"],weights))
    groups=optimizer_groups(Model())
    assert groups[0]["params"]==weights[:1]
    assert groups[1]["params"]==weights[1:]


@pytest.mark.parametrize("text",["1 .5 .5 .2 .2", "0 .5 .5 nan .2", "0 0 0 1 1", "0 .5 .5 0 .2", "0 .2 .3"])
def test_detector_rejects_bad_annotations(text):
    with pytest.raises(ValueError):
        validate_boxes(text)


def test_detector_preparation_splits_pages_not_regions(tmp_path):
    archive=tmp_path/"pages.zip"
    with ZipFile(archive,"w") as z:
        for index in range(10):
            row=word(tmp_path,index,f"word{index}")
            z.write(row["image"],f"images/page{index}.png")
            z.writestr(f"labels/page{index}.txt","0 .5 .5 .2 .2\n0 .2 .2 .1 .1\n")
    output=tmp_path/"prepared"
    report=prepare(archive,output)
    assert report["counts"]=={"test":1,"val":1,"train":8}
    groups=[{r["sha256"] for r in rows} for rows in report["splits"].values()]
    assert not (groups[0]&groups[1] or groups[1]&groups[2] or groups[0]&groups[2])
    assert json.loads((output/"data.yaml").read_text())["names"]==["medicine_name"]
    assert len(list((output/"labels/train").glob("*.txt")))==8
    with pytest.raises(ValueError,match="empty"):
        prepare(archive,output)


def test_detector_rejects_unsafe_archives_and_missing_boxes(tmp_path):
    archive=tmp_path/"bad.zip"
    with ZipFile(archive,"w") as z:
        z.writestr("../bad.txt","bad")
    with pytest.raises(ValueError,match="Unsafe"):
        prepare(archive,tmp_path/"unsafe")
    row=word(tmp_path,1,"test")
    with ZipFile(archive,"w") as z:
        z.write(row["image"],"images/page.png")
    with pytest.raises(ValueError,match="Missing"):
        prepare(archive,tmp_path/"missing")


def test_colab_notebook_bundles_current_scripts_and_has_no_fake_outputs():
    notebook=build()
    namespace={}
    for cell in notebook["cells"]:
        if cell["cell_type"]!="code":
            continue
        source="".join(cell["source"])
        tree=ast.parse(source)
        assert not cell["outputs"] and cell["execution_count"] is None
        if "BUNDLE_PAYLOAD=" in source:
            for node in tree.body:
                if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="BUNDLE_PAYLOAD" for t in node.targets):
                    payload=ast.literal_eval(node.value)
                    namespace=json.loads(gzip.decompress(base64.b64decode(payload)))
    assert set(namespace)==set(FILES)
    assert all(source==(ROOT/name).read_text() for name,source in namespace.items())
