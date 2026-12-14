"""Offline, one-to-one scoring of locked line boxes, decisions and literal fields."""
import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.evaluate import metrics

FIELDS=("ingredients","strength","form","release","product_id","dose","frequency","duration","route")
GROUPS=("vocabulary","writer","clinic","country","style","quality","source")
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
                entire_page=rate(sum(all(correct(t,p) and all(t[k]==p.get(k) for k in FIELDS if t.get(k) is not None)
                                         for t,p in g) for g in groups),len(groups)))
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
        for key in GROUPS:
            groups[key+"="+str(page.get(key,"unknown"))].append(pairs)
    return {"gates":GATES,"groups":{k:score(v) for k,v in groups.items()}}


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("pages",type=Path)
    print(json.dumps(evaluate(json.loads(parser.parse_args().pages.read_text())),indent=2))
