import pytest
from PIL import Image
from scripts.annotation_audit import audit
from scripts.page_metrics import evaluate, overlap


def test_missing_and_wrong_accepted():
    t=dict(box=[0,0,100,40],text="fixture",product_id="A",strength="30 mg",duration="4 d")
    pred=dict(t,raw_text="fixture",accepted=True,strength="40 mg")
    data=[dict(id="one",vocabulary="open",truth=[t,dict(t,box=[0,60,100,40])],predictions=[pred])]
    r=evaluate(data)["groups"]["vocabulary=open"]
    assert r["accepted_precision"]["value"]==0
    assert r["detection_recall"]["value"]==.5 and r["missed"]==1
    assert r["wrong_accepted_fields"]["strength"]==1 and not r["gate"]
    assert r["fields"]["duration"]["value"]==.5
    pred.update(accepted=False)
    r=evaluate(data)["groups"]["vocabulary=open"]
    assert r["accepted_precision"]["value"] is None and r["abstention"]["value"]==1
    assert not r["gate"]
    with pytest.raises(ValueError):
        overlap([0,0,0,10],t["box"])


def test_consent_alias_and_duplicate(tmp_path):
    a=tmp_path/"one.png"
    Image.new("L",(30,20),255).save(a)
    b=tmp_path/"two.png"
    Image.new("L",(60,40),255).save(b)
    r=dict(image=str(a),source="clinic A",family="test",prescription="id",page="p1",
           text="word",split="train",review="qualified",consent=True,deidentified=True)
    groups,report=audit([r])
    assert report["missing"]["doctor"]==1 and len(groups["train"])==1
    other=dict(r,image=str(b),split="test",page="p2",prescription="other")
    for change in ({"consent":False},{"deidentified":False},{"review":"unknown"}):
        with pytest.raises(ValueError):
            audit([dict(r,**change)])
    with pytest.raises(ValueError,match="near duplicate"):
        audit([r,other])
    with pytest.raises(ValueError,match="family"):
        audit([r,dict(other,held_out=True)])
    with pytest.raises(ValueError,match="Synthetic"):
        audit([dict(other,synthetic=True)])


def test_vocabulary(tmp_path):
    from scripts.vocabulary import audit
    from zipfile import ZipFile
    z=tmp_path/"labels.zip"
    with ZipFile(z,"w") as f:
        f.writestr("Train_Label.csv","Images,Text\na,Name\nb,name\nc,name \n")
        f.writestr("Test_Labels.csv","Images,Text\nd,Name\n")
    result=audit(z)
    assert result["total"]==dict(rows=4,raw=3,casefold=1,casefold_without_trim=2,trimmed=2,normalized=1)


def test_research_contract_and_false_extraction():
    from scripts.calibrate import calibrate
    from scripts.page_metrics import eligible
    truth=dict(box=[0,0,40,20],product_id="P",text="Example",dose=None,strength="1.5 mg",form="tablet")
    pred=dict(truth,options=["P"],status="candidate identified",dose="5 ml",raw_text="Example")
    page=dict(id="x",doctor="d",truth=[truth],predictions=[pred],versions={"models":{"primary":{"sha256":"a"}},"catalog":"b"})
    assert eligible(pred)
    assert not eligible(dict(pred,options=["P","S"]))
    with pytest.raises(ValueError):
        calibrate([dict(page,split="final")])
    result=calibrate([dict(page,split="calibration",vocabulary="familiar")])
    assert not result["eligible"]
    score=result["report"]["groups"]["vocabulary=familiar"]
    assert score["false_extractions"]["dose"]==1
    assert score["top1"]["value"]==score["top3"]["value"]==1


def test_seed_and_changed_pixels(tmp_path):
    from scripts.run_pages import sample
    from scripts.train_expanded_ocr import validate_manifest
    import hashlib
    rows={}
    for i,split in enumerate(["train","validation","test"]):
        im=Image.new("RGB",(10,10),(i,30,50))
        path=tmp_path/(split+".png")
        im.save(path)
        rows[split]=[dict(image=str(path),text="example",pixel_sha256=hashlib.sha256(str(im.size).encode()+im.tobytes()).hexdigest(),
                          sha256=hashlib.sha256(path.read_bytes()).hexdigest())]
    assert validate_manifest(rows)
    assert sample(tmp_path,9,2)==sample(tmp_path,9,2)
    with pytest.raises(ValueError):
        validate_manifest(dict(rows,final=[]))
    Image.new("RGB",(10,10),"red").save(path)
    with pytest.raises(ValueError,match="Changed"):
        validate_manifest(rows)


def test_locked_final_rejects_changed_pages_and_shared_doctors(tmp_path):
    import hashlib
    import pytest
    from scripts.run_pages import verify_final, pipeline_hash, DECISION
    image=tmp_path/"sample"
    image.write_bytes(b"same")
    row=dict(split="final",locked=True,country="IN",doctor="new",truth=[],image=str(image),
             sha256=hashlib.sha256(image.read_bytes()).hexdigest())
    digest=hashlib.sha256(b"manifest").hexdigest()
    policy=dict(pipeline=pipeline_hash(),decision=DECISION,doctors=["old"])
    verify_final([row],b"manifest",digest,policy)
    with pytest.raises(ValueError,match="locked"):
        verify_final([row],b"changed",digest,policy)
    with pytest.raises(ValueError,match="doctor"):
        verify_final([dict(row,doctor="old")],b"manifest",digest,policy)
    image.write_bytes(b"changed")
    with pytest.raises(ValueError,match="changed"):
        verify_final([row],b"manifest",digest,policy)


def test_training_rejects_rotated_cross_split_duplicate(tmp_path):
    import hashlib
    from PIL import ImageDraw
    from scripts.train_expanded_ocr import validate_manifest

    source=Image.new("RGB",(80,80),"white")
    ImageDraw.Draw(source).line((6,19,64,40), fill="black", width=9)
    test=Image.new("RGB",(80,80),"red")
    splits={}
    for split,im in zip(("train","validation","test"),(source,source.rotate(90),test)):
        path=tmp_path/f"{split}.png"
        im.save(path)
        splits[split]=[dict(image=str(path),text="reviewed",sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                            pixel_sha256=hashlib.sha256(str(im.size).encode()+im.tobytes()).hexdigest())]
    with pytest.raises(ValueError,match="rotated"):
        validate_manifest(splits)
