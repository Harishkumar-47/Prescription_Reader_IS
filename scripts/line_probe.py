"""Offline development benchmark. Use one reviewed line per file, never a full page."""
import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from prescription import pages
from prescription.recognizer import Recognizer
from scripts.evaluate import metrics, normalized


def load_lines(manifest):
    rows=json.loads(manifest.read_text(encoding="utf8"))
    if not isinstance(rows,list) or not rows:
        raise ValueError("Supply a nonempty JSON list of reviewed development lines.")
    seen=set()
    for row in rows:
        if (row.get("split")!="development" or row.get("reviewed") is not True
                or row.get("authorized") is not True or row.get("deidentified") is not True
                or not isinstance(row.get("text"),str) or not row["text"].strip()
                or len(row["text"].splitlines())!=1):
            raise ValueError("Expected authorized, de-identified, reviewed development lines.")
        file=manifest.parent/row["image"]
        if file.stat().st_size>pages.LIMIT:
            raise ValueError("Image exceeds 8 MiB.")
        raw=file.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=row["sha256"]:
            raise ValueError("Image changed.")
        im=pages.image(raw)
        digest=hashlib.sha256(str(im.size).encode()+im.tobytes()).hexdigest()
        if digest in seen:
            raise ValueError("Duplicate development image.")
        seen.add(digest)
        yield im,row["text"]


def numeric(text):
    return re.findall(r"\d+(?:[.,]\d+)?|(?<![a-z])(?:mcg|µg|μg|mg|ml|iu|g)\b",normalized(text))


def probe(manifest,unit,predict):
    readings=[]
    failed=truncated=0
    start=time.monotonic()
    for im,target in load_lines(manifest):
        try:
            chips=[im] if unit=="line" else pages.word_crops(im)
        except ValueError:
            chips=[]
        if not chips or pages.lacks_strokes(im):
            failed+=1
            result=""
        else:
            decoded=[predict(chip) for chip in chips]
            truncated+=any(capped for _,capped in decoded)
            result=" ".join(text for text,_ in decoded)
        readings.append(dict(reference=target,prediction=result))
    # Include failed segmentation in all line denominators. No private text in stdout.
    return dict(metrics(readings),seconds=round(time.monotonic()-start,2),segmentation_failures=failed,
                truncated_lines=truncated,numeric_or_unit_mismatches=sum(
                    numeric(r["reference"])!=numeric(r["prediction"]) for r in readings))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest",type=Path)
    parser.add_argument("checkpoint",type=Path)
    parser.add_argument("--unit",choices=["word","line"],required=True)
    parser.add_argument("--beams",type=int,choices=[1,2,3,4],default=1)
    parser.add_argument("--tokens",type=int,choices=[32,64,96],default=32)
    args=parser.parse_args()
    import torch
    reader=Recognizer(args.checkpoint)
    reader.load()
    @torch.inference_mode()
    def predict(chip):
        pixels=reader.processor(images=chip,return_tensors="pt").pixel_values.to(reader.device)
        seq=reader.model.generate(pixels,max_new_tokens=args.tokens,num_beams=args.beams,do_sample=False)[0]
        end=reader.model.generation_config.eos_token_id
        ends=[end] if isinstance(end,int) else end or []
        capped=len(seq)>=args.tokens+1 and not set(ends).intersection(seq.tolist()[1:])
        return reader.processor.batch_decode(seq[None,:],skip_special_tokens=True)[0].strip(),capped

    digest=hashlib.sha256(args.manifest.read_bytes()).hexdigest()
    result=probe(args.manifest,args.unit,predict)
    if digest!=hashlib.sha256(args.manifest.read_bytes()).hexdigest():
        raise ValueError("Manifest changed.")
    print(json.dumps(dict(result,weights=reader.digest,manifest=digest,unit=args.unit,
                          beams=args.beams,tokens=args.tokens,device=str(reader.device)),indent=2))


if __name__=="__main__":
    main()
