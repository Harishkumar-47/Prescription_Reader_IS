"""Operator CLI. Run locally from the repository, never from a browser handler."""
import argparse
import hashlib
import os
from pathlib import Path
import sys
import time
import urllib.request
from urllib.parse import urlsplit
import ssl

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from prescription.catalog import sync, products
from prescription.store import Store


def fetch(location, digest):
    if not location.startswith("https://"):
        raw=Path(location).read_bytes()
    else:
        for attempt in range(3):
            try:
                with urllib.request.urlopen(location,timeout=15,context=ssl.create_default_context()) as r:
                    if urlsplit(r.geturl()).scheme!="https":
                        raise ValueError("Expected secure source")
                    raw=r.read(32*1024*1024+1)
                break
            except OSError:
                if attempt==2:
                    raise
                time.sleep(2**attempt)
    if len(raw)>32*1024*1024 or hashlib.sha256(raw).hexdigest()!=digest:
        raise ValueError("Expected reviewed SHA-256. No changes applied.")
    return raw


def main():
    parser=argparse.ArgumentParser()
    commands=parser.add_subparsers(dest="action",required=True)
    commands.add_parser("promote").add_argument("username")
    update=commands.add_parser("sync")
    update.add_argument("location")
    update.add_argument("sha256")
    args=parser.parse_args()
    store=Store(ROOT/"data/app",[])
    if args.action=="promote":
        with store.connect() as db:
            row=db.execute("SELECT id FROM patient WHERE username=?",(args.username.lower(),)).fetchone()
            if not row:
                raise ValueError("Register this local account first")
            db.execute("DELETE FROM session WHERE patient_id=?",row)
            db.execute("UPDATE patient SET role='admin' WHERE id=?",row)
        print("Role updated. Sign in again.")
    else:
        raw=fetch(args.location,args.sha256)
        sync(store,raw)
        cache=store.root/"imports"
        cache.mkdir(exist_ok=True)
        (cache/args.sha256).write_bytes(raw)
        rows=products(store)
        print(len(rows),"active products;",sum(bool(v["clinical"]) for v in rows.values()),"with clinical fields;",
              sum(len(v["prices"]) for v in rows.values()),"current observations")


if __name__=="__main__":
    main()
