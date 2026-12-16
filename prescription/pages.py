"""Bounded, local page decoding. PDF text is only corroborating evidence."""
import base64
import io
import re
import subprocess
import tempfile
from pathlib import Path
from xml.etree import ElementTree

from PIL import Image, ImageOps

LIMIT = 8 * 1024 * 1024
MAX_PAGES = 6


def decode(value):
    if not isinstance(value, str) or len(value) > 11200000:
        raise ValueError("Choose a file up to 8 MiB.")
    raw = base64.b64decode(value, validate=True)
    if not 0 < len(raw) <= LIMIT:
        raise ValueError("Choose a file up to 8 MiB.")
    return raw


def image(raw):
    try:
        with Image.open(io.BytesIO(raw), formats=["PNG", "JPEG", "WEBP"]) as im:
            if im.width * im.height > 16000000 or getattr(im, "n_frames", 1) != 1:
                raise ValueError("Use one still image up to 16 megapixels.")
            rgba = ImageOps.exif_transpose(im).convert("RGBA")
            return Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB")
    except (OSError, Image.DecompressionBombError, SyntaxError) as exc:
        raise ValueError("Use a readable JPEG, PNG, WebP or PDF.") from exc


def encoded(im):
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=94)
    return base64.b64encode(buf.getvalue()).decode()


def preview(im, words=()):
    im.thumbnail((2200, 2200))
    return dict(image=encoded(im), width=im.width, height=im.height, words=words)


def _poppler(*args):
    # prlimit applies before exec, without preexec_fn inside the threaded server.
    return subprocess.run(["prlimit", "--as=805306368", "--cpu=12", "--fsize=25165824",
                           "--", *args], timeout=40, check=True, stderr=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"}).stdout


def pages(value):
    raw = decode(value)
    if not raw.startswith(b"%PDF-"):
        return [preview(image(raw))]
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "input.pdf"
        path.write_bytes(raw)
        try:
            info = _poppler("pdfinfo", path)
            count = int(re.search(rb"(?m)^Pages:\s+(\d+)", info)[1])
            if not 1 <= count <= MAX_PAGES or re.search(rb"Encrypted:\s+yes", info):
                raise ValueError("Use an unlocked PDF of 1–6 pages.")
            _poppler("pdftoppm", "-l", str(count), "-scale-to", "1800", "-png", path, path)
            output = []
            for number in range(1, count+1):
                im = image(Path(f"{path}-{number}.png").read_bytes())
                words = []
                try:
                    target = path.with_suffix(".xml")
                    _poppler("pdftotext", "-f", str(number), "-l", str(number), "-bbox", path, target)
                    if target.stat().st_size < 1000000:
                        page = ElementTree.parse(target).find(".//{*}page")
                        for word in page.findall(".//{*}word")[:1000]:
                            box = [float(word.get(k))/float(page.get(d)) for k,d in
                                   zip(("xMin","yMin","xMax","yMax"), ("width","height")*2)]
                            if all(0 <= v <= 1 for v in box):
                                words.append([*box, (word.text or "")[:100]])
                except (subprocess.SubprocessError, ElementTree.ParseError, AttributeError,
                        ValueError, TypeError, ZeroDivisionError):
                    words = []
                output.append(preview(im, words))
            return output
        except FileNotFoundError as exc:
            raise RuntimeError("PDF support needs Linux Poppler and prlimit. Try a page image.") from exc
        except (subprocess.SubprocessError, OSError, TypeError) as exc:
            raise ValueError("PDF unreadable or over the processing limit. Try page images.") from exc


def bands(counts, minimum, gap):
    result = []
    for i, n in enumerate(counts):
        if n < minimum:
            continue
        if result and i - result[-1][1] <= gap:
            result[-1][1] = i+1
        else:
            result.append([i, i+1])
    return result


def ink_mask(im):
    import numpy as np
    gray=np.asarray(im.convert("L"))
    ink=gray<min(185,np.percentile(gray,85)*.74)
    h,w=ink.shape
    # Suppress ruling lines and outer frames only in the detection mask.
    vertical=ink.mean(axis=0)>.76
    horizontal=ink.mean(axis=1)>.76
    ink[:,vertical]=False
    ink[horizontal,:]=False
    return ink


def lines(im):
    ink=ink_mask(im)
    h,w=ink.shape
    if not .0004<ink.mean()<.42:
        return []
    result=[]
    for top,bottom in bands(ink.sum(1),max(2,w//600),max(2,h//350)):
        height=bottom-top
        if height<max(5,h//400):
            continue
        # Separate horizontally distant entries at the same baseline.
        for left,right in bands(ink[top:bottom].sum(0),1,max(2*height,w//25)):
            if right-left<max(8,height*.45):
                continue
            pad=max(2,height//6)
            x,y=max(0,left-pad),max(0,top-pad)
            result.append(dict(x=x,y=y,w=min(w,right+pad)-x,h=min(h,bottom+pad)-y))
    return result


def word_crops(im):
    """Associate consecutive word crops within one selected line only."""
    ink=ink_mask(im)
    w,h=im.size
    rows=bands(ink.sum(1),max(2,w//600),max(2,h//30))
    if not rows or ink.mean()>.42:
        return []
    significant=[(a,b) for a,b in rows if b-a>=max(4,h//9)]
    if len(significant)>1 and significant[-1][0]-significant[0][1]>h*.12:
        raise ValueError("Multiple lines detected. Select one medicine line.")
    height=rows[-1][1]-rows[0][0]
    spans=bands(ink.sum(0),1,max(2,int(height*.32)))
    if not spans or len(spans)>16 or any(b-c>2*height for (_,c),(b,_) in zip(spans,spans[1:])):
        raise ValueError("Select a shorter, single-column medicine line.")
    if len(spans)==1:
        return [im]
    return [im.crop((max(0,x-2),0,min(w,r+2),h)) for x,r in spans]


def locate(pipeline,value):
    from PIL import ImageStat
    im=image(decode(value))
    found=pipeline.detect(value)
    regions=found["regions"] or lines(im)
    quality=[]
    if ImageStat.Stat(im.convert("L")).stddev[0]<12:
        quality.append("Low contrast or blank image. Retake in even light.")
    if min(im.size)<80:
        quality.append("Low resolution. Move closer and keep the camera steady.")
    return dict(mode="detector" if found["regions"] else "line proposals",regions=regions[:100],
                truncated=bool(found.get("truncated") or len(regions)>100),quality=quality)
