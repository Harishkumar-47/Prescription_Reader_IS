"""Score layout on generated, non-clinical photo fixtures. Writes no patient data."""
import argparse
import json
import os
import sys
from unittest.mock import patch
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from prescription import pages, photo
from prescription.detector import OptionalDetector
from scripts.page_metrics import overlap, pair, rate


def fixtures():
    lines = ("Photograph geometry", "Fixture line example", "Next line of writing",
             "Separate text here", "Last sample text")
    rectangle = [(0,0),(590,0),(590,740),(0,740)]
    cases = {
        "flat": ([(105,84),(695,84),(695,824),(105,824)],0,False),
        "angled": ([(185,45),(733,160),(617,839),(61,741)],0,False),
        "trapezoid": ([(210,66),(694,29),(747,813),(68,855)],0,False),
        "shadow": ([(167,95),(706,65),(745,782),(100,839)],84,False),
        "rotation": ([(40,65),(629,12),(696,747),(108,801)],0,False),
        "ruled": ([(144,82),(720,138),(663,836),(103,778)],45,True),
    }
    cases["cropped-scan-tilt"]=([(45,66),(634,24),(686,762),(97,804)],0,False)
    for name,(quad,shade,ruled) in cases.items():
        sheet=Image.new("RGB",(590,740),(244,242,236))
        draw=ImageDraw.Draw(sheet)
        boxes=[]
        for i,text in enumerate(lines):
            xy=(78+(i%2)*31,94+i*116)
            x,y,right,bottom=draw.textbbox(xy,text,font_size=32)
            boxes.append([x-4,y-4,right-x+8,bottom-y+8])
            if ruled:
                draw.line((30,bottom+15,558,bottom+15),fill=(145,155,160),width=2)
            draw.text(xy,text,fill=(40,38,36),font_size=32)
        data=np.asarray(sheet).astype(float)
        shade_profile=np.exp(-((np.arange(sheet.width)-sheet.width*.64)/(sheet.width*.21))**2)
        data*=1-shade*shade_profile[None,:,None]/255
        sheet=Image.fromarray(data.astype(np.uint8))
        transform=photo.projection(rectangle,quad)
        im=sheet.transform((810,905),Image.Transform.PERSPECTIVE,
                           np.linalg.inv(transform).ravel()[:8]/np.linalg.inv(transform)[2,2],
                           resample=Image.Resampling.BICUBIC,
                           fillcolor=(244,242,236) if name=="cropped-scan-tilt" else (43,46,52))
        yield name,im,[{"box":photo.mapped_box(box,transform)} for box in boxes]


def benchmark(output=None, detector=None):
    reports={}
    before=dict(RX_RECTIFY="0",RX_ILLUMINATION="0",RX_DESKEW="0",RX_LOCAL_LINES="0")
    for stage,settings in (("before",before),("after",{})):
        detail=[]
        for name,original,truth in fixtures():
            with patch.dict(os.environ,settings):
                page=pages.pages(pages.encoded(original,lossless=True))[0]
            im=pages.image(pages.decode(page["image"]))
            if detector:
                detection=detector.detect(page["image"])
                if detection.get("backend")!="doctr":
                    raise RuntimeError("Generic detector failed. Refusing to score layout fallback as DBNet.")
                result=detection["regions"]
            else:
                with patch.dict(os.environ,settings):
                    result=pages.lines(im,prefer_list=False)
            matrix=page.get("preview_to_original")
            boxes=[[r[k] for k in ("x","y","w","h")] for r in result]
            predictions=[{"box":photo.mapped_box(box,matrix) if matrix else box} for box in boxes]
            pairs=pair(truth,predictions)
            scores=[overlap(t["box"],p["box"]) if p else 0 for t,p in pairs if t]
            detail.append(dict(fixture=name,matches=sum(iou>=.5 for iou in scores),truth=len(scores),
                               proposals=len(boxes),iou_sum=sum(scores),rectified=bool(matrix)))
            if output and name=="shadow":
                draw=ImageDraw.Draw(im)
                for x,y,w,h in boxes:
                    draw.rectangle((x,y,x+w,y+h),outline="#00806b",width=3)
                im.save(output/f"{stage}.png")
        total=sum(row["truth"] for row in detail)
        reports[stage]=dict(recall=rate(sum(row["matches"] for row in detail),total),
                            mean_iou=sum(row["iou_sum"] for row in detail)/total,
                            proposals=sum(row["proposals"] for row in detail),fixtures=detail)
    return reports


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images",type=Path,help="Write generated examples with detected boxes")
    parser.add_argument("--generic",action="store_true",help="Evaluate the optional generic backend")
    args=parser.parse_args()
    if args.images:
        args.images.mkdir(parents=True,exist_ok=True)
    detector=OptionalDetector(Path("/nonexistent/photo-benchmark.pt")) if args.generic else None
    if detector and detector.state()["mode"]=="manual":
        parser.error("Install the optional generic detector before benchmarking it")
    print(json.dumps(benchmark(args.images,detector),indent=2))
