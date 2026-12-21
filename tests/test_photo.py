import numpy as np
from PIL import Image

from prescription import pages, photo
from scripts.page_metrics import overlap, pair
from scripts.photo_benchmark import fixtures


def test_photo_rectification_recovers_regions_in_original_coordinates(monkeypatch):
    monkeypatch.setenv("RX_RECTIFY","1")
    _,im,truth=next(case for case in fixtures() if case[0]=="angled")
    page=pages.pages(pages.encoded(im,lossless=True))[0]
    assert page["rectified"]
    transform=page["preview_to_original"]
    upright=pages.image(pages.decode(page["image"]))
    regions=pages.lines(upright,prefer_list=False)
    predicted=[{"box":photo.mapped_box([row[k] for k in ("x","y","w","h")],transform)}
               for row in regions]
    matched=pair(truth,predicted)
    assert len(matched)==5
    assert all(t and p and overlap(t["box"],p["box"])>.8 for t,p in matched)


def test_photo_flat_or_inconclusive_does_not_rewrite_raster(monkeypatch):
    monkeypatch.setenv("RX_RECTIFY","1")
    _,flat,_=next(fixtures())
    blank=Image.new("RGB",(550,740),"white")
    for im in (flat,blank):
        data=pages.pages(pages.encoded(im,lossless=True))[0]
        assert not data.get("rectified")
        assert (data["width"],data["height"])==im.size


def test_rectification_can_be_disabled(monkeypatch):
    monkeypatch.setenv("RX_RECTIFY","0")
    _,im,_=next(case for case in fixtures() if case[0]=="angled")
    result,transform=photo.rectification(im)
    assert result is im and transform is None


def test_projection_and_inverse_preserve_coordinates():
    source=[(0,0),(130,0),(130,100),(0,100)]
    target=[(4,12),(127,4),(150,108),(12,99)]
    matrix=photo.projection(source,target)
    assert np.allclose(photo.project(matrix,source),target)
    assert np.allclose(photo.project(np.linalg.inv(matrix),target),source)


def test_unaligned_photo_guidance_and_manual_fallback(monkeypatch):
    monkeypatch.setenv("RX_RECTIFY","0")
    _,im,_=next(case for case in fixtures() if case[0]=="angled")
    page=pages.pages(pages.encoded(im,lossless=True))[0]
    assert any("all four corners" in hint for hint in page["quality"])
    assert not page.get("normalized")
