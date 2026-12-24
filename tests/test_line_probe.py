import hashlib
import json

import pytest
from PIL import Image, ImageDraw

from scripts import line_probe


def test_line_probe_keeps_failures_and_checks_manifest(tmp_path):
    im=Image.new("RGB",(240,60),"white")
    draw=ImageDraw.Draw(im)
    draw.text((10,12),"Test 40 mg",font_size=26,fill="black")
    f=tmp_path/"row.png"
    im.save(f)
    manifest=tmp_path/"rows.json"
    row=dict(authorized=True,deidentified=True,reviewed=True,split="development",
             image=f.name,text="Test 40 mg",sha256=hashlib.sha256(f.read_bytes()).hexdigest())
    manifest.write_text(json.dumps([row]))
    line=line_probe.probe(manifest,"line",lambda chip:("Test 40 mcg",True))
    assert line["truncated_lines"]==line["numeric_or_unit_mismatches"]==1
    assert line["exact_match"]==0
    words=iter(["Test","40","mg"])
    split=line_probe.probe(manifest,"word",lambda chip:(next(words),False))
    assert split["exact_match"]==1 and split["numeric_or_unit_mismatches"]==0
    for bad in (dict(row,sha256="wrong"),dict(row,split="final"),dict(row,reviewed=False)):
        manifest.write_text(json.dumps([bad]))
        with pytest.raises(ValueError):
            list(line_probe.load_lines(manifest))
    manifest.write_text(json.dumps([row,row]))
    with pytest.raises(ValueError,match="Duplicate"):
        list(line_probe.load_lines(manifest))
    Image.new("RGB",im.size,"white").save(f)
    row["sha256"]=hashlib.sha256(f.read_bytes()).hexdigest()
    manifest.write_text(json.dumps([row]))
    result=line_probe.probe(manifest,"word",lambda chip:pytest.fail("blank"))
    assert result["segmentation_failures"]==result["examples"]==1
    assert result["cer"]==1
