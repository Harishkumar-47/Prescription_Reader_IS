"""Validate the fixed decision on private calibration output, never tune on final pages."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.run_pages import pipeline_hash
from scripts.page_metrics import evaluate, eligible, DECISION


def calibrate(pages):
    if not pages or any(p.get("split")!="calibration" or p.get("synthetic") or not p.get("doctor")
                        or "truth" not in p or p.get("error") or p.get("truncated") for p in pages):
        raise ValueError("Require complete real calibration data and doctor groups")
    snapshots=set()
    for page in pages:
        version=page.get("versions")
        if version:
            snapshots.add((version["catalog"],tuple(v["sha256"] for v in version["models"].values())))
        for prediction in page["predictions"]:
            prediction["accepted"]=eligible(prediction)
    if len(snapshots)!=1:
        raise ValueError("Require one calibration model and catalog")
    catalog,weights=snapshots.pop()
    report=evaluate(pages)
    groups=["vocabulary="+key for key in ("familiar","held_out")]
    passed=all(report["groups"].get(g,{}).get("gate") for g in groups)
    pipeline=pipeline_hash()
    reproducible=all(p.get("pipeline")==pipeline for p in pages)
    return dict(doctors=sorted({p["doctor"] for p in pages}),eligible=bool(passed and reproducible and weights and all(weights)),pipeline=pipeline,
                decision=DECISION,weights=weights,catalog=catalog,report=report)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("calibration",type=Path)
    parser.add_argument("policy",type=Path)
    args=parser.parse_args()
    raw=args.calibration.read_bytes()
    result=calibrate(json.loads(raw))
    result["input_sha256"]=hashlib.sha256(raw).hexdigest()
    with args.policy.open("x") as stream:
        json.dump(result,stream,indent=2)
    print("Research eligibility:",result["eligible"])
