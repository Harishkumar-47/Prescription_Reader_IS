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
