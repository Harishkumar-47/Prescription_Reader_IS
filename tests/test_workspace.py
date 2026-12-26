import base64
import io
import json
import shutil
from datetime import date,timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw
from app import Application
from prescription import accounts, catalog, pages


@pytest.fixture
def app(tmp_path):
    (tmp_path/"data").mkdir()
    for name in ("medicines.csv","india.json"):
        shutil.copy(Path("data")/name,tmp_path/"data")
    reader=SimpleNamespace(predict=lambda value:("Crocin 650 mg tablet BD for 5 days",b""))
    return Application(tmp_path,recognizer=reader)


def example():
    im=Image.new("RGB",(500,200),"white")
    for y in (20,100):
        ImageDraw.Draw(im).text((30,y),"Sample tablet",fill="black",font_size=30)
    return im


def test_pages_and_read(app):
    data=pages.encoded(example())
    w=app.workspace
    assert len(w.dispatch("/api/locate",{"image":data},"")["regions"])==2
    assert pages.lines(Image.new("RGB",(500,500),"white"))==[]
    word=Image.new("RGB",(160,60),"white")
    ImageDraw.Draw(word).text((5,4),"Sample",fill="black",font_size=32)
    result=w.dispatch("/api/read",{"image":pages.encoded(word),"pdf":"Different 50 mg"},"")
    assert result["pdf_check"].startswith("mismatch")
    assert result["product"]["identity"]["id"]=="in-crocin-650"
    assert result["fields"]==dict(strength=["650 mg"],form=["tablet"],frequency=["BD"],duration=["5 days"])
    assert not app.store.records()
    app.pipeline.verifier=SimpleNamespace(predict=lambda _:("Crocin 500 mg tablet",b""))
    assert w.read(data,"")["product"] is None


@pytest.mark.parametrize("line",["Crocin","Crocin 650 mg","Crocin 50 mg tablet","Crocin 500 mg ER tablet",
     "Crocin 500 mg capsule","Crocin 500 mg tablet + 10 mg", "Dalo Gso","Pain","Ace","தமிழ்","Tusq"])
def test_no_product(app,line):
    assert catalog.resolve(app.store,app.matcher,line)["product"] is None


@pytest.mark.parametrize("fmt",["PNG","JPEG","WEBP"])
def test_image_formats(fmt):
    b=io.BytesIO()
    example().save(b,fmt)
    assert pages.pages(base64.b64encode(b.getvalue()).decode())[0]["height"]==200


def test_pdf_and_bad_uploads():
    for value in ("abc",base64.b64encode(b"broken").decode(),"A"*11200001):
        with pytest.raises(ValueError):
            pages.pages(value)
    if not shutil.which("pdftoppm"):
        pytest.skip("Needs Poppler")
    b=io.BytesIO()
    example().save(b,"PDF",save_all=True,append_images=[example()])
    assert len(pages.pages(base64.b64encode(b.getvalue()).decode()))==2


def test_account_privacy(app):
    call=lambda token, action, **data:accounts.account(app.store,token,action,data)
    first,second=[call("","register",username=u,password="sample-local-password")["cookie"] for u in ("alice","beth")]
    with pytest.raises(PermissionError):
        call(first,"admin")
    with pytest.raises(ValueError):
        call(first,"save",items=[{}])
    rid=call(first,"save",consent=True,items=[dict(raw_text="test",fields={},correction="one")])["saved"]
    assert call(second,"history")["records"]==[]
    item=call(first,"history")["records"][0]["items"][0]
    with pytest.raises(PermissionError):
        call(second,"delete",id=rid)
    with pytest.raises(PermissionError):
        call(second,"correct",id=item["id"],label="other")
    call(first,"correct",id=item["id"],label="two")
    assert len(call(first,"history")["records"][0]["items"][0]["changes"])==2
    call(first,"delete",id=rid)
    with app.store.connect() as db:
        assert not db.execute("SELECT * FROM correction").fetchall()
        db.execute("UPDATE patient SET role='admin' WHERE username='beth'")
    call(second,"doctor",name="Test",clinic="Clinic")
    assert call(first,"me")["doctors"][0]["name"]=="Test"
    call(second,"toggle",kind="source",id="crocin",enabled=False)
    assert "in-crocin-650" not in catalog.products(app.store)
    call(first,"logout")
    assert call(first,"me")["user"] is None


def test_sync_rollback_and_freshness(app):
    d=json.loads(Path("data/india.json").read_text())
    d["products"][0]["form"]="different"
    with pytest.raises(ValueError):
        catalog.sync(app.store,json.dumps(d).encode())
    assert catalog.products(app.store)["in-crocin-500"]["identity"]["form"]=="tablet"
    obs=dict(product="in-crocin-500",source="crocin",amount=0,quantity=10,unit="tablets",category="MRP",currency="INR",
             availability="available",retrieved=date.today().isoformat())
    update=dict(products=[],sources=[],clinical=[],prices=[obs])
    with pytest.raises(ValueError):
        catalog.sync(app.store,json.dumps(update).encode())
    obs["amount"]=10
    assert catalog.current(obs)
    assert not catalog.current(obs,date.today()+timedelta(days=91))


def test_price_source_and_family(app,tmp_path):
    from scripts.reference_admin import fetch
    import hashlib
    item=catalog.resolve(app.store,app.matcher,"Tusq")
    assert item["candidate"]=="Tusq" and item["status"]=="needs review"
    d=json.loads(Path("data/india.json").read_text())
    d["sources"]=[dict(d["sources"][0],url="https://example.org",publisher="fixture",id="test",type="price observation")]
    d["products"]=d["clinical"]=[]
    d["prices"]=[dict(product="in-crocin-500",source="test",amount=12,quantity=10,unit="tablets",category="MRP",
                      currency="INR",retrieved=date.today().isoformat(),availability="available")]
    path=tmp_path/"feed.json"
    path.write_text(json.dumps(d))
    with pytest.raises(ValueError):
        fetch(str(path),"wrong")
    catalog.sync(app.store,fetch(str(path),hashlib.sha256(path.read_bytes()).hexdigest()))
    assert len(catalog.products(app.store)["in-crocin-500"]["prices"])==1
    d["prices"][0]["amount"]=25
    with pytest.raises(ValueError):
        catalog.sync(app.store,json.dumps(d).encode())


def test_page_runner(app,tmp_path):
    from scripts.run_pages import analyze
    path=tmp_path/"page.png"
    example().save(path)
    # One scripted OCR output per word, with known spacing.
    im=Image.new("RGB",(500,200),"white")
    for y in (20,100):
        ImageDraw.Draw(im).text((30,y),"Sample",fill="black",font_size=30)
    im.save(path)
    report=analyze(app,[dict(image=str(path))])[0]
    assert len(report["predictions"])==2
    assert all(not r["accepted"] and r["product_id"]=="in-crocin-650" for r in report["predictions"])


def test_digital_pdf_word_positions_and_hidden_layer(app):
    if not shutil.which("pdftotext"):
        pytest.skip("Requires Poppler")
    # Two independent text objects. The second is invisible in the rendered image.
    stream=b"BT /F1 18 Tf 30 200 Td (Visible) Tj 3 Tr 0 -120 Td (Unrelated) Tj ET"
    objects=[b"<< /Type /Catalog /Pages 2 0 R >>",
             b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
             b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 300] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
             b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
             b"<< /Length %d >>\nstream\n"%len(stream)+stream+b"\nendstream"]
    raw=b"%PDF-1.4\n"
    offsets=[]
    for i,obj in enumerate(objects,1):
        offsets.append(len(raw))
        raw+=b"%d 0 obj\n"%i+obj+b"\nendobj\n"
    xref=len(raw)
    raw+=b"xref\n0 6\n0000000000 65535 f \n"+b"".join(b"%010d 00000 n \n"%n for n in offsets)
    raw+=b"trailer\n<< /Root 1 0 R /Size 6 >>\nstartxref\n%d\n"%xref+b"%%EOF\n"
    page=pages.pages(base64.b64encode(raw).decode())[0]
    assert any(w[4]=="Visible" and 0<w[0]<w[2]<1 for w in page["words"])
    boxes=pages.locate(app.pipeline,page["image"])["regions"]
    assert boxes and all(b["y"]<page["height"]/2 for b in boxes)
    assert app.workspace.read(page["image"],"Unrelated")["pdf_check"].startswith("mismatch")


@pytest.mark.parametrize("suffix,dose",[("",None),(" 2.5 ml",["2.5 ml"])])
def test_concentration_not_dose(app,suffix,dose):
    row=catalog.resolve(app.store,app.matcher,"Calpol 120 mg/5 ml suspension"+suffix)
    assert row["fields"]["strength"]==["120 mg/5 ml"]
    assert row["fields"].get("dose")==dose


@pytest.mark.parametrize("raw,pid",[
    ("1. Tab. Crocin 650 mg PO","in-crocin-650"),
    ("Dolo 650 mg tablet","in-dolo-650"),
    ("Tab. Crocin 500 mg IV",None),
    ("Dolo 650 mg tablet ER",None),
    ("Calpol 500 mg + 1 mg tablet",None),
    ("1. Crocin 500 mg tablet + other",None),
])
def test_compatibility(app,raw,pid):
    row=catalog.resolve(app.store,app.matcher,raw)
    assert ((row["product"] or {}).get("identity",{}).get("id"))==pid


def test_source_versions_and_structured_quantities(app):
    original=catalog.snapshot(app.store)
    combo=catalog.products(app.store)["in-tusq-dx-liquid"]["identity"]["components"]
    assert len(combo)==3 and all(c["unit"]=="mg" and c["denominator"]=="5" for c in combo)
    assert app.store.lookup_information("Crocin")
    with app.store.connect() as db:
        db.execute("UPDATE source SET enabled=0 WHERE id='crocin'")
    assert not app.store.lookup_information("Crocin")
    assert catalog.snapshot(app.store)!=original


def test_latest_price_retraction(app):
    d=json.loads(Path("data/india.json").read_text())
    src=dict(d["sources"][0],id="price",type="price observation")
    obs=dict(product="in-crocin-500",source="price",category="MRP",quantity=10,unit="tablet",currency="INR",
             retrieved=(date.today()-timedelta(days=1)).isoformat(),availability="available",amount=15)
    catalog.sync(app.store,json.dumps(dict(sources=[src],products=[],clinical=[],prices=[obs,
        dict(obs,retrieved=date.today().isoformat(),availability="unavailable")])).encode())
    assert not catalog.products(app.store)["in-crocin-500"]["prices"]


@pytest.mark.parametrize("other,match",[("Paracetamol.",True),("Paracetamol 1 mg",False),("Paracetamol SR",False)])
def test_verifier_preserves_raw(app,other,match):
    app.recognizer.predict=lambda _:("Paracetamol",b"")
    app.pipeline.verifier=SimpleNamespace(predict=lambda _:(other,b""))
    row=app.workspace.read("","")
    assert row["secondary"]==other and row["raw_text"]=="Paracetamol"
    assert bool(row["candidate"])==match


@pytest.mark.parametrize("columns,count,border",[(1,3,True),(2,3,False),(1,20,False)])
def test_columns(columns,count,border):
    im=Image.new("RGB",(800,count*50+40),"white")
    draw=ImageDraw.Draw(im)
    if border:
        draw.rectangle((6,6,793,im.height-7),outline="black",width=3)
    for i in range(count):
        for j in range(columns):
            draw.text((28+410*j,20+i*50),"Example 500 mg",fill="black",font_size=23)
    assert len(pages.lines(im))==count*columns


def test_limit_is_reported(app,monkeypatch):
    monkeypatch.setattr(pages,"lines",lambda _:list(range(101)))
    result=pages.locate(app.pipeline,pages.encoded(example()))
    assert result["truncated"] and len(result["regions"])==100


def test_upgrade_legacy_tusq_family_preserves_local_state(app):
    seed = (app.root / "data/india.json").read_bytes()
    product = next(p for p in json.loads(seed)["products"] if p["id"] == "in-tusq-dx-liquid")
    old = dict(product)
    del old["family"]
    with app.store.connect() as db:
        db.execute("UPDATE product SET identity=?, enabled=0 WHERE id=?",
                   (json.dumps(old, sort_keys=True), product["id"]))
    for _ in range(2):
        Application(app.root, recognizer=app.recognizer)
    with app.store.connect() as db:
        identity, enabled = db.execute("SELECT identity,enabled FROM product WHERE id=?",
                                       (product["id"],)).fetchone()
        assert json.loads(identity) == product and enabled == 0
        old["strength"] = "conflicting value"
        db.execute("UPDATE product SET identity=? WHERE id=?",
                   (json.dumps(old, sort_keys=True), product["id"]))
    with pytest.raises(ValueError, match="Rejected reference update"):
        catalog.sync(app.store, seed)
    with app.store.connect() as db:
        assert json.loads(db.execute("SELECT identity FROM product WHERE id=?",
                                     (product["id"],)).fetchone()[0]) == old


def test_history_keeps_possible_instructions_out_of_dose(app):
    def call(token, action, **data):
        return accounts.account(app.store,token,action,data)
    token=call("", "register", username="reviewer", password="sample-local-password")["cookie"]
    note={"raw_text":"uncertain marks","box":{"x":40,"y":60,"w":80,"h":25}}
    item=dict(raw_text="Tablet example",fields={},possibleInstructions=[note],context_readings=[note],user_instruction={"text":"1-0-0"})
    call(token,"save",consent=True,items=[item])
    saved=call(token,"history")["records"][0]["items"]
    assert len(saved)==1
    assert saved[0]["evidence"]["possibleInstructions"]==[note]
    assert saved[0]["evidence"]["context_readings"]==[note]
    assert saved[0]["evidence"]["user_instruction"]=={"text":"1-0-0","review_required":True}
    assert saved[0]["evidence"]["fields"]=={}
    with pytest.raises(ValueError):
        call(token,"save",consent=True,items=[dict(item,possibleInstructions="invalid")])


def test_unknown_form_line_also_gets_second_reading(app):
    app.recognizer.predict=lambda _:("Tablet Exampleunknown",b"")
    app.pipeline.verifier=SimpleNamespace(predict=lambda _:("Tablet Differentunknown",b""))
    row=app.workspace.read("", "")
    assert row["raw_text"]=="Tablet Exampleunknown"
    assert row["secondary"]=="Tablet Differentunknown"
    assert row["reason"]=="checkpoint disagreement" and row["form_hint"]
    assert not row["fields"] and not row["candidate"] and not row["product"]


def test_manual_name_preserves_disconnected_letters(app):
    im=Image.new("RGB",(140,50),"white")
    draw=ImageDraw.Draw(im)
    for x in (10,55,100):
        draw.rectangle((x,10,x+20,35),fill="black")
    assert len(pages.word_crops(im))==3
    calls=[]
    def read(value):
        calls.append(value)
        return "Unknownword",b""
    app.recognizer.predict=read
    app.pipeline.verifier=SimpleNamespace(predict=read)
    data=pages.encoded(im)
    result=app.workspace.dispatch("/api/read",dict(image=data,name_only=True),"")
    assert calls==[data,data] and result["word_count"]==1
    assert result["candidate"] is None and result["secondary"]=="Unknownword"
    with pytest.raises(ValueError,match="Multiple lines"):
        app.workspace.dispatch("/api/read",dict(image=pages.encoded(example()),name_only=True),"")


def test_padding_variation_withholds_unstable_name(app):
    readings=iter(["Crocin 650 mg tablet","Crocin 500 mg tablet"])
    app.recognizer.predict=lambda _: (next(readings),b"")
    im=example().crop((0,0,360,65))
    row=app.workspace.dispatch("/api/read",{"image":pages.encoded(im),"name_only":True},"")
    assert row["reason"]=="crop disagreement" and row["secondary"]=="Crocin 500 mg tablet"
    assert row["product"] is row["candidate"] is row["information"] is None
    assert row["options"]==[] and row["fields"]=={}


@pytest.mark.parametrize("name",["Ace","Napa","Fexofast"])
def test_short_or_label_only_reading_is_evidence_only(app,name):
    row=catalog.resolve(app.store,app.matcher,name)
    assert row["raw_text"]==name and row["status"] in ("needs review","catalog match unavailable")
    assert not row["candidate"] and not row["information"]


def test_explicit_choice_requires_compatible_active_reference(app):
    def choice(text):
        return app.workspace.dispatch("/api/product",dict(text=text,id="in-dolo-650"),"")["product"]
    p=choice("Dolo")
    assert p["sources"]["uses"]["publisher"]=="Micro Labs" and p["clinical"]["uses"]
    assert p["prices"]==[] and "common_effects" not in p["clinical"]
    for raw in ("Dolo 500 mg tablet","Dolo 650 mg capsule","Different","Dolo ER"):
        with pytest.raises(ValueError):
            choice(raw)
    with app.store.connect() as db:
        db.execute("UPDATE source SET enabled=0 WHERE id='micro-list'")
    with pytest.raises(ValueError):
        choice("Dolo")


@pytest.mark.parametrize("text",["Dolo 650","Tab. Dolo-650","Dolo 650 tablet","Dolo 650 1-0-1"])
def test_bare_number_only_filters_options(app,text):
    row=catalog.resolve(app.store,app.matcher,text)
    assert row["fields"]["unconfirmed_number"]==["650"]
    assert "strength" not in row["fields"] and "dose" not in row["fields"]
    assert row["product"] is None and [x["id"] for x in row["options"]]==["in-dolo-650"]


def test_correction_requires_compatible_explicit_choice(app):
    call=lambda text: app.workspace.dispatch("/api/correction",dict(text=text),"")
    result=call("Crocin 650 mg tablet")
    assert [r["id"] for r in result["options"]]==["in-crocin-650"]
    assert "product" not in result and "clinical" not in result
    for text in ("Crocin 999 tablet","Unknown 650","Dolo 650 capsule","Dolo 650 mg ER","Dalo Bio"):
        assert not call(text)["options"]
    assert catalog.parse("Crocin 650 mg tablet 1 tablet")[1]["dose"]==["1 tablet"]
    with pytest.raises(ValueError):
        call("  ")


@pytest.mark.parametrize("raw",["Cap Ocid 20","Cap. OCID 20 1-0-0","Ocid-20"])
def test_ocid_with_number_requires_review(app,raw):
    row=catalog.resolve(app.store,app.matcher,raw)
    assert row["fields"]["unconfirmed_number"]==["20"]
    assert not row["product"] and "dose" not in row["fields"]
    assert [o["id"] for o in row["options"]]==["in-ocid-20"]
    detail=app.workspace.dispatch("/api/product",dict(id="in-ocid-20",text=raw),"")["product"]
    assert detail["identity"]["composition"]=={"Omeprazole":"20 mg"}
    assert detail["sources"]["uses"]["country"]=="GB" and detail["prices"]==[]


@pytest.mark.parametrize("raw",["Cap Cild Zo","Cap Ocid 40","Ocid DSR 20","Tab Ocid 20","Cap Ocid 20 mg SR"])
def test_unconfirmed_or_conflicting_readings_never_select_ocid(app,raw):
    row=catalog.resolve(app.store,app.matcher,raw)
    assert not row["product"] and not row["options"]


def test_ingredient_guidance_cannot_apply_to_different_product(app):
    seed=json.loads(Path("data/india.json").read_text())
    next(r for r in seed["clinical"] if r["source"].startswith("nhs-omeprazole"))["product"]="in-dolo-650"
    with pytest.raises(ValueError):
        catalog.sync(app.store,json.dumps(seed).encode())


@pytest.mark.parametrize("raw",["1-0-0","1 – 0 – 0","0-1-0","1 - 0 - 1"])
def test_timing_is_not_a_medicine(app,raw):
    row=catalog.resolve(app.store,app.matcher,raw)
    assert row["kind"]=="schedule" and row["fields"]=={"frequency":[raw]}
    assert not row["product"] and not row["candidate"]
    inline=catalog.resolve(app.store,app.matcher,"Cap Ocid 20 "+raw)
    assert inline["fields"]["frequency"]==[raw] and inline["options"]


def test_timing_image_bypasses_word_recognizer(app):
    im=Image.new("RGB",(180,48),"white")
    draw=ImageDraw.Draw(im)
    draw.line((14,7,14,40),fill="black",width=4)
    for x in [33,101]:
        draw.line((x,23,x+19,23),fill="black",width=3)
    for x in [63,134]:
        draw.ellipse((x,8,x+24,40),outline="black",width=4)
    app.recognizer.predict=lambda _:pytest.fail("Unexpected medicine OCR on timing marks")
    row=app.workspace.dispatch("/api/read",dict(image=pages.encoded(im)),"")
    assert row["kind"]=="schedule" and row["raw_text"]=="1-0-0"
    draw.rectangle((63,8,87,40),fill="black")
    assert pages.schedule_marks(im) is None


def test_fragmented_cursive_clustering():
    im=Image.new("RGB",(380,44),"white")
    draw=ImageDraw.Draw(im)
    for l,r in [(4,30),(48,104),(112,120),(163,181),(199,212),(232,280),(306,368)]:
        draw.line((l,3,r,40),fill="black",width=3)
    assert len(pages.word_crops(im))==3


@pytest.mark.parametrize("text,expected",[
    ("Tab. Crocinn 650 mg 1-0-0","Tab. Crocin 650 mg 1-0-0"),
    ("Cap Omeprrazole 20","Cap Omeprazole 20"),
    ("Ketotabf","Ketotab"),("Atrizine","Atrizin")])
def test_catalog_spelling_preserves_written_fields(app,text,expected):
    row=catalog.resolve(app.store,app.matcher,text)
    assert row["proposed_text"]==expected and row["raw_text"]==text
    assert not row["product"] and not row["candidate"] and not row["options"]
    assert not row["information"] and row["status"]=="needs review"


@pytest.mark.parametrize("text",["Tab. Crocinn 750 mg","Crocinn 650 mg capsule","Crocinn ER",
    "Crocinn + other","Cild Zo","1-0-0","Crocinn 650 mg 5 ml tablet","Crocinn 650 mg + 50 mg"])
def test_no_spelling_proposal_on_conflict(app,text):
    row=catalog.resolve(app.store,app.matcher,text)
    assert not row.get("suggestion") and not row["product"]


def test_generic_is_not_a_product_or_substitution(app):
    row=catalog.resolve(app.store,app.matcher,"Cap Omeprazole 20 mg")
    assert row["candidate"]=="Omeprazole" and row["reason"]=="ingredient only"
    assert not row["product"] and [p["id"] for p in row["options"]]==["in-ocid-20"]
    assert not catalog.resolve(app.store,app.matcher,"Dextromethorphan hydrobromide")["options"]
    assert {"Omeprazole","Ocid","Tusq Dx"} <= set(app.state()["catalog_names"])
    with app.store.connect() as db:
        db.execute("UPDATE source SET enabled=0 WHERE id='nppa-ocid20'")
    assert "Omeprazole" not in app.state()["catalog_names"]
    assert not catalog.resolve(app.store,app.matcher,"Cap Omeprrazole 20").get("suggestion")


def test_spelling_disagreement_withholds_edit(app):
    app.recognizer.predict=lambda _:("Ketotabf",b"")
    app.pipeline.verifier=SimpleNamespace(predict=lambda _:("Ketotaf",b""))
    row=app.workspace.read("","")
    assert not row["suggestion"] and not row["proposed_text"]


def marked_page():
    im=Image.new("RGB",(500,650),"white")
    draw=ImageDraw.Draw(im)
    draw.text((45,28),"Header",fill="#aaaaaa",font_size=20)
    for y in (130,208,286,364):
        draw.line((45,y,57,y),fill="black",width=3)
        draw.text((78,y-17),"T.",fill="black",font_size=20)
        draw.text((121,y-17),"Name",fill="black",font_size=20)
        draw.text((215,y-17),"500 mg",fill="black",font_size=20)
        draw.text((333,y+6),"1-0-0",fill="black",font_size=16)
    # A trailing pen stroke joins consecutive entries on the right.
    draw.line((385,284,391,376),fill="black",width=2)
    draw.text((48,510),"Other notes",fill="black",font_size=22)
    return im


def test_separate_marked_lines_and_keep_evidence(app):
    data=pages.encoded(marked_page())
    response=app.workspace.dispatch("/api/locate",dict(image=data),"")
    assert response["mode"]=="list words" and response["quality"]
    boxes=response["regions"]
    assert len(boxes)==4
    for box,y in zip(boxes,(130,208,286,364)):
        word=box["word"]
        assert box["y"]<=y<box["y"]+box["h"]
        assert 100<word["x"]<130 and 158<word["x"]+word["w"]<215
        assert box["y"]<=word["y"] and word["y"]+word["h"]<=box["y"]+box["h"]
    fallback=app.workspace.dispatch("/api/locate",dict(image=data,all_lines=True),"")
    assert fallback["mode"]=="line proposals"
    assert any(b["y"]>450 for b in fallback["regions"])


def test_list_detection_needs_repeated_prefixes():
    im=marked_page()
    ImageDraw.Draw(im).rectangle((0,230,499,649),fill="white")
    assert pages.list_regions(pages.ink_mask(im))==[]


@pytest.mark.parametrize("text,ids",[
    ("- T. Azee 500 mg",["in-azee-500"]),
    ("T. Pan 40 mg",["in-pan-40"]),
    ("Pan",["in-pan-20","in-pan-40"]),
    ("Pain",[]),("Ace",[]),("Dalo",[]),("Syp Tusq",[]),
    ("T. Azee 500 mg ER",[]),("Pan 40 mg injection",[])])
def test_checked_list_text_never_autocorrects_to_regression_names(app,text,ids):
    result=app.workspace.dispatch("/api/correction",{"text":text},"")
    assert [x["id"] for x in result["options"]]==ids
    assert not result["suggestion"]


def test_smooth_regions_never_reach_decoder(app):
    app.recognizer.predict=lambda _: pytest.fail("decoder called on background")
    gradient=Image.linear_gradient("L").resize((350,90))
    for im in (gradient,Image.new("L",(250,60),176)):
        result=app.workspace.read(pages.encoded(im.convert("RGB")),None,im)
        assert result["status"]=="unreadable" and result["candidate"] is None
        assert result["word_count"]==0 and "Refocus" in result["error"]
    ImageDraw.Draw(gradient).text((18,35),"Example",fill=30,font_size=24)
    assert not pages.lacks_strokes(gradient)


@pytest.mark.parametrize("text,name", [
    ("Tab. Dolo 650 mg 1-0-0 x 7 days after food","Dolo"),
    ("Syp Tusq 1 tsp","Tusq"),
    ("Dolo 650 mg tablet after meals","Dolo"),
    ("Tab. Crocin 650 mg BD × 3 days","Crocin"),
])
def test_instruction_words_stay_out_of_name(text,name):
    assert catalog.parse(text)[0]==name


def test_prefix_catalog_browse_returns_references_without_resolving_the_crop(app):
    browse=lambda prefix,form="":app.workspace.dispatch("/api/catalog-prefix",
        {"prefix":prefix,"form":form},"")
    results=browse("cro","tab")
    assert results["total"]==2
    assert {row["example"]["identity"]["id"] for row in results["matches"]}=={"in-crocin-500","in-crocin-650"}
    assert all("candidate" not in row and "confidence" not in row for row in results["matches"])
    assert browse("cro","syrup")=={"matches":[],"total":0}
    assert browse("D","tablet")["matches"][0]["name"]=="Dolo"
    with app.store.connect() as db:
        db.execute("UPDATE product SET enabled=0 WHERE id='in-dolo-650'")
    assert not browse("Dolo")["matches"]
    with pytest.raises(ValueError,match="first letters"):
        browse("1-0-1")


@pytest.mark.parametrize("raw,name,form",[
    ("T Dolo 650 mg","Dolo","tablet"),
    ("1) T. Dolo 650 mg","Dolo","tablet"),
    ("Syp- Example 5 ml","Example","syrup"),
    ("Syr: Example 5 ml","Example","syrup"),
    ("Cap-Ocid 20 mg","Ocid","capsule"),
    ("Susp. Example 120 mg/5 ml","Example","suspension"),
    ("Oint: Example","Example","ointment"),
    ("Inj. Example","Example","injection"),
    ("Example cream","Example","cream"),
])
def test_written_form_labels_preserve_names_and_evidence(raw,name,form):
    parsed,fields,spans=catalog.parse_spans(raw)
    assert parsed==name
    span,=[item for item in spans if item["field"]=="form"]
    assert span["value"]==catalog.canonical(fields["form"][0])==form
    assert raw[span["start"]:span["end"]]==span["raw"]
    if "/" in raw:
        assert "dose" not in fields


@pytest.mark.parametrize("text,product",[
    ("T Dolo 650 mg","in-dolo-650"),
    ("1) T. Dolo 650 mg","in-dolo-650"),
    ("Cap-Ocid 20 mg","in-ocid-20"),
    ("Tab-Crocin 500 mg","in-crocin-500"),
    ("Tab.Crocin 650 mg","in-crocin-650"),
    ("Cap-Dolo 650 mg",None),
    ("Syp: Dolo 650 mg",None),
    ("T Dolo 500 mg",None),
    ("Cap-Ocid 20 mcg",None),
    ("Tab-Crocin 500 mg ER",None),
    ("Cap-Ocid or Crocin 20 mg",None),
    ("Clinic header",None),
    ("Xqwertina",None),
])
def test_written_form_and_strength_must_agree_with_catalog(app,text,product):
    row=catalog.resolve(app.store,app.matcher,text)
    assert (row["product"]["identity"]["id"] if row["product"] else None)==product
    assert row["raw_text"]==text and row["review_required"]


def test_structured_spelling_preview_is_never_product_selection(app):
    raw="Tab-Crocinn 650 mg"
    row=catalog.resolve(app.store,app.matcher,raw)
    assert row["suggestion"]=="Crocin" and row["proposed_text"]=="Tab-Crocin 650 mg"
    assert row["suggestion_product"]["identity"]["id"]=="in-crocin-650"
    assert not row["candidate"] and not row["product"] and row["options"]==[]
    assert catalog.review_candidates(app.store,app.matcher,row,[],row["fields"])[0]["confidence"] is None
    for wrong in ("Cap-Crocinn 650 mg","T Crocinn 649 mg","T Crocinn 650 mcg","T Crocinn 650 mg ER"):
        assert not catalog.resolve(app.store,app.matcher,wrong).get("suggestion_product")
    with app.store.connect() as db:
        db.execute("UPDATE product SET enabled=0 WHERE id!='in-crocin-650'")
    ingredient=catalog.resolve(app.store,app.matcher,"Tab Paracetamo 650 mg")
    assert ingredient["suggestion"]=="Paracetamol"
    assert ingredient["suggestion_product"] is None


def test_schedule_and_meal_evidence_preserved(app):
    text="Tab. Dolo 650 mg 1-0-0 x 7 days after food"
    row=catalog.resolve(app.store,app.matcher,text)
    assert row["candidate"]=="Dolo" and row["raw_text"]==text
    assert row["fields"]["frequency"]==["1-0-0"]
    assert row["fields"]["duration"]==["7 days"]
    assert row["fields"]["meal_instruction"]==["after food"]
    assert catalog.parse("Syp Tusq 1 tsp")[1]["dose"]==["1 tsp"]
    assert catalog.parse("Brand X 3 days")[0]=="Brand X"
    assert not catalog.resolve(app.store,app.matcher,text.replace("650","655"))["product"]


def test_numbered_list_with_edge_shadow_and_indented_directions():
    im=Image.new("RGB",(800,1060),"#cccccc")
    draw=ImageDraw.Draw(im)
    draw.rectangle((0,0,9,750), fill="#424242")
    draw.text((60,35),"Clinic header",font_size=34,fill="black")
    for i in range(3):
        y=220+i*240
        for x,text in [(60,f"{i+1})"),(135,"Example"),(340,"10 mg"),(640,"Qty 30")]:
            draw.text((x,y),text,fill="black",font_size=32)
        draw.text((135,y+65),"-   Follow instructions",font_size=30,fill="black")
    regions=pages.lines(im)
    assert len(regions)==3
    for i,row in enumerate(regions):
        box=row["word"]
        assert 95<box["x"]<150 and 240<box["x"]+box["w"]<340
        assert box["y"]<=240+i*240<box["y"]+box["h"]
        assert row["w"]>700
    assert pages.lines(im,prefer_list=False)!=regions
    draw.rectangle((300,675,590,754), fill="#cccccc")
    draw.text((287,700),"Another",font_size=32,fill="black")
    last=pages.numbered_regions(im)[-1]
    assert last["multiple_words"] and last["word"]["x"]+last["word"]["w"]>400
    draw.rectangle((600,0,799,1060),fill="#cccccc")
    assert pages.numbered_regions(im)==[]


def test_generic_names_are_never_product_confirmation(app):
    row=catalog.resolve(app.store,app.matcher,"Telmisartan")
    assert row["candidate"]=="Telmisartan" and row["product"] is None
    assert "nhm.gov.in" in row["information"]["information_source"]
    for raw,target in [("Amodipine","Amlodipine"),("Ferrous Ascoribate","Ferrous Ascorbate")]:
        row=catalog.resolve(app.store,app.matcher,raw)
        assert row["candidate"] is None and row["suggestion"]==target
        assert not row["product"] and not row["information"]
    assert not catalog.resolve(app.store,app.matcher,"Ferrous")["candidate"]


def test_character_suggestion_is_review_only(app):
    result=catalog.resolve(app.store,app.matcher,"Ferrous Ascoribate")
    assert result["candidate"] is None and not result["product"]
    assert result["spelling_edits"]==[dict(operation="delete",position=14,before="i",after="")]
    info=result["suggestion_info"]
    assert "Ferimac-XT" in info["scope"] and "torquepharma" in info["information_source"]
    assert "combination" in info["uses"] and info["common_effects"]
    assert not catalog.resolve(app.store,app.matcher,"Ferrous Ascoribate 200 mg").get("suggestion_info")


def test_context_is_separate_and_retains_raw(app):
    im=Image.new("RGB",(180,50),"white")
    ImageDraw.Draw(im).text((4,5),"Letters",font_size=32,fill="black")
    encoded=pages.encoded(im)
    seq=iter(["5 mg","Take 1 tablet once daily","1-0-0","after breakfast"])
    app.recognizer.predict_images=lambda chips:[next(seq)]
    rows=app.workspace.instructions([encoded]*4)
    assert rows[0]["fields"]=={"strength":["5 mg"]}
    assert rows[1]["fields"]=={"dose":["1 tablet"],"frequency":["once daily"]}
    assert rows[2]["fields"]=={"frequency":["1-0-0"]}
    assert rows[3]["fields"]=={"meal_instruction":["after breakfast"]}
    assert all(row["review_required"] and "candidate" not in row for row in rows)
    with pytest.raises(ValueError):
        app.workspace.instructions([encoded]*5)


def test_numbered_context_crops_exclude_quantity_column():
    im=Image.new("RGB",(800,1060),"white")
    draw=ImageDraw.Draw(im)
    for y in (200,460,720):
        for x,text in [(60,"2)"),(135,"Example"),(340,"10 mg"),(640,"Qty 30")]:
            draw.text((x,y),text,fill="black",font_size=32)
        draw.text((135,y+65),"1-0-0",font_size=30,fill="black")
    rows=pages.numbered_regions(im)
    assert len(rows)==3
    for row in rows:
        assert [a["kind"] for a in row["context"]]==["inline","below"]
        assert all(a["x"]+a["w"]<640 for a in row["context"])


def test_instruction_entry_does_not_call_medicine_matcher(app):
    text="1 tablet 1-0-0 after food for 7 days"
    row=app.workspace.dispatch("/api/instruction",{"text":text},"")
    assert row["review_required"] and row["text"]==text and "candidate" not in row
    assert row["fields"]==dict(dose=["1 tablet"],frequency=["1-0-0"],meal_instruction=["after food"],duration=["7 days"])
    assert "dose" not in app.workspace.instruction_fields("120 mg/5 ml")
    with pytest.raises(ValueError):
        app.workspace.dispatch("/api/instruction",{"text":""},"")


def test_nearby_generic_keeps_uncertain_number_unresolved(app):
    line=app.workspace.annotate_context("Folic Acid 5 5 m g")
    assert line["nearby_generic"]=="Folic Acid" and line["unresolved_strength"]
    assert "strength" not in line["fields"] and "candidate" not in line
    assert app.workspace.annotate_context("Folic Acid 1.5 mg")["fields"]["strength"]==["1.5 mg"]
    for raw in ("Take 1 tablet","Folic Acix 1.5 mg","Dolo 650 mg"):
        assert "nearby_generic" not in app.workspace.annotate_context(raw)


@pytest.mark.parametrize("raw",["A 0 mg","1 5 mg","1. 5 mg","0 mg/5 ml","0 tablet","1,5 mg"])
def test_zero_or_broken_number_is_unresolved(app,raw):
    fields=app.workspace.instruction_fields(raw)
    assert not fields.get("strength") and not fields.get("dose")


def test_valid_fraction_and_schedule(app):
    assert app.workspace.instruction_fields("0.5 mg 1-0-0 7 days")=={
        "strength":["0.5 mg"],"frequency":["1-0-0"],"duration":["7 days"]}


@pytest.mark.parametrize("raw,name",[
    ("dolss50","Dolo"),("Dailywhere 60K","Dailyshine"),("T.Thymonm 50cap","Thyronorm"),
])
def test_related_catalog_search_stays_review_only(app,raw,name):
    row=catalog.resolve(app.store,app.matcher,raw)
    assert row["related_reference"]["name"]==name
    assert row["review_required"] and row["status"]=="needs review"
    assert row["raw_text"]==raw and not row["candidate"] and not row["product"] and not row["options"]
    assert "dose" not in row["fields"]
    if name=="Dolo":
        related=row["related_reference"]
        assert related["example"]["identity"]["strength"]=="650 mg"
        assert related["example"]["clinical"]["uses"] and related["information"]["serious_effects"]
        with app.store.connect() as db:
            db.execute("UPDATE product SET enabled=0 WHERE id='in-dolo-650'")
        assert not catalog.resolve(app.store,app.matcher,raw).get("related_reference")


@pytest.mark.parametrize("raw",["N. Calazolin","Clinic header","Dolo 500 mg tablet","dolss 500 mg","dolss 50 ER"])
def test_weak_search_declines_unrelated_or_explicit_conflict(app,raw):
    assert not catalog.resolve(app.store,app.matcher,raw).get("related_reference")


@pytest.mark.parametrize("notation,slots",[
    ("1-0-1",("1","0","1")),("0-0-1",("0","0","1")),("1-1-1",("1","1","1")),
    ("1/2-0-1/2",("1/2","0","1/2")),("1 0 1",("1","0","1")),
    ("1 – 0 – 1",("1","0","1")),
])
def test_schedule_spans_keep_fractional_slots_and_source(notation,slots):
    raw="Tab. Example   "+notation+"    15 days"
    _,fields,spans=catalog.parse_spans(raw)
    assert fields["frequency"]==[notation]
    assert fields["duration"]==["15 days"]
    span=next(s for s in spans if s["field"]=="frequency")
    assert tuple(span["value"].values())==slots
    assert span["raw"]==raw[span["start"]:span["end"]]==notation


def test_typed_weekly_quantity_duration_and_units():
    _,fields,spans=catalog.parse_spans("50 mcg twice weekly Mon and Thu for 8 weeks")
    assert fields["strength"]==["50 mcg"] and fields["frequency"]==["twice weekly"]
    assert fields["weekdays"]==["Mon and Thu"]
    assert next(s for s in spans if s["field"]=="duration")["value"]=={"amount":8,"unit":"weeks"}
    assert catalog.field_value("duration","1 month")[0]=={"amount":1,"unit":"month"}
    assert catalog.parse("Qty: 30 tablets")==("",{"quantity":["Qty: 30 tablets"]})
    assert catalog.parse("120 mg/5 ml")[1]=={"strength":["120 mg/5 ml"]}


def test_review_candidates_preserve_digits_and_unknowns(app):
    primary=catalog.resolve(app.store,app.matcher,"Dolo 500 mg")
    hypotheses=[dict(text="Dolo 500 mg",method="greedy"),dict(text="Dolo 650 mg",method="beam")]
    assert all(c["evidence"]!="Dolo 650 mg" for c in
               catalog.review_candidates(app.store,app.matcher,primary,hypotheses,primary["fields"]))
    unknown=catalog.resolve(app.store,app.matcher,"Xqwertina")
    assert catalog.review_candidates(app.store,app.matcher,unknown,[],{})==[]
    both=catalog.resolve(app.store,app.matcher,"Dolo or Crocin")
    assert both["reason"]=="possible alternatives on one line" and both["candidate"] is None


def test_written_issue_date_is_separate_from_saved_time(app):
    username="date-reader"
    session=accounts.account(app.store,"","register",dict(username=username,password="value-for-date-test"))["cookie"]
    entry={"raw_text":"Example", "fields":{}, "item_id":"page1-item1"}
    with pytest.raises(ValueError):
        accounts.account(app.store,session,"save",dict(consent=True,items=[entry],issued_on="2026-02-30"))
    accounts.account(app.store,session,"save",dict(consent=True,items=[entry],issued_on="2026-07-12"))
    saved,=accounts.account(app.store,session,"history",{})["records"]
    assert saved["issued_on"]=="2026-07-12" and saved["created"]!=saved["issued_on"]
    assert saved["items"][0]["evidence"]["item_id"]=="page1-item1"


def test_partial_catalog_review(app):
    for raw in ("DOL…", "C?OCI…", "DOL..."):
        row=catalog.resolve(app.store, app.matcher,raw)
        found=catalog.review_candidates(app.store,app.matcher,row,[],row["fields"])
        assert [h["name"] for h in found]==["Crocin" if raw.startswith("C") else "Dolo"]
        assert not row["product"] and found[0]["confidence"] is None
        assert not catalog.review_candidates(app.store,app.matcher,dict(row,reason="crop disagreement"),[],{})
    for raw in ("DOL… 500 mg","Cap. DOL…","DOL… SR","650","Q?T…","K…","NovelName"):
        assert not catalog.partial_names(app.store,raw)
    item=catalog.products(app.store)["in-dolo-650"]
    assert item["sources"]["serious_effects"]["country"]=="GB"


def test_single_entry_multi_line(app):
    with pytest.raises(ValueError,match="Multiple lines"):
        app.workspace.dispatch("/api/read",dict(image=pages.encoded(example()),single_entry=True),"")


def test_failed_ocr_then_reviewed_variant(app):
    dispatch = app.workspace.dispatch
    original = "Dalo Bio"
    app.recognizer.predict = lambda _: (original,b"")
    reading = app.workspace.read("image","")
    assert not reading["options"] and not reading["product"]
    reviewed = {"text":"Dolo 650 mg tablet"}
    variants = dispatch("/api/correction",reviewed,"")
    assert [v["id"] for v in variants["options"]] == ["in-dolo-650"]
    record = dispatch("/api/product",dict(reviewed,id="in-dolo-650"),"")["product"]
    assert record["identity"]["composition"] == {"Paracetamol":"650 mg"}
    assert "manufacturer lists" in record["clinical"]["uses"]
    assert "severe allergic reactions" in record["clinical"]["serious_effects"]
    assert record["prices"] == [] and reading["raw_text"] == original


def test_footed_schedule_in_a_tight_crop():
    from PIL import ImageFont
    from itertools import product
    font=ImageFont.truetype("DejaVuSans.ttf",34)
    def crop(text):
        image=Image.new("RGB",(320,90),"white")
        ImageDraw.Draw(image).text((14,8),text,font=font,fill="black")
        box=pages.lines(image)[0]
        x,y,w,h=map(box.get,("x","y","w","h"))
        return image.crop((x,y,x+w,y+h))
    for digits in product("01",repeat=3):
        text="-".join(digits)
        assert pages.schedule_marks(crop(text))==text
    for text in ("2-0-1","1-0-7","A-B-C","1+0+1","ABC","10 mg","650","1-0","1-0-1-0"):
        assert pages.schedule_marks(crop(text)) is None, text


def test_prefix_search_preserves_variant_constraints(app):
    def ids(text):
        found=app.workspace.dispatch("/api/catalog-prefix",{"prefix":"cro","evidence":text},"")
        return [x["example"]["identity"]["id"] for x in found["matches"]]
    assert ids("T. Cro… 650 mg")==["in-crocin-650"]
    assert ids("Cro… 500")==["in-crocin-500"]
    for conflicting in ["Cro… 50 mcg","Cap. Cro… 650 mg","Cro… 650 mg SR","Cro… + Other","Cro… 6.5"]:
        assert ids(conflicting)==[]


def test_azee_facts_follow_exact_variant_and_enabled_source(app):
    store=app.store
    def detail():
        return app.workspace.dispatch("/api/product",dict(text="Azee 500 mg tablet",id="in-azee-500"),"")["product"]
    product=detail()
    assert product["sources"]["identity"]["country"]=="IN"
    assert product["sources"]["uses"]["country"]=="GB"
    assert "nausea" in product["clinical"]["common_effects"]
    with store.connect() as db:
        db.execute("UPDATE source SET enabled=0 WHERE id=?", (product["sources"]["common_effects"]["id"],))
    assert "common_effects" not in detail()["clinical"] and "uses" in detail()["clinical"]


def test_new_upload_can_preview_while_old_model_call_finishes(app):
    data=dict(image=pages.encoded(example()))
    w=app.workspace
    with w.processing:
        assert len(w.dispatch("/api/pages",data,"")["pages"])==1
        with pytest.raises(RuntimeError,match="Reader busy"):
            w.dispatch("/api/read",data,"")
        with w.previews, pytest.raises(RuntimeError,match="another preview"):
            w.dispatch("/api/pages",data,"")
    with pytest.raises(ValueError):
        w.dispatch("/api/pages",{"image":"bad"},"")
    assert len(w.dispatch("/api/pages",data,"")["pages"])==1


def test_tall_line_elsewhere_does_not_split_thin_connected_letter():
    im=Image.new("RGB",(1024,1500),"white")
    draw=ImageDraw.Draw(im)
    draw.rectangle((90,100,250,260),fill="black")
    draw.rectangle((110,500,200,515),fill="black")
    draw.rectangle((140,515,143,550),fill="black")
    draw.rectangle((100,550,360,600),fill="black")
    boxes=pages.lines(im,prefer_list=False)
    assert len(boxes)==2
    assert boxes[1]["y"]<=500 and boxes[1]["y"]+boxes[1]["h"]>600


@pytest.mark.parametrize("name",["Napa","Ace","Fexo"])
def test_short_word_requires_deliberate_catalog_browse(app,name):
    result=catalog.resolve(app.store,app.matcher,name)
    assert not result["candidate"] and not result["information"] and not result["options"]
    lookup=app.workspace.dispatch("/api/catalog-prefix",{"prefix":name,"evidence":name},"")
    info=next(r["info"] for r in lookup["matches"] if r["name"]==name)
    assert info["uses"] and info["information_source"].startswith("https://")
    assert info.get("common_effects") or info.get("serious_effects")


@pytest.mark.parametrize("name",["Aceta","Azithrocin","Esoral","Baclofen","Paracetamol"])
def test_practice_reference_uses_sourced_ingredient_guidance(app,name):
    result=catalog.resolve(app.store,app.matcher,name)
    info=result["information"]
    assert info["uses"] and info["scope"] and info["information_source"].startswith("https://")
    assert info.get("common_effects") or info.get("serious_effects")
    assert not result["product"]


@pytest.mark.parametrize("count,step", [(3,145),(8,153),(12,139),(18,95)])
def test_numbered_landscape_and_long_lists(app,count,step):
    page=Image.new("RGB",(800,count*step+30),"white")
    draw=ImageDraw.Draw(page)
    for i in range(count):
        y=10+i*step
        for x,text in [(50,f"{i+1})"),(135,"Example"),(340,"10 mg"),(640,"Qty 30")]:
            draw.text((x,y),text,fill="black",font_size=32)
        draw.text((135,y+50),"1-0-0",font_size=30,fill="black")
    result=app.workspace.dispatch("/api/locate",{"image":pages.encoded(page)},"")
    assert result["mode"]=="list words" and not result["truncated"]
    assert len(result["regions"])==count
    for i,entry in enumerate(result["regions"]):
        name=entry["word"]
        assert 100<name["x"]<150 and 250<name["x"]+name["w"]<340
        assert name["y"]<=35+i*step<name["y"]+name["h"]
        assert [r["kind"] for r in entry["context"]]==["inline","below"]
        for box in entry["context"]:
            assert box["x"]+box["w"]<640
            assert i*step<=box["y"]<box["y"]+box["h"]<=10+(i+1)*step


def test_new_long_fixture_and_generic_sources(app):
    from scripts.long_list_fixture import fixture, NAMES
    im=fixture()
    rows=pages.lines(im)
    assert len(rows)==len(NAMES)
    for i,(entry,name) in enumerate(zip(rows,NAMES)):
        y=85+i*134
        word=entry["word"]
        assert word["y"]<=y+20<word["y"]+word["h"]
        assert 120<word["x"]<160 and word["x"]+word["w"]<700
        assert entry["multiple_words"] == (" " in name)
        item=catalog.resolve(app.store,app.matcher,name)
        assert item["candidate"]==name and not item["product"]
        assert item["information"]["uses"]
        if i<6 or name=="Folic Acid":
            assert "https://www.nhs.uk/" in item["information"]["information_source"]
            assert item["information"]["common_effects"]


def test_margin_words_keep_original_line_and_withhold_on_misalignment():
    im=Image.new("RGB",(530,510),"white")
    draw=ImageDraw.Draw(im)
    for y in (50,150,250,350,450):
        draw.ellipse((9,y-16,45,y+16),outline="black",width=3)
        draw.text((65,y-20),"T.",font_size=32,fill="black")
        draw.text((145,y-20),"Example",font_size=32,fill="black")
        draw.text((320,y-20),"SR 20",font_size=32,fill="black")
    proposals=pages.margin_regions(im)
    assert len(proposals)==5
    for entry in proposals:
        assert entry["partial_name"] and entry["w"]==im.width
        assert 112<entry["word"]["x"]<160
        assert entry["word"]["x"]+entry["word"]["w"]<320
    draw.rectangle((115,225,529,280),fill="white")
    draw.text((260,230),"Example",font_size=32,fill="black")
    assert pages.margin_regions(im)==[]
    assert pages.margin_regions(im.crop((0,0,530,200)))==[]


def test_foreign_reference_never_confirms_indian_product(app):
    row=catalog.resolve(app.store,app.matcher,"relentus")
    assert row["information"]["generic_name"]=="Tizanidine"
    assert "Bangladesh" in row["information"]["scope"]
    assert row["product"] is None and not row["options"]


@pytest.mark.parametrize("name",["Renova","Cartilex"])
def test_brand_reference_cannot_supply_variant_or_inherit_suffix(app,name):
    row=catalog.resolve(app.store,app.matcher,name)
    assert row["information"]["uses"] and "Bangladesh" in row["information"]["scope"]
    assert row["product"] is None and not row["options"]
    variant=catalog.resolve(app.store,app.matcher,name+" Plus")
    assert not variant["information"] and not variant["product"]


def test_shifted_number_column_preserves_row_and_isolates_word():
    from scripts.page_metrics import overlap
    im=Image.new("RGB",(600,540),"white")
    draw=ImageDraw.Draw(im)
    expected=[]
    for i in range(5):
        x,y=42+10*i,60+100*i
        draw.ellipse((x,y-19,x+39,y+19),outline="black",width=3)
        draw.text((129,y-20),"T.",font_size=32,fill="black")
        draw.text((200,y-20),"Example",font_size=32,fill="black")
        draw.text((417,y-20),"SR 20",font_size=32,fill="black")
        expected.append([200,y-16,130,32])
    entries=pages.lines(im)
    assert len(entries)==len(expected)
    for entry,target in zip(entries,expected):
        assert entry["partial_name"] and entry["w"]==im.width
        assert overlap(target,[entry["word"][k] for k in "xywh"])>=.5
    # A single long stroke across the left margin is not a compact marker.
    draw.rectangle((0,135,120,185),fill="black")
    assert not pages.margin_regions(im)


def test_clipped_dash_column_handles_optional_form_prefix():
    from scripts.page_metrics import overlap
    im=Image.new("RGB",(720,760),"white")
    draw=ImageDraw.Draw(im)
    expected=[]
    for i,y in enumerate([85,345,585]):
        x=16-8*i
        draw.line((x,y,x+29-i*6,y-2),width=4,fill="black")
        a=140 if i!=1 else 74
        if i!=1:
            draw.text((70,y-37),"T.",font_size=40,fill="black")
        draw.text((a,y-37),"Example",font_size=40,fill="black")
        draw.text((414,y-37),"20",font_size=40,fill="black")
        draw.text((147,y+46),"Practice only",font_size=30,fill="black")
        expected.append([a,y-31,149,40])
    rows=pages.lines(im)
    assert len(rows)==3
    for row,target in zip(rows,expected):
        assert row["partial_name"] and row["w"]==im.width
        assert overlap(target,[row["word"][k] for k in "xywh"])>=.5
    assert not pages.edge_list(im.crop((0,0,720,550)))
    assert len(pages.lines(im,prefer_list=False))>3


def test_greedy_limit_blocks_incomplete_identity_and_instructions(app):
    from prescription.recognizer import reached_limit
    assert reached_limit([2]+[3]*32,2)
    assert not reached_limit([2]+[3]*31+[2],[2,5])
    assert not reached_limit([2,3],2)
    app.recognizer.predict_checked=lambda value:("Crocin 650 mg tablet",b"",True)
    result=app.workspace.read("crop","")
    assert result["reason"]=="reading reached token limit"
    assert result["ocr_hypotheses"][0]["truncated"]
    assert not result["options"] and not result["fields"] and not result["candidates"]
    assert not result["product"] and not result["information"]
    app.recognizer.predict_images=lambda images,checked:[("15 days",True)]*len(images)
    im=Image.new("RGB",(230,60),"white")
    ImageDraw.Draw(im).text((15,8),"Duration",font_size=30,fill="black")
    context=app.workspace.instructions([pages.encoded(im)])[0]
    assert context["truncated"] and not context["fields"]


def test_private_profile_and_name_sign_in(app):
    def call(token, action, **payload):
        return app.workspace.dispatch("/api/account/"+action,payload,token)

    credentials=dict(name="Sample Person", password="x")
    created=call("","register",**credentials)
    first=created["cookie"]
    assert call(first,"profile")["full_name"]=="Sample Person"
    assert "recovery_code" not in created
    with pytest.raises(ValueError, match="already in use"):
        call("","register",name="sample person",password="y")
    with pytest.raises(ValueError, match="Enter a password"):
        call("","register",name="Empty Test",password="")
    profile=dict(full_name="Sample",phone="+91 00000 00000",email="test@example.org",
                 doctor_details="Example doctor",treatment="Test")
    assert call(first,"profile",save=True,**profile)==profile
    other=call("","register",username="other",password="sample-local-password")["cookie"]
    assert not any(call(other,"profile",patient_id=1).values())
    with pytest.raises(PermissionError):
        call("","profile")
    with pytest.raises(ValueError):
        call(first,"profile",save=True,email="not valid")
    call(first,"logout")
    assert not call(first,"me")["user"]
    assert call(other,"me")["user"]
    token=call("","login",name="sample person",password="x")["cookie"]
    assert call(token,"profile")==profile


def test_vision_details_require_compatible_catalog_evidence(app):
    entry=dict(name="Crocin",strength="650 mg",form="tablet",frequency="1-0-1",
               uncertain=False,uses="invented",side_effects="fictional")
    app.recognizer.extract_medicines=lambda _: [
        entry,dict(entry,form="ointment"),dict(entry,uncertain=True),dict(entry,strength="501 mg")]
    assert app.state()["vision"]
    result=app.workspace.dispatch("/api/scan-page",{"image":pages.encoded(example())},"")
    first,ointment,uncertain,strength=result["medicines"]
    assert first["product"]["identity"]["id"]=="in-crocin-650"
    assert first["frequency"]=="1-0-1"
    # Generated text is kept separate: it never pollutes the sourced fields.
    for m in result["medicines"]:
        assert "invented" not in str(m["information"]) and "fictional" not in str(m["product"])
    # Every medicine carries the generated details (shown labelled as unverified);
    # the model, not this code, leaves them empty for names it cannot read.
    for m in result["medicines"]:
        assert m["generated"]=={"uses":"invented","side_effects":"fictional"}
    assert all(not m["product"] and not m["information"] for m in (ointment,uncertain,strength))


def test_assistant_validates_input_and_passes_guardrails(app):
    captured={}
    app.recognizer.chat=lambda system,user,max_tokens=500:(captured.update(system=system,user=user) or "Paracetamol relieves pain. General information, not medical advice.")
    # Empty and over-long questions are refused before any model call.
    for bad in ("","   ","x"*501):
        with pytest.raises(ValueError):
            app.workspace.dispatch("/api/assistant",{"question":bad},"")
    result=app.workspace.dispatch("/api/assistant",
        {"question":"what is this for?","medicines":[{"name":"Dolo","strength":"650mg","form":"tablet"}]},"")
    assert "not medical advice" in result["answer"]
    assert "UNTRUSTED" in captured["system"] and "personalised medical advice" in captured["system"]
    assert "Dolo" in captured["user"] and "what is this for?" in captured["user"]


def test_assistant_needs_the_vision_engine(app):
    # The default stub recognizer has no chat(); the endpoint must refuse clearly.
    if hasattr(app.recognizer,"chat"):
        del app.recognizer.chat
    with pytest.raises(ValueError):
        app.workspace.dispatch("/api/assistant",{"question":"hi"},"")


def test_vision_bulk_form_name_is_not_a_monograph(app):
    app.matcher.names["example 25mg capsule"]="Example 25mg Capsule"
    entry=dict(name="Example",strength="25mg",form="capsule",uncertain=False)
    app.recognizer.extract_medicines=lambda _: [entry,dict(entry,form="ointment")]
    capsule,ointment=app.workspace.scan_page("fixture")["medicines"]
    assert capsule["listing"]=="Example 25mg Capsule"
    assert not capsule["product"] and not capsule["information"]
    assert not ointment["listing"]


def test_label_lookup_requires_compatible_catalog_match(app, monkeypatch):
    from prescription import drug_labels

    checked = []
    monkeypatch.setattr(drug_labels, "lookup", lambda ingredient, form:
                        checked.append((ingredient, form)) or {"status": "found"})
    app.catalog_ingredients[drug_labels.product_key("Allegra 120mg Tablet")] = {"Fexofenadine"}
    details = app.workspace.medicine_details
    assert details({"text": "Allegra 120 mg tablet"})["status"] == "found"
    assert details({"text": "Dolo 650 mg tablet"})["status"] == "ingredient"
    assert details({"text": "Allegra 150 mg tablet"})["status"] == "no_match"
    assert details({"text": "Dolo 650 mg ointment"})["status"] == "no_match"
    assert details({"text": "Dollo 650 mg tablet"})["status"] == "no_match"
    app.catalog_ingredients["example 1% ointment"] = {"Clotrimazole"}
    assert details({"text": "Example 1% ointment"})["status"] == "no_match"
    assert details({"text": "Example 1% ointment topical"})["status"] == "found"
    assert checked == [("Fexofenadine", "tablet"), ("Clotrimazole", "ointment")]


def test_drug_label_selects_single_ingredient_ndc_and_cites_label(monkeypatch):
    from prescription import drug_labels

    product = {"generic_name": "Acetaminophen", "dosage_form": "TABLET", "route": ["ORAL"],
               "active_ingredients": [{"name": "ACETAMINOPHEN"}],
               "marketing_category": "ANDA", "product_ndc": "12345-123"}
    label = {"set_id": "015a6179-bacb-452d-b594-4de628ddc11d", "purpose": ["Fixture use."],
             "openfda": {"route": ["ORAL"], "substance_name": ["ACETAMINOPHEN"],
                         "product_ndc": ["12345-123"]}}

    def query(dataset, search, limit):
        if dataset == "ndc":
            assert 'route:"ORAL"' in search
            return [dict(product, dosage_form="OINTMENT"), product]
        return [dict(label, openfda=dict(label["openfda"], substance_name=["CODEINE", "ACETAMINOPHEN"])), label]

    monkeypatch.setattr(drug_labels, "query", query)
    drug_labels.fetch.cache_clear()
    try:
        assert drug_labels.lookup("Paracetamol", "tablet") == {
            "status": "found",
            "label": {"ingredient": "acetaminophen", "form": "tablet",
                      "details": {"uses": ["Fixture use."], "side_effects": [], "warnings": []},
                      "source_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=" + label["set_id"]},
        }
    finally:
        drug_labels.fetch.cache_clear()


def test_legacy_account_can_sign_in_with_saved_full_name(app):
    def call(action, token="", **payload):
        return app.workspace.dispatch("/api/account/"+action,payload,token)

    old = call("register", username="legacy-logon", full_name="Example Person", password="test-password")["cookie"]
    with pytest.raises(ValueError, match="Name or password is incorrect"):
        call("login", name="Example Person", password="incorrect")
    with pytest.raises(ValueError, match="already in use"):
        call("register", name="example person", password="x")
    signed_in = call("login", name="  EXAMPLE PERSON  ", password="test-password")["cookie"]
    assert call("me", signed_in)["user"] == call("me", old)["user"]
    assert call("login", name="legacy-logon", password="test-password")["cookie"]


def test_near_spelling_shows_sourced_candidate_uses(app):
    details = app.workspace.medicine_details
    result = details({"text": "Cabugolin 0.25 mg tablet"})
    assert result["status"] == "candidate"
    assert result["candidate"] == "Cabgolin"
    assert result["ingredient"] == "Cabergoline"
    assert "high prolactin" in result["information"]["uses"]
    assert "medlineplus.gov" in result["information"]["information_source"]
    assert details({"text": "Cabgolin 0.25 mg tablet"})["status"] == "ingredient"
    for text in ["Cabugolin 0.75 mg tablet", "Cabugolin 0.25 mg capsule", "Cabugolin tablet"]:
        assert details({"text": text})["status"] == "no_match"
