"""Fresh process CPU/GPU reload and latency smoke. Never publish images or OCR."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import platform
import resource
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from prescription.recognizer import Recognizer
from scripts.evaluate import metrics


def file_digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def run(model, samples):
    reader = Recognizer(model)
    timings,rows=[],[]
    for path,label in [samples[0],*samples]:
        data=base64.b64encode(path.read_bytes()).decode()
        start=time.perf_counter()
        raw,_=reader.predict(data)
        timings.append(round(time.perf_counter()-start,3))
        if len(timings)>1:
            rows.append({"reference":label,"prediction":raw})
    files={p.name:file_digest(p) for p in model.iterdir()
           if p.suffix in (".json",".safetensors",".txt")}
    return dict(checkpoint=model.name,files=files,platform=platform.machine(),threads=os.environ.get("OMP_NUM_THREADS"),
                device=str(reader.device),peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                cold_seconds=timings[0],warm_seconds=timings[1:],raw=metrics(rows))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("model",type=Path)
    parser.add_argument("manifest",type=Path,help="Local JSON array of image/text pairs")
    args=parser.parse_args()
    os.environ.setdefault("OMP_NUM_THREADS","2")
    os.environ.setdefault("MKL_NUM_THREADS","2")
    print(json.dumps(run(args.model,[(Path(r["image"]),r["text"]) for r in json.loads(args.manifest.read_text())]),indent=2))
