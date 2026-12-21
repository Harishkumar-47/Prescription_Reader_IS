"""Private, seeded intake through the same endpoints as the reader."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import random
import resource
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import Application
from prescription.pages import decode, encoded, image, LIMIT
from prescription.photo import enabled
from scripts.page_metrics import evaluate, eligible, DECISION


def sample(directory,seed,count):
    files=sorted(p for p in directory.rglob("*") if p.is_file() and not p.is_symlink()
                 and p.suffix.lower() in {".jpg",".jpeg",".png",".webp",".pdf"})
    if not files or count<=0:
        raise ValueError("Provide supported files and a positive sample size.")
    return [dict(id=f"development-{i}",image=str(path),seed=seed,inspected=True)
            for i,path in enumerate(random.Random(seed).sample(files,min(count,len(files))))]


def verify_final(data, manifest_bytes, expected, policy):
    if not expected and not any(p.get("split")=="final" for p in data):
        return
    if not expected or hashlib.sha256(manifest_bytes).hexdigest()!=expected:
        raise ValueError("Provide the previously locked --final-sha256")
    if not policy or policy.get("pipeline")!=pipeline_hash() or policy.get("decision")!=DECISION:
        raise ValueError("Require the frozen calibration policy for this code")
    doctors=set(policy.get("doctors", []))
    if not doctors:
        raise ValueError("Missing calibration doctor groups")
    for page in data:
        if (page.get("split")!="final" or not page.get("locked") or not page.get("doctor")
                or page["doctor"] in doctors or page.get("country")!="IN" or page.get("synthetic")
                or page.get("inspected") or "truth" not in page or not page.get("sha256")):
            raise ValueError("Invalid final page or shared calibration doctor")
        if hashlib.sha256(Path(page["image"]).read_bytes()).hexdigest()!=page["sha256"]:
            raise ValueError("Final page changed")


def policy_for(app,policy):
    from prescription.catalog import snapshot
    loaded=app.workspace.readiness()
    return bool(policy and policy.get("decision")==DECISION and policy.get("eligible") is True
                and policy.get("catalog")==snapshot(app.store)
                and policy.get("weights")==[slot["sha256"] for slot in loaded.values()]
                and policy.get("pipeline")==pipeline_hash() and all(slot["sha256"] for slot in loaded.values()))


def pipeline_hash():
    base=Path(__file__).resolve().parents[1]
    h=hashlib.sha256()
    options={name:enabled(name,default) for name,default in
             (("RECTIFY",True),("ILLUMINATION",False),("DESKEW",False),("LOCAL_LINES",True),("CROP_CLEANUP",False))}
    h.update(json.dumps(options,sort_keys=True).encode())
    for path in sorted((base/"prescription").glob("*.py"))+[base/"app.py",Path(__file__),base/"scripts/page_metrics.py"]:
        h.update(path.read_bytes())
    return h.hexdigest()


def analyze(app,data,policy=None, *, alternatives=False):
    report=[]
    dispatch=app.workspace.dispatch
    pipeline=pipeline_hash()
    for page in data:
        start=time.perf_counter()
        try:
            path=Path(page["image"])
            if path.stat().st_size>LIMIT:
                raise ValueError("File exceeds limit")
            raw=path.read_bytes()
            digest=hashlib.sha256(raw).hexdigest()
            if page.get("sha256",digest)!=digest:
                raise ValueError("File changed")
            previews=dispatch("/api/pages",{"image":base64.b64encode(raw).decode()},"")["pages"]
            if len(previews)>1 and "truth" in page:
                raise ValueError("Supply one oriented image per labeled page")
        except (ValueError,OSError,RuntimeError) as exc:
            report.append(dict(page,predictions=[],error=type(exc).__name__,seconds=time.perf_counter()-start))
            continue
        for number,preview in enumerate(previews,1):
            entry=dict(page,sha256=digest,predictions=[],decision=DECISION,pipeline=pipeline)
            entry.setdefault("id",digest[:16])
            if len(previews)>1:
                entry["id"]+=f"-{number}"
            try:
                im=image(decode(preview["image"]))
                transform=preview.get("preview_to_original")
                source=im if transform or raw.startswith(b"%PDF-") else image(raw)
                if transform:
                    from prescription.photo import mapped_box
                    entry["preview_to_original"]=transform
                    entry["context_coordinate_space"]="normalized_preview"
                if "truth" in page and not raw.startswith(b"%PDF-") and max(image(raw).size if transform else source.size)>2200:
                    raise ValueError("Supply truth in oriented preview coordinates")
                regions=dispatch("/api/locate",dict(image=preview["image"]),"")
                entry.update(detector=regions["mode"],truncated=regions["truncated"],
                             unprocessed=regions.get("unprocessed"),quality_flags=regions["quality"])
                sx,sy=source.width/im.width,source.height/im.height

                def crop(box):
                    x,y,w,h=(box[k] for k in ("x","y","w","h"))
                    chip=source.crop((round(x*sx),round(y*sy),round((x+w)*sx),round((y+h)*sy)))
                    encoded_png=encoded(chip,lossless=True)
                    return encoded_png if len(encoded_png)<=11184810 else encoded(chip)
                for box in regions["regions"]:
                    x,y,w,h=(box[k] for k in ("x","y","w","h"))
                    evidence=[x,y,w,h]
                    prediction=dict(box=mapped_box(evidence,transform) if transform else evidence,accepted=False)
                    if "word" in box:
                        x,y,w,h=(box["word"][k] for k in ("x","y","w","h"))
                        prediction["word_box"]=mapped_box([x,y,w,h],transform) if transform else [x,y,w,h]
                    entry["predictions"].append(prediction)
                    try:
                        chip=crop(dict(x=x,y=y,w=w,h=h))
                        context=[crop(c) for c in box.get("context",[])]
                        result=dispatch("/api/read",dict(image=chip,context=context,alternatives=alternatives,name_only="word" in box and not box.get("multiple_words",False)),"")
                    except (ValueError,RuntimeError) as exc:
                        prediction.update(error=type(exc).__name__,raw_text="")
                        continue
                    fields={k:v[0] for k,v in result["fields"].items() if len(v)==1}
                    product=(result["product"] or {}).get("identity",{})
                    prediction.update(fields,field_spans=result.get("field_spans",[]),
                                      hypotheses=result.get("ocr_hypotheses",[]),
                                      candidates=result.get("candidates",[]),
                                      item_id=f'{entry["id"]}-{len(entry["predictions"])}',
                                      context_readings=result.get("context_readings",[]),context_boxes=box.get("context",[]),raw_text=result["raw_text"],suggestion=result.get("suggestion"),product_id=product.get("id"),
                                      ingredients=product.get("composition"),candidate=result["candidate"],
                                      options=[o["id"] for o in result["options"]],status=result["status"],
                                      secondary=result.get("secondary"))
                    prediction["accepted"]=eligible(prediction) and policy_for(app,policy)
                    entry["versions"]=result["versions"]
            except (ValueError,RuntimeError) as exc:
                entry["error"]=type(exc).__name__
            entry.update(seconds=time.perf_counter()-start,peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
            report.append(entry)
            start=time.perf_counter()
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("manifest",type=Path,help="Reviewed JSON or authorized development folder")
    parser.add_argument("model",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--verify",type=Path)
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--count",type=int,default=10)
    parser.add_argument("--alternatives",action="store_true")
    parser.add_argument("--policy",type=Path)
    parser.add_argument("--final-sha256")
    args=parser.parse_args()
    os.environ.setdefault("OMP_NUM_THREADS","2")
    app=Application(model_dir=args.model,verify_model_dir=args.verify)
    if not app.model_available:
        parser.error("Missing model")
    raw=b"" if args.manifest.is_dir() else args.manifest.read_bytes()
    data=sample(args.manifest,args.seed,args.count) if args.manifest.is_dir() else json.loads(raw)
    if not data or len({p["id"] for p in data})!=len(data):
        parser.error("Require unique page IDs")
    policy=json.loads(args.policy.read_text()) if args.policy else None
    verify_final(data,raw,args.final_sha256,policy)
    report=analyze(app,data,policy,alternatives=args.alternatives)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open("x") as stream:
        json.dump(report,stream,indent=2)
    if all("truth" in p for p in data):
        print(json.dumps(evaluate(report),indent=2))
    else:
        print("Intake only, no reviewed accuracy.",len(report),"pages or failed inputs")
