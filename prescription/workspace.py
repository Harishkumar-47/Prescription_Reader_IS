"""Stateless analysis with explicit opt-in storage handled separately."""
from PIL import ImageOps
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

    def readiness(self):
        from prescription.artifacts import checkpoint_ready
        from prescription.recognizer import Recognizer,missing_dependencies
        states={}
        for key,reader in (("primary",self.app.recognizer),("secondary",self.app.pipeline.verifier)):
            if isinstance(reader,Recognizer):
                installed=(checkpoint_ready(reader.model_path) and not missing_dependencies()
                           and len(list(reader.model_path.glob("*.safetensors")))==1)
                states[key]=dict(folder=reader.model_path.name,sha256=reader.digest,
                                 state="loaded" if reader.digest else "installed" if installed else "unavailable")
        return states

    def dispatch(self, path, payload, token):
        if not isinstance(payload,dict):
            raise ValueError("Expected an object.")
        if path in ("/api/product","/api/correction"):
            # Revalidate the requested variant against the current enabled catalog.
            raw=payload.get("text")
            if not isinstance(raw,str) or not raw.strip() or len(raw)>512:
                raise ValueError("Invalid transcription.")
            row=catalog.resolve(self.app.store,self.app.matcher,raw)
            if path=="/api/correction":
                # User text can narrow choices, never select a product automatically.
                return {"options":row["options"],"catalog":catalog.snapshot(self.app.store),
                        "frequency":row["fields"].get("frequency",[]),"kind":row.get("kind"),
                        "suggestion":row.get("suggestion"),"proposed_text":row.get("proposed_text"),
                        "reason":row.get("reason"),"information":row.get("information")}
            pid=payload.get("id")
            if not any(option["id"]==pid for option in row["options"]):
                raise ValueError("Product unavailable or incompatible with this reading.")
            product=catalog.products(self.app.store).get(pid)
            if not product:
                raise ValueError("Product no longer available.")
            return {"product":product,"catalog":catalog.snapshot(self.app.store)}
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
                return pages.locate(self.app.pipeline,value,all_lines=payload.get("all_lines") is True)
            if path=="/api/read":
                im=pages.image(pages.decode(value))
                if im.width*im.height>5000000:
                    raise ValueError("Choose a smaller region.")
                return self.read(value,payload.get("pdf",""),im, name_only=payload.get("name_only") is True)
            if path=="/api/recognize":
                return self.app.pipeline.read_region(value,"handwriting_demo")
            if path=="/api/detect":
                return self.app.pipeline.detect(value)
            raise LookupError
        finally:
            self.processing.release()

    def read(self,value,pdf,im=None, *, name_only=False):
        if im is not None and pages.lacks_strokes(im):
            row=catalog.resolve(self.app.store,self.app.matcher,"")
            row.update(reason="insufficient image detail",word_count=0,name_only=name_only,
                       error="No clear strokes. Refocus or select a tighter crop.",
                       versions=dict(self.versions,catalog=catalog.snapshot(self.app.store),models=self.readiness()))
            return row
        marks=pages.schedule_marks(im) if im is not None and not name_only else None
        if marks:
            row=catalog.resolve(self.app.store,self.app.matcher,marks)
            row.update(check_method="timing mark shapes",word_count=0,name_only=False,
                       versions=dict(self.versions,catalog=catalog.snapshot(self.app.store),models=self.readiness()))
            return row
        units=[value]
        if im is not None:
            chips=pages.word_crops(im)
            units=[value] if len(chips)==1 or (name_only and chips) else [pages.encoded(chip) for chip in chips]
        def transcribe(reader):
            return " ".join(reader.predict(chip)[0] for chip in units)
        raw=transcribe(self.app.recognizer)
        row=catalog.resolve(self.app.store,self.app.matcher,raw)
        norm=lambda s:" ".join(s.split()).casefold().rstrip(".,;:!?")
        if pdf:
            row["pdf_check"]="agrees" if norm(pdf)==norm(raw) else "mismatch — ignored"
        verifier=self.app.pipeline.verifier
        second=None
        if verifier and units and (row["candidate"] or row.get("suggestion") or row["fields"].get("form") or name_only):
            second=transcribe(verifier)
            row["check_method"]="second checkpoint"
        elif im is not None and units and (row["candidate"] or row.get("suggestion")):
            # A small white margin changes the resize without erasing strokes.
            # Check apparent matches only. Never promote a failed first read.
            chips=[im] if len(units)==1 else chips
            second=" ".join(self.app.recognizer.predict(pages.encoded(
                ImageOps.expand(chip, border=max(1,round(chip.height*.06)),fill="white")
            ))[0] for chip in chips)
            row["check_method"]="same checkpoint with padding"
        if second is not None:
            row["secondary"]=second
            if norm(second)!=norm(raw):
                # A layout hint may keep a nearby mark grouped for review.
                # It must never become a confirmed field or a product match.
                row["form_hint"]=bool(row["fields"].get("form"))
                row.update(status="unreadable",suggestion=None,proposed_text=None,candidate=None,information=None,product=None,options=[],
                           reason="checkpoint disagreement" if verifier else "crop disagreement",fields={},field_review=[])
        if row.get("product"):
            row["product_candidate"]=row["product"]["identity"]["id"]
        row.update(versions=dict(self.versions,catalog=catalog.snapshot(self.app.store),models=self.readiness()),
                   name_only=name_only,word_count=len(units))
        return row
