"""Local development probe. Logs OCR text, so use only permitted fixtures."""
import argparse
import json
from pathlib import Path
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image, ImageDraw, ImageFont
from app import Application
from prescription import pages
from rapidfuzz.distance import Levenshtein


def fixture(page):
    image = Image.new("RGB", (800,900) if page else (640,90), "white")
    pen = ImageDraw.Draw(image)
    lines = [(35,"CLINIC"), (108,"Patient: Example"), (300,"Tab. Crocin 650 mg"),
             (394,"1-0-1"), (490,"Tab. Calpol 500 mg"), (590,"Cap. Q??t"),
             (820,"Clinic hours")] if page else [(10,"Crocin 650 mg tablet")]
    font = ImageFont.truetype("DejaVuSans.ttf", 35 if page else 55)
    for y, text in lines:
        pen.text((55 if page else 10,y),text,fill="black",font=font)
    return image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir",type=Path,required=True)
    parser.add_argument("--handwriting",type=Path, help="Directory of labeled 02.png, 05.jpg and 04.png")
    parser.add_argument("--full",action="store_true")
    parser.add_argument("--layout-only",action="store_true")
    args=parser.parse_args()
    start=perf_counter()
    app=Application(model_dir=args.model_dir)
    print("Application seconds",perf_counter()-start,flush=True)

    def dispatch(path,im,**options):
        started=perf_counter()
        row=app.workspace.dispatch("/api/"+path,dict(image=pages.encoded(im,lossless=True),**options),"")
        print(path, round(perf_counter()-started,3),json.dumps({k:row[k] for k in
              ("raw_text","secondary","candidate","reason","status","product_candidate","regions","versions")
              if k in row}), flush=True)
        return row

    im=fixture(True)
    layout=dispatch("locate",im)
    if args.layout_only:
        return
    samples=[(fixture(False),"Crocin 650 mg tablet")]
    if args.handwriting:
        for filename,label in [("02.png","Dolo 650"),("05.jpg","Paracetamol"),("04.png","Tusq")]:
            with Image.open(args.handwriting/filename) as image:
                samples.append((image.convert("RGB"),label))
    for image,label in samples:
        for whole in (True,False):
            row=dispatch("read",image,name_only=whole)
            print("whole" if whole else "split",label,"character edits",
                  Levenshtein.distance(label.casefold(),row["raw_text"].casefold()),"/",len(label),flush=True)
    if args.full:
        for region in layout["regions"]:
            b=region.get("word",region)
            x,y=b["x"],b["y"]
            dispatch("read",im.crop((x,y,x+b["w"],y+b["h"])))

if __name__=="__main__":
    main()
