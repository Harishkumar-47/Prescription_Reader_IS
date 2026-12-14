"""Run the installed offline pipeline on authorized pages. Output is private."""
import argparse
import json
import os
from pathlib import Path
import resource
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from prescription.pages import image, encoded, locate
from app import Application


def analyze(app, data):
    report=[]
    for page in data:
        im=image(Path(page["image"]).read_bytes())
        if max(im.size)>2200:
            raise ValueError("Provide oriented preview-coordinate images up to 2200 pixels")
        start=time.perf_counter()
        regions=locate(app.pipeline,encoded(im))
        predictions=[]
        for box in regions["regions"]:
            x,y,w,h=(box[k] for k in ("x","y","w","h"))
            result=app.workspace.read(encoded(im.crop((x,y,x+w,y+h))),"")
            fields={k:v[0] for k,v in result["fields"].items() if len(v)==1}
            product=(result["product"] or {}).get("identity",{})
            predictions.append(dict(box=[x,y,w,h],raw_text=result["raw_text"],product_id=product.get("id"),
                                    ingredients=product.get("composition"),candidate=result["candidate"],
                                    accepted=False,**fields))
        report.append(dict(page,predictions=predictions,detector=regions["mode"],
                           seconds=time.perf_counter()-start,peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                           versions=app.workspace.versions))
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("manifest",type=Path)
    parser.add_argument("model",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--verify",type=Path)
    args=parser.parse_args()
    os.environ.setdefault("OMP_NUM_THREADS","2")
    app=Application(model_dir=args.model,verify_model_dir=args.verify)
    data=json.loads(args.manifest.read_text())
    report=analyze(app,data)
    with args.output.open("x") as f:
        json.dump(report,f,indent=2)
