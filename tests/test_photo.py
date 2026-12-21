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


def test_calibration_fingerprint_tracks_photo_switches(monkeypatch):
    from scripts.run_pages import pipeline_hash

    monkeypatch.setenv("RX_RECTIFY","0")
    original=pipeline_hash()
    monkeypatch.setenv("RX_RECTIFY","1")
    assert pipeline_hash()!=original


def test_shadow_projection_recovers_lines_without_rewriting_pixels(monkeypatch):
    monkeypatch.setenv("RX_RECTIFY","1")
    _,im,truth=next(case for case in fixtures() if case[0]=="shadow")
    page=pages.pages(pages.encoded(im,lossless=True))[0]
    upright=pages.image(pages.decode(page["image"]))
    transform=page["preview_to_original"]

    def recall(switch):
        monkeypatch.setenv("RX_LOCAL_LINES",switch)
        regions=pages.lines(upright,prefer_list=False)
        boxes=[{"box":photo.mapped_box([row[k] for k in ("x","y","w","h")],transform)}
               for row in regions]
        return sum(bool(t and p) for t,p in pair(truth,boxes))

    pixels=upright.tobytes()
    assert recall("1")==5 and recall("0")==3
    assert upright.tobytes()==pixels


def test_crop_cleanup_is_opt_in_and_keeps_original_evidence(monkeypatch):
    from prescription.crop import CLEANUP_STEPS, crop_cleanup, recognition_image

    im=Image.new("RGB",(140,32),(130,100,80))
    original=im.tobytes()
    monkeypatch.setenv("RX_CROP_CLEANUP","0")
    assert recognition_image(im) is im
    monkeypatch.setenv("RX_CROP_CLEANUP","1")
    trial=recognition_image(im)
    assert trial.tobytes()==crop_cleanup(im,CLEANUP_STEPS).tobytes()
    assert trial.height>im.height and im.tobytes()==original
