"""Compare the published label vocabulary with explicit normalization rules."""
import csv
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile
import sys


def counts(values):
    return dict(raw=len(set(values)),trimmed=len({v.strip() for v in values}),
                casefold=len({v.strip().casefold() for v in values}),
                casefold_without_trim=len({v.casefold() for v in values}),
                normalized=len({" ".join(v.casefold().split()) for v in values}))


def audit(path):
    rows=[]
    results={}
    with ZipFile(path) as archive:
        for filename in archive.namelist():
            if not filename.lower().endswith(".csv"):
                continue
            split=Path(filename).name[:4].lower()
            if split not in ("trai","test"):
                raise ValueError("Unexpected labels")
            raw=archive.read(filename)
            labels=[r["Text"] for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))]
            c=counts(labels)
            results["train" if split=="trai" else "test"]=dict(csv_sha256=hashlib.sha256(raw).hexdigest(),
                images=len(labels),exact=c["raw"],trimmed=c["trimmed"],casefold=c["casefold"])
            rows.extend(labels)
    return dict(results,total=dict(rows=len(rows),**counts(rows)))


if __name__=="__main__":
    print(json.dumps(audit(sys.argv[1]),indent=2))
