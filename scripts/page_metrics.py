"""Offline, one-to-one scoring of locked line boxes, decisions and literal fields."""
import argparse
from collections import defaultdict
import json
import math
import random
import re
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.evaluate import metrics

FIELDS=("ingredients","strength","form","release","product_id","dose","frequency","duration","route","weekdays","quantity","meal_instruction")
GROUPS=("vocabulary","writer","clinic","country","style","quality","source","script","catalog_coverage")
GATES=dict(precision_lower=.95, coverage=.5, item_recall=.65, minimum_truth=200)


def rate(n,d):
    result=dict(n=n,d=d,value=None,wilson95=None)
    if d:
        p=n/d
        k=1.96**2/d
        half=math.sqrt(k*p*(1-p)+k*k/4)/(1+k)
        center=(p+k/2)/(1+k)
        result.update(value=p,wilson95=[max(0,center-half),min(1,center+half)])
    return result


def overlap(a,b):
    x,y,w,h=a
    l,t,u,v=b
    if min(w,h,u,v)<=0 or not all(math.isfinite(i) for i in a+b):
        raise ValueError("Invalid box")
    area=max(0,min(x+w,l+u)-max(x,l))*max(0,min(y+h,t+v)-max(y,t))
    return area/(w*h+u*v-area)


def pair(truth,pred):
    scores=sorted(((overlap(t["box"],p["box"]),i,j) for i,t in enumerate(truth)
                   for j,p in enumerate(pred)),reverse=True)
    assigned={}
    for score,i,j in scores:
        if score>=.5 and i not in assigned and j not in assigned.values():
            assigned[i]=j
    return [(t,pred[assigned[i]] if i in assigned else {}) for i,t in enumerate(truth)]+[
        ({},p) for j,p in enumerate(pred) if j not in assigned.values()]


def correct(t,p):
    return bool(t.get("product_id") and p.get("accepted") is True and
                p.get("product_id")==t["product_id"] and
                all(p.get(k)==t[k] for k in FIELDS[:4] if t.get(k) is not None))


DECISION="exact-structured-v1"


def eligible(prediction):
    """Fixed rule tested on calibration only. No user selection or fuzzy score."""
    return bool(prediction.get("product_id") and prediction.get("status")=="candidate identified"
                and prediction.get("options")==[prediction["product_id"]]
                and prediction.get("strength") and prediction.get("form")
                and not prediction.get("error"))


def clustered(pages):
    writers=defaultdict(list)
    for page in pages:
        if not page.get("doctor"):
            return None
        writers[page["doctor"]].extend(pair(page["truth"],page["predictions"]))
    if len(writers)<5:
        return None
    counts=[(sum(correct(t,p) for t,p in group),sum(bool(t.get("product_id")) for t,p in group))
            for group in writers.values()]
    rng=random.Random(42)
    estimates=[]
    for _ in range(1000):
        samples=rng.choices(counts,k=len(counts))
        denominator=sum(d for n,d in samples)
        if denominator:
            estimates.append(sum(n for n,d in samples)/denominator)
    estimates.sort()
    return [estimates[int(q*(len(estimates)-1))] for q in (.025,.975)] if estimates else None


def score(groups):
    rows=[r for g in groups for r in g]
    total=sum(bool(t) for t,p in rows)
    decisions=sum(bool(p) for t,p in rows)
    accepted=sum(p.get("accepted") is True for t,p in rows)
    good=sum(correct(t,p) for t,p in rows)
    labeled=sum(bool(t.get("product_id")) for t,p in rows)
    readings=[dict(reference=t["text"],prediction=p.get("raw_text","")) for t,p in rows if t.get("text") and p]
    matched=sum(bool(t and p) for t,p in rows)
    report=dict(raw_detected=metrics(readings),detection_recall=rate(matched,total),
                missed=total-matched,extra=decisions-matched,accepted_precision=rate(good,accepted),
                acceptance_coverage=rate(accepted,decisions),abstention=rate(decisions-accepted,decisions),
                wrong_or_unsupported=accepted-good,item_recall=rate(good,labeled),
                unknown_truth=total-labeled,
                entire_page=rate(sum(all(correct(t,p) and all(t[k]==p.get(k) for k in FIELDS if k in t)
                                         for t,p in g) for g in groups),len(groups)))
    labeled_rows=[(t,p) for t,p in rows if t.get("product_id")]
    report["top1"]=rate(sum(t["product_id"]==p.get("product_id") for t,p in labeled_rows),labeled)
    report["top3"]=rate(sum(t["product_id"] in p.get("options",[])[:3] for t,p in labeled_rows),labeled)
    names=[(t,p) for t,p in rows if t.get("name")]
    def names_for(prediction):
        return [p["name"].casefold() for p in prediction.get("candidates",[])][:3] or (
            [prediction["candidate"].casefold()] if prediction.get("candidate") else [])
    report["name_top1"]=rate(sum(t["name"].casefold() in names_for(p)[:1] for t,p in names),len(names))
    report["name_top3"]=rate(sum(t["name"].casefold() in names_for(p) for t,p in names),len(names))
    report["candidate_coverage"]=rate(sum(bool(p.get("candidate")) for t,p in rows),decisions)
    report["false_extractions"]={k:sum(t.get(k) is None and bool(p.get(k)) for t,p in rows if k in t)
                                 for k in FIELDS[1:]}
    report["unreadable_truth"]=sum(bool(t.get("unreadable")) for t,p in rows)
    report["out_of_catalog_suggestions"]=sum(t.get("in_catalog") is False and bool(p.get("candidate")) for t,p in rows)
    for key,pattern in [("digits",r"\d+(?:\.\d+)?"),("units",r"mg|mcg|ml|g|%")]:
        selected=[(t,p) for t,p in rows if t.get("strength")]
        report[key+"_errors"]=rate(sum(re.findall(pattern,t["strength"].lower())!=re.findall(pattern,(p.get("strength") or "").lower()) for t,p in selected),len(selected))
    report["fields"]={}
    for k in FIELDS:
        known=[(t,p) for t,p in rows if t.get(k) is not None]
        report["fields"][k]=rate(sum(t[k]==p.get(k) for t,p in known),len(known))
    report["wrong_accepted_fields"]={k:sum(p.get("accepted") is True and p.get(k)!=t[k]
                                          for t,p in rows if t.get(k) is not None) for k in FIELDS[:4]}
    report["gate"]=bool(labeled>=GATES["minimum_truth"] and accepted and
                        report["accepted_precision"]["wilson95"][0]>=GATES["precision_lower"] and
                        accepted/decisions>=GATES["coverage"] and good/labeled>=GATES["item_recall"])
    return report


def evaluate(data):
    groups=defaultdict(list)
    ids=set()
    for page in data:
        if page["id"] in ids or page.get("synthetic"):
            raise ValueError("Expected unique real pages")
        ids.add(page["id"])
        pairs=pair(page["truth"],page["predictions"])
        if page.get("error") or page.get("truncated"):
            pairs.append(({},{}))
        for key in GROUPS:
            groups[key+"="+str(page.get(key,"unknown"))].append(pairs)
    times=sorted(p["seconds"] for p in data if "seconds" in p)
    return {"gates":GATES,"decision":DECISION,"intake":len(data),
            "failed":sum(bool(p.get("error")) for p in data),
            "truncated_pages":sum(bool(p.get("truncated")) for p in data),
            "known_unprocessed":sum(p.get("unprocessed") or 0 for p in data),
            "latency_seconds":{str(q):times[math.ceil(q*len(times))-1] for q in (.5,.95)} if times else None,
            "peak_kib":max((p.get("peak_kib",0) for p in data),default=0),
            "doctor_clustered_recall95":clustered(data),
            "groups":{k:score(v) for k,v in groups.items()}}


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("pages",type=Path)
    print(json.dumps(evaluate(json.loads(parser.parse_args().pages.read_text())),indent=2))
