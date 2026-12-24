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


def encoded(im, *, lossless=False):
    buf = io.BytesIO()
    im.save(buf, format="PNG" if lossless else "JPEG", quality=94)
    return base64.b64encode(buf.getvalue()).decode()


def preview(im, words=()):
    source_width,source_height=im.size
    im.thumbnail((2200, 2200))
    return dict(image=encoded(im), width=im.width, height=im.height, words=words,
                source_width=source_width,source_height=source_height)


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


def source_ink(im):
    import numpy as np
    gray=np.asarray(im.convert("L"))
    return gray<min(185,np.percentile(gray,85)*.74)


def ink_mask(im):
    ink=source_ink(im)
    h,w=ink.shape
    # Suppress ruling lines and outer frames only in the detection mask.
    vertical=ink.mean(axis=0)>.76
    horizontal=ink.mean(axis=1)>.76
    ink[:,vertical]=False
    ink[horizontal,:]=False
    return ink


def list_regions(ink):
    """Find a repeated left-hand dash column. Require a consistent text layout."""
    import numpy as np
    h,w=ink.shape
    if w<150 or h<150 or w>h*1.4:
        return []
    markers=[]
    # Scan overlapping strips so a marker can straddle a strip boundary.
    step=max(6,w//20)
    for start in range(0,w//5,step):
        strip=ink[:,start:start+2*step]
        for top,bottom in bands(strip.sum(1),1,max(1,w//400)):
            if bottom-top>w*.024:
                continue
            xs=np.flatnonzero(strip[top:bottom].any(0))
            if not len(xs) or xs[0]==0 or xs[-1]==strip.shape[1]-1:
                continue
            length=int(xs[-1]-xs[0]+1)
            if not w*.014<=length<=w*.055 or length<2.5*(bottom-top):
                continue
            left=start+int(xs[0])
            y=(top+bottom)//2
            if any(abs(y-b)<length and abs(left-a)<length for a,b,_ in markers):
                continue
            markers.append((left,y,length))
            if len(markers)>160:
                return []
    if len(markers)<3:
        return []
    column=max(([m for m in markers if abs(m[0]-x)<w*.02] for x,_,_ in markers),key=len)
    if len(column)<3:
        return []
    median_length=np.median([m[2] for m in column])
    column=[m for m in column if .6*median_length<=m[2]<=1.45*median_length]
    if len(column)<3:
        return []
    column.sort(key=lambda m:m[1])
    spacing=np.diff([m[1] for m in column])
    scale=int(np.median([m[2] for m in column]))
    if min(spacing)<2.8*scale or max(spacing)>2.4*min(spacing):
        return []
    result=[]
    for i,(x,y,length) in enumerate(column):
        top=max(0,y-int(2.35*scale))
        bottom=min(h,y+round(2.5*scale))
        if i:
            top=max(top,(column[i-1][1]+y)//2)
        if i+1<len(column):
            bottom=min(bottom,(column[i+1][1]+y)//2)
        left=x+length+max(1,scale//3)
        # Find the form and following word near the baseline. Lower marks
        # remain visible in the row but must not become part of the name.
        band=ink[max(top,y-round(1.6*scale)):min(bottom,y+scale),left:]
        spans=bands(band.sum(0),1,max(3,round(.58*scale)))
        # A period after a short prefix can be disconnected from it.
        if len(spans)>2 and spans[1][1]-spans[1][0]<.45*scale:
            spans[0][1]=spans.pop(1)[1]
        if len(spans)<2 or spans[0][0]>4*scale or spans[1][0]-spans[0][1]>4*scale:
            return []
        if any(b-c>w*.21 for (_,c),(b,_) in zip(spans,spans[1:])):
            return []
        # Only isolate the second token when a short prefix repeats in the list.
        a,b=spans[1]
        pad=max(2,scale//4)
        region=dict(x=max(0,x-pad),y=top,w=w-max(0,x-pad),h=bottom-top)
        if spans[0][1]-spans[0][0]<=3.5*scale and 1.5*scale<=b-a<=10*scale:
            # Exclude unrelated marks above and below the writing baseline.
            clusters=bands(ink[top:bottom,left+a:left+b].sum(1),1,max(2,scale//3))
            lo,hi=min(clusters,key=lambda run:abs((run[0]+run[1])/2-(y-top)))
            t=max(0,lo-pad)
            end=min(bottom-top,hi+pad)
            region["word"]=dict(x=left+a-pad,y=top+t,w=min(w,left+b+pad)-(left+a-pad),h=end-t)
        result.append(region)
    if not all("word" in r for r in result):
        return []
    return result


def local_ink(im,threshold):
    """Estimate foreground under uneven lighting without changing the crop."""
    from PIL import ImageFilter
    import numpy as np
    gray=im.convert("L")
    background=gray.filter(ImageFilter.GaussianBlur(max(2,im.width/100)))
    return np.asarray(background,dtype=np.int16)-np.asarray(gray)>threshold


def margin_regions(im):
    """Find compact repeated markers and an aligned word column on a cropped list."""
    w,h=im.size
    if w<180 or h<w*.55:
        return []
    ink=local_ink(im,28)
    # A phone photo can shift the marker column progressively to the right.
    # Only retry with a wider search if the compact layout failed.
    return _margin_column(ink,w//10) or _margin_column(ink,w//5,drifting=True)


def _margin_column(ink, width, drifting=False):
    h,w=ink.shape
    marks=bands(ink[:,:width].sum(1),1,max(2,w//250))
    result=[]
    for top,end in marks:
        height=end-top
        if not .045*w<=height<=.17*w:
            continue
        mark=bands(ink[top:end,:w//4 if drifting else w//9].sum(0),1,w//100 if drifting else w//60)
        if not mark or mark[0][1]-mark[0][0]<.4*height:
            continue
        if drifting and (mark[0][1]-mark[0][0]>1.75*height or mark[0][0]>=width):
            return []
        # Require a distinct writing block after the marker and any prefix.
        # A stroke reaching through to a second column is unsafe to isolate.
        runs=bands(ink[top:end].sum(0),1,w//60)
        name=next(((a,b) for a,b in runs if a>.18*w and b-a>(.1 if drifting else .12)*w),None)
        if not name:
            return []
        a,b=name
        if a>.45*w or b>.8*w:
            return []
        pad=max(2,round(height*.13))
        y=max(0,top-pad)
        rh=min(h,end+pad)-y
        # A suffix can sit just beyond the first word. Preserve the complete
        # row and offer it for review before a product can be selected.
        result.append(dict(x=0,y=y,w=w,h=rh,partial_name=True,
                           word=dict(x=a-pad,y=y,w=b-a+2*pad,h=rh)))
    if len(result)<4:
        return []
    starts=[r["word"]["x"] for r in result]
    gaps=[v["y"]-u["y"] for u,v in zip(result,result[1:])]
    if max(starts)-min(starts)>.11*w or min(gaps)<w*.1 or max(gaps)>2*min(gaps):
        return []
    return result


def edge_list(im):
    """Recover a repeated dash column clipped by the edge of a phone crop."""
    w,h=im.size
    if w<300 or h<.65*w:
        return []
    ink=local_ink(im,22)
    strip=ink[:,:w//12]
    marks=[]
    for top,end in bands(strip.sum(1),1,2):
        runs=bands(strip[top:end].sum(0),1,max(1,w//180))
        if len(runs)!=1:
            continue
        left,right=runs[0]
        if (.013*w<right-left<.064*w and right-left>=2.25*(end-top)
                and right<strip.shape[1]):
            marks.append((left,right,(top+end)//2))
    if len(marks)<3 or min(x for x,_,_ in marks)>1 or max(x for x,_,_ in marks)>.035*w:
        return []
    gaps=[b[2]-a[2] for a,b in zip(marks,marks[1:])]
    if min(gaps)<.15*w or max(gaps)>2.4*min(gaps):
        return []
    rows=[]
    for _,right,y in marks:
        top,bottom=max(0,y-round(.084*w)),min(h,y+round(.032*w))
        start=right+max(2,w//180)
        runs=bands(ink[top:bottom,start:].sum(0),2,round(.023*w))
        # A short form prefix may be absent on individual rows. Never
        # resolve an exact product from this incomplete view of the line.
        name=next(((a,b) for a,b in runs[:2] if b-a>=.14*w),None)
        if not name:
            return []
        a,b=name
        if start+a>.29*w or start+b>.65*w or a<.015*w:
            return []
        extent=bands(ink[top:bottom,start+a:start+b].sum(1),1,max(2,w//120))
        if not extent:
            return []
        pad=max(2,w//110)
        lo,hi=min(extent,key=lambda span:abs((span[0]+span[1])/2+top-y))
        y0=max(0,top+lo-pad)
        y1=min(h,top+hi+pad)
        rows.append(dict(x=0,y=min(top,y0),w=w,h=max(bottom,y1)-min(top,y0),partial_name=True,
                         word=dict(x=start+a-pad,y=y0,w=b-a+2*pad,h=y1-y0)))
    return rows


def numbered_regions(im):
    """Propose first words only for repeated markers with a separate right column."""
    w,h=im.size
    if w<300:
        return []
    ink=local_ink(im,32)
    ink[:,:w//60]=False
    ink[:,-w//60:]=False
    result=[]
    rows=bands(ink.sum(1),max(4,w//128),max(2,w//250))
    for top,end in rows:
        height=end-top
        if not w*.018<=height<=w*.075:
            continue
        runs=bands(ink[top:end].sum(0),max(1,w//512),w//90)
        if len(runs)<3:
            continue
        # A narrow first digit may leave two separate runs in e.g. 11).
        if (len(runs)>=4 and runs[1][0]-runs[0][1]<.5*height and
                runs[1][1]-runs[0][0]<=1.6*height):
            runs[0][1]=runs.pop(1)[1]
        (x,r),(a,b)=runs[:2]
        if ink[top:end,x:r].any(axis=1).sum()<height*.4:
            continue
        if not (.02*w<x<.14*w and .3*height<=r-x<=2.1*height and
                .5*height<a-r<3.25*height and 2*height<b-a<w*.45):
            continue
        if not any(c>.7*w and c-d>1.8*height for (_,d),(c,_) in zip(runs[1:],runs[2:])):
            continue
        # Retain a second long token next to the first, e.g. an ingredient salt.
        # Split it again for the word recognizer rather than decoding as one word.
        c,d=runs[2]
        multiple=c-b<1.25*height and d-c>2*height and d<.68*w
        if multiple:
            b=d
        pad=max(2,height//9)
        y=max(0,top-pad)
        rh=min(h,end+pad)-y
        result.append(dict(x=x-pad,y=y,w=w-x+pad,h=rh,multiple_words=bool(multiple),
                           word=dict(x=a-pad,y=y,w=b-a+2*pad,h=rh)))
    if len(result)<3:
        return []
    # A cropped list can be wider than tall. Require a repeated margin and
    # name column, allowing room for a second digit in the item number.
    for col in ([row['x'] for row in result],[row['word']['x'] for row in result]):
        if max(col)-min(col)>.035*w:
            return []
    if any(v['y']-u['y']<2*u['h'] for u,v in zip(result,result[1:])):
        return []
    # Preserve nearby evidence separately. Never send directions or the right
    # quantity column through medicine matching.
    for i,entry in enumerate(result):
        word=entry["word"]
        h0=word["h"]
        edge=min(result[i+1]["y"] if i+1<len(result) else h,word["y"]+int(4*h0))
        evidence=[]
        for top,end in rows:
            if top>=edge:
                break
            if top<word["y"] or end>edge or end-top<.28*h0:
                continue
            same=top<word["y"]+h0
            left=word["x"]+word["w"] if same else max(0,word["x"]-h0//3)
            right=int(.73*w)
            spans=bands(ink[top:end,left:right].sum(0),max(1,w//512),max(2,w//90))
            if not spans or (not same and spans[0][0]>1.8*h0):
                continue
            pad=max(2,h0//12)
            x=max(left,left+spans[0][0]-pad)
            y=max(0,top-pad)
            evidence.append(dict(x=x,y=y,w=min(right,left+spans[-1][1]+pad)-x,
                                 h=min(h,end+pad)-y,kind="inline" if same else "below"))
            if len(evidence)==4:
                break
        entry["context"]=evidence
    return result


def lines(im, *, prefer_list=True):
    ink=ink_mask(im)
    h,w=ink.shape
    if not .0004<ink.mean()<.42:
        return []
    marked=(list_regions(ink) or numbered_regions(im) or margin_regions(im) or edge_list(im)) if prefer_list else []
    if marked:
        return marked
    result=[]
    bands_on_page=bands(ink.sum(1),max(2,w//600),max(2,h//350))
    if any(end-start>.09*h for start,end in bands_on_page):
        # A large continuous shadow can join separate writing lines.
        # Find local contrast on a separate mask and keep source pixels intact.
        local=local_ink(im,30)
        local[:,:max(1,w//80)]=False
        local[:,-max(1,w//80):]=False
        local[:,local.mean(0)>.62]=False
        local[local.mean(1)>.62,:]=False
        local_bands=bands(local.sum(1),max(3,w//135),max(2,h//350))
        if len(local_bands)>len(bands_on_page) and local.sum()>.0004*w*h:
            # Only replace a suspected shadow band that actually separates.
            # Switching the whole page can cut narrow connecting strokes.
            refined=[]
            for top,bottom in bands_on_page:
                parts=[(a,b) for a,b in local_bands if top<=a<b<=bottom]
                if bottom-top>.09*h and len(parts)>1:
                    ink[top:bottom]=local[top:bottom]
                    refined.extend(parts)
                else:
                    refined.append((top,bottom))
            bands_on_page=refined
    for top,bottom in bands_on_page:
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


def _footed_one(part):
    """Require a continuous narrow stem, a left flag and a wide baseline."""
    h,w=part.shape
    if not .32*h <= w <= .78*h:
        return False
    mid=part[h//3:3*h//4]
    stem=mid.all(0).nonzero()[0]
    if not len(stem) or len(stem)>.33*w or mid.any(0).sum()>.42*w:
        return False
    if not .28*w<=stem.mean()<=.72*w or not part.any(1).all():
        return False
    top=part[:h//3]
    return (top[:,:w//4].any() and not top[:,3*w//4:].any()
            and part[-max(1,h//5):].sum(1).max()>=.8*w)


def schedule_marks(im):
    """Recognize only clear binary digit/dash patterns as tentative timing marks."""
    if im.width < 2*im.height or im.width > 14*im.height:
        return None
    # A tall numeral in a tight crop can resemble a page rule.
    ink=source_ink(im)
    spans=bands(ink.sum(0),1,0)
    if len(spans)!=5:
        return None
    boxes=[]
    for left,right in spans:
        rows=ink[:,left:right].any(1).nonzero()[0]
        boxes.append((left,int(rows[0]),right,int(rows[-1])+1))
    digits=boxes[::2]
    height=max(b-t for _,t,_,b in digits)
    if height<10 or height<im.height*.32 or max(t for _,t,_,_ in digits)-min(t for _,t,_,_ in digits)>.32*height:
        return None
    mid=sum((t+b)/2 for _,t,_,b in digits)/3
    for l,t,r,b in boxes[1::2]:
        if r-l<max(3*(b-t),.22*height) or b-t>.24*height or abs((b+t)/2-mid)>.28*height:
            return None
    marks=[]
    for l,t,r,b in digits:
        if b-t<height*.65:
            return None
        part=ink[t:b,l:r]
        if (r-l<=.28*(b-t) and part.any(1).all()) or _footed_one(part):
            marks.append("1")
        elif .38*(b-t)<=r-l<=1.35*(b-t):
            # A zero needs ink around a clear centre on both axes.
            h,w=part.shape
            strip=part[h*2//5:h*3//5]
            centre=part[:,w*2//5:w*3//5]
            if (strip[:,w*2//5:w*3//5].any() or not strip[:,:w//3].any()
                    or not strip[:,2*w//3:].any() or not centre[:h//3].any()
                    or not centre[2*h//3:].any()):
                return None
            marks.append("0")
        else:
            return None
    return "-".join(marks)


def lacks_strokes(im):
    """Abstain on smooth backgrounds before a language decoder can guess a word."""
    from PIL import ImageChops, ImageFilter
    gray = im.convert("L")
    gray.thumbnail((1024, 384))
    residual = ImageChops.difference(gray, gray.filter(ImageFilter.GaussianBlur(1.5)))
    # Require several local intensity changes so isolated hot pixels don't count.
    return sum(residual.histogram()[6:]) < 8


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
    # Broken cursive often leaves small islands of ink. Rejoin only when
    # wider whitespace still separates groups, rather than merging a line.
    if len(spans)>=4:
        joined=bands(ink.sum(0),1,max(2,int(height*.55)))
        if len(joined)>=2 and any(b-a<height*.65 for a,b in spans):
            spans=joined
    if not spans or len(spans)>16 or any(b-c>2*height for (_,c),(b,_) in zip(spans,spans[1:])):
        raise ValueError("Select a shorter, single-column medicine line.")
    if len(spans)==1:
        return [im]
    return [im.crop((max(0,x-2),0,min(w,r+2),h)) for x,r in spans]


def locate(pipeline,value, *, all_lines=False):
    from PIL import ImageStat
    im=image(decode(value))
    found=pipeline.detect(value)
    regions=found["regions"] or (lines(im,prefer_list=False) if all_lines else lines(im))
    quality=[]
    marked=not found["regions"] and bool(regions) and isinstance(regions[0],dict) and "word" in regions[0]
    if marked:
        quality.append("List detected. Only highlighted words were read. Check the prefixes, strengths, instructions and unmarked areas manually or scan all lines.")
    if ImageStat.Stat(im.convert("L")).stddev[0]<12:
        quality.append("Low contrast or blank image. Retake in even light.")
    if min(im.size)<80:
        quality.append("Low resolution. Move closer and keep the camera steady.")
    return dict(mode="detector" if found["regions"] else "list words" if marked else "line proposals",regions=regions[:100],
                truncated=bool(found.get("truncated") or len(regions)>100),
                unprocessed=max(0,len(regions)-100) or (None if found.get("truncated") else 0),
                quality=quality)
