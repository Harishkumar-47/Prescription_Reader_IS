"""Check a private, de-identified JSON annotation manifest before training."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageOps


def audit(rows):
    owners={}
    groups={"train":[],"validation":[],"test":[],"calibration":[],"final":[]}
    fingerprints=[]
    missing=Counter()
    unknown=0
    held={s.casefold() for r in rows if r.get("held_out") for s in [r["family"],*r.get("aliases",[])]}
    for r in rows:
        split=r["split"]
        if split not in groups or r.get("consent") is not True or r.get("deidentified") is not True:
            raise ValueError("Missing consent, de-identification or split")
        if r.get("synthetic") and split!="train":
            raise ValueError("Synthetic test or validation content")
        if not r.get("page") or not r.get("prescription") or not r.get("source"):
            raise ValueError("Missing source group")
        if not r.get("unreadable") and (not r.get("text","").strip() or r.get("review")!="qualified"):
            raise ValueError("Transcription needs review")
        aliases=[r.get("family",""),r.get("text",""),*r.get("aliases",[])]
        if split=="final" and (not r.get("doctor") or r.get("inspected") or r.get("country")!="IN"):
            raise ValueError("Final requires uninspected Indian pages with doctor IDs")
        if split not in ("final","test") and any(a.casefold() in held for a in aliases):
            raise ValueError("Held-out family leakage")
        path=Path(r["image"])
        with Image.open(path) as im:
            rgba=ImageOps.exif_transpose(im).convert("RGBA")
            rgb=Image.alpha_composite(Image.new("RGBA",rgba.size,"white"),rgba).convert("RGB")
            thumb=rgb.convert("L").resize((9,8))
            digest=hashlib.sha256(str(rgb.size).encode()+rgb.tobytes()).hexdigest()
            fp=0
            for y in range(8):
                for x in range(8):
                    fp=(fp<<1)|int(thumb.getpixel((x,y))>thumb.getpixel((x+1,y)))
        keys={"bytes":hashlib.sha256(path.read_bytes()).hexdigest(),"pixels":digest}
        if r.get("sha256",keys["bytes"])!=keys["bytes"] or r.get("pixel_sha256",digest)!=digest:
            raise ValueError("Changed annotation file")
        for key in ("patient","prescription","page","doctor","clinic","original","source_id","parent_page"):
            if r.get(key):
                keys[key]=r[key]
            else:
                missing[key]+=1
        for key,v in keys.items():
            if owners.setdefault((key,v),split)!=split:
                raise ValueError("Cross-split "+key)
        if any(other!=split and (fp^previous).bit_count()<=4 for previous,other in fingerprints):
            raise ValueError("Possible near duplicate. Review and group together.")
        fingerprints.append((fp,split))
        if split in ("calibration","final"):
            groups[split].append(dict(r,locked=True,sha256=keys["bytes"],pixel_sha256=digest))
            continue
        if r.get("unreadable"):
            unknown+=1
        else:
            groups[split].append(dict(r,sha256=keys["bytes"],pixel_sha256=digest))
    return groups,dict(missing=dict(missing),unreadable=unknown,counts={k:len(v) for k,v in groups.items()})


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("manifest",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    groups,report=audit(json.loads(args.manifest.read_text()))
    for split in ("calibration","final"):
        held=groups.pop(split)
        if held:
            raw=json.dumps(held,sort_keys=True,indent=2).encode()
            with args.output.with_suffix("."+split+".json").open("xb") as f:
                f.write(raw)
            report[split+"_sha256"]=hashlib.sha256(raw).hexdigest()
    with args.output.open("x") as stream:
        json.dump(groups,stream,indent=2)
    print(json.dumps(report,indent=2))
