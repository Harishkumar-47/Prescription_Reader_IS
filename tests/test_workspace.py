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
    result=w.dispatch("/api/read",{"image":data,"pdf":"Different 50 mg"},"")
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
