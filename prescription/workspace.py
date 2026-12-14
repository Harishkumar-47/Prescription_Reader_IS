"""Stateless analysis with explicit opt-in storage handled separately."""
import hashlib
import threading
from pathlib import Path

from prescription import accounts, catalog, pages


class Workspace:
    def __init__(self, app):
        self.app = app
        self.processing = threading.BoundedSemaphore(1)
        self.signins = threading.BoundedSemaphore(1)
        with app.store.connect() as db:
            db.executescript(accounts.DDL + catalog.SCHEMA)
        seed = app.root / "data/india.json"
        self.versions = {"catalog":catalog.sync(app.store,seed.read_bytes()) if seed.exists() else "none"}
        for k,reader in (("primary",app.recognizer),("secondary",app.pipeline.verifier)):
            if reader:
                self.versions[k] = Path(getattr(reader,"model_path","external")).name
        names=app.root/"data/medicines.csv"
        if names.exists():
            self.versions["reference"]=hashlib.sha256(names.read_bytes()).hexdigest()

    def dispatch(self, path, payload, token):
        if not isinstance(payload,dict):
            raise ValueError("Expected an object.")
        if path.startswith("/api/account/"):
            if not self.signins.acquire(False):
                raise RuntimeError("Account busy. Retry shortly.")
            try:
                return accounts.account(self.app.store,token,path.removeprefix("/api/account/"),payload)
            finally:
                self.signins.release()
        if path in {"/api/medicines","/api/review"}:
            raise PermissionError("Use the account or administrator tools.")
        if not self.processing.acquire(False):
            raise RuntimeError("Reader busy. Wait for the current crop and retry.")
        try:
            value = payload.get("image")
            if path=="/api/pages":
                return {"pages":pages.pages(value)}
            if path=="/api/locate":
                return pages.locate(self.app.pipeline,value)
            if path=="/api/read":
                im=pages.image(pages.decode(value))
                if im.width*im.height>5000000:
                    raise ValueError("Choose a smaller region.")
                return self.read(value,payload.get("pdf",""))
            if path=="/api/recognize":
                return self.app.pipeline.read_region(value,"handwriting_demo")
            if path=="/api/detect":
                return self.app.pipeline.detect(value)
            raise LookupError
        finally:
            self.processing.release()

    def read(self,value,pdf):
        raw,_=self.app.recognizer.predict(value)
        row=catalog.resolve(self.app.store,self.app.matcher,raw)
        row.update(versions=self.versions)
        norm=lambda s:" ".join(s.split()).casefold()
        if pdf:
            row["pdf_check"]="agrees" if norm(pdf)==norm(raw) else "mismatch — ignored"
        verifier=self.app.pipeline.verifier
        if verifier and row["candidate"]:
            second,_=verifier.predict(value)
            row["secondary"]=second
            if norm(second)!=norm(raw):
                row.update(status="unreadable", candidate=None, information=None,product=None,
                           reason="checkpoint disagreement",fields={},field_review=[])
        if row.get("product"):
            row["product_candidate"]=row["product"]["identity"]["id"]
        return row
