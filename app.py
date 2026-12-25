"""Run the local reader with `python app.py`; no libraries needed for the UI."""

import argparse
import threading
from http.cookies import SimpleCookie
from prescription.workspace import Workspace
from prescription import catalog
import json
import importlib.util
import mimetypes
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from prescription.artifacts import checkpoint_ready, prepare_model
from prescription.detector import OptionalDetector
from prescription.matching import MATCH_THRESHOLD, MedicineMatcher
from prescription.pipeline import PrescriptionPipeline
from prescription.reference import load_reference
from prescription.recognizer import Recognizer, missing_dependencies
from prescription.reading_jobs import ReadingJobs
from prescription.store import Store

ROOT = Path(__file__).resolve().parent


class Application:
    def __init__(self, root=ROOT, recognizer=None, detector=None, match_threshold=None, model_dir=None, verify_model_dir=None, vision=False, vision_model=None):
        self.root = root
        archive = root / "prescription_ai_model.zip"
        model_path = Path(model_dir) if model_dir is not None else root / "models/medicine_ocr_best"
        if not vision and model_dir is None and archive.is_file():
            model_path = prepare_model(archive, model_path)
        if recognizer is not None:
            self.recognizer = recognizer
        elif vision:
            from prescription.vision_recognizer import VisionRecognizer
            self.recognizer = VisionRecognizer(model=vision_model)
        else:
            self.recognizer = Recognizer(model_path)
        self.model_available = recognizer is not None or vision or checkpoint_ready(model_path)
        curated = load_reference(root / "data/medicines.csv")
        reference = list(curated)
        extra = root / "data/india_medicines.csv"
        self.catalog_ingredients = {}
        if extra.is_file():
            from prescription.reference import normalize_name
            from prescription.drug_labels import product_key
            seen = {normalize_name(row["medicine_name"]) for row in curated}
            expanded = load_reference(extra)
            reference += [row for row in expanded if normalize_name(row["medicine_name"]) not in seen]
            for row in expanded:
                if row["generic_name"]:
                    self.catalog_ingredients.setdefault(product_key(row["medicine_name"]), set()).add(row["generic_name"])
        self.store = Store(root / "data/app", [])
        # Only curated names carry info and feed the browser's name list; the
        # bulk catalog is matched server-side but not shipped to the page.
        self.store.import_reference(curated,replace=True)
        self.detector = detector or OptionalDetector(root / "models/medicine_detector.pt")
        threshold = float(os.environ.get("PRESCRIPTION_MATCH_THRESHOLD", MATCH_THRESHOLD)) if match_threshold is None else match_threshold
        self.matcher = MedicineMatcher(reference, threshold=threshold)
        verifier = None
        if verify_model_dir is not None:
            if Path(verify_model_dir).resolve() == model_path.resolve():
                raise ValueError("Choose a different verification checkpoint.")
            if not checkpoint_ready(Path(verify_model_dir)):
                raise ValueError("Verification checkpoint is incomplete.")
            verifier = Recognizer(Path(verify_model_dir))
        self.pipeline = PrescriptionPipeline(self.detector, self.recognizer, self.matcher, self.store, verifier)

        self.workspace = Workspace(self)

    def missing_dependencies(self):
        """Libraries the active engine needs; the vision engine skips torch."""
        if hasattr(self.recognizer, "missing_dependencies"):
            return self.recognizer.missing_dependencies()
        return missing_dependencies()

    def state(self):
        reference=self.store.reference_entries()
        names={r["name"] for r in reference}
        for product in catalog.products(self.store).values():
            names.update(catalog.product_names(product["identity"]))
        return {
            "catalog_names":sorted(names,key=str.casefold),
            "model_available": self.model_available,
            "vision": hasattr(self.recognizer,"extract_medicines"),
            "readiness": self.workspace.readiness(),
            "catalog_lookup_version": 1,
            "missing_dependencies": self.missing_dependencies() + ([] if importlib.util.find_spec("rapidfuzz") else ["rapidfuzz"]),
            "detection": self.detector.state(),
            "medicines": reference,
            "records": [],
        }

    def action(self, path, payload):
        if not isinstance(payload, dict):
            raise ValueError("Expected a JSON object.")
        if path == "/api/detect":
            return self.pipeline.detect(payload.get("image"))
        if path == "/api/recognize":
            source = payload.get("source", "uploaded_image")
            if source not in {"uploaded_image", "typed_demo", "handwriting_demo"}:
                raise ValueError("Unknown image source.")
            return self.pipeline.read_region(payload.get("image"), source=source)
        if path == "/api/review":
            if payload.get("confirmed") is not True:
                raise ValueError("Confirm that you have checked the medicine name before saving.")
            record_id, text = payload.get("id"), payload.get("text")
            if not isinstance(record_id, str) or not isinstance(text, str):
                raise ValueError("Select a result and enter its reviewed label.")
            self.store.review(record_id, text)
            return {"saved": True}
        if path == "/api/medicines":
            if not isinstance(payload.get("name"), str):
                raise ValueError("Enter a medicine name.")
            self.store.add_medicine(payload["name"])
            return {"saved": True}
        raise LookupError("Endpoint not found.")


def make_handler(application):
    jobs = ReadingJobs()

    def dispatch(path, payload, token):
        try:
            return 200, application.workspace.dispatch(path, payload, token)
        except PermissionError as exc:
            return 403, {"error": str(exc)}
        except (KeyError, TypeError, OverflowError):
            return 400, {"error": "Invalid fields."}
        except ValueError as exc:
            return 400, {"error": str(exc) or "Invalid request."}
        except LookupError:
            return 404, {"error": "Endpoint not found."}
        except RuntimeError as exc:
            return 503, {"error": str(exc)}
        except Exception as exc:
            # Exception messages can contain request data. Log only the type.
            print(f"Request failed: {type(exc).__name__}", flush=True)
            return 500, {"error": "Recognition failed. Check the terminal and try another crop."}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass

        def respond(self, status, data, content_type="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
            self.send_header("Referrer-Policy","no-referrer")
            if hasattr(self,"session"):
                age=28800 if self.session else 0
                self.send_header("Set-Cookie",f"rx_session={self.session}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}")
            try:
                self.end_headers()
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                # A cancelled request or closed tab can leave before OCR returns.
                self.close_connection = True

        def json_response(self, status, data):
            self.respond(status, json.dumps(data).encode())

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/api/state":
                return self.json_response(200, application.state())
            if path in ("/account","/history","/admin","/doctors"):
                path="/"
            asset = {"/": "index.html", "/handwriting.json": "handwriting.json", "/app.js": "app.js", "/style.css": "style.css"}.get(path)
            if not asset:
                return self.json_response(404, {"error": "Page not found."})
            content_type = mimetypes.guess_type(asset)[0] or "text/plain"
            return self.respond(200, (application.root / "web" / asset).read_bytes(), content_type + "; charset=utf-8")

        def do_POST(self):
            # This is a loopback-only app. Reject browser requests from other sites.
            origin = self.headers.get("Origin")
            host=self.headers.get("Host","")
            if host.split(":")[0] not in ("127.0.0.1","localhost") or (origin and origin != "http://"+host):
                return self.json_response(403, {"error": "Cross-origin requests are not allowed."})
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self.json_response(415, {"error": "Expected application/json."})
            try:
                length = int(self.headers.get("Content-Length", 0))
                if not 0 < length <= 12_000_000:
                    return self.json_response(413, {"error": "Upload an image smaller than 8 MB."})
                payload = json.loads(self.rfile.read(length))
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                self.close_connection = True
                return
            except ValueError:
                return self.json_response(400, {"error": "Invalid request."})
            if not isinstance(payload, dict):
                return self.json_response(400, {"error": "Expected an object."})
            path = urlsplit(self.path).path
            if path == "/api/reading-status":
                try:
                    status, result = jobs.status(payload.get("ticket"))
                    if status == 202:
                        readers = (application.recognizer, application.pipeline.verifier)
                        result["model_loading"] = any(getattr(reader, "loading", False) for reader in readers)
                    return self.json_response(status, result)
                except ValueError as exc:
                    return self.json_response(400, {"error": str(exc)})
            if path in ("/api/read", "/api/context") and self.headers.get("X-Reading-Mode") == "background":
                try:
                    ticket = jobs.submit(dispatch, path, payload, "")
                except RuntimeError as exc:
                    return self.json_response(503, {"error": str(exc)})
                return self.json_response(202, {"ticket": ticket})
            cookies = SimpleCookie(self.headers.get("Cookie", ""))
            token = cookies["rx_session"].value if "rx_session" in cookies else ""
            status, result = dispatch(path, payload, token)
            if "cookie" in result:
                self.session = result.pop("cookie")
                result["ok"] = True
            self.json_response(status, result)

    return Handler


class LocalServer(ThreadingHTTPServer):
    slots = threading.BoundedSemaphore(8)

    def process_request(self, request, address):
        request.settimeout(30)
        self.slots.acquire()
        try:
            super().process_request(request,address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request,address)
        finally:
            self.slots.release()


if __name__ == "__main__":
    os.environ.setdefault("OMP_NUM_THREADS","2")
    os.environ.setdefault("MKL_NUM_THREADS","2")
    parser = argparse.ArgumentParser(description="Start the local prescription reader")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--model-dir", type=Path, help="Use a separately installed local candidate checkpoint")
    parser.add_argument("--verify-model-dir", type=Path, help="Require agreement with a second local OCR checkpoint")
    parser.add_argument("--preload-model", action="store_true", help="Start loading the primary checkpoint when the server starts")
    parser.add_argument("--vision", action="store_true", help="Read with a hosted vision model instead of local TrOCR (sends crops to a third-party API; needs an API key)")
    parser.add_argument("--vision-model", help="Override the vision model id (e.g. claude-opus-5-6)")
    args = parser.parse_args()
    vision = args.vision or os.environ.get("PRESCRIPTION_VISION_OCR", "").lower() in ("1", "true", "yes", "on")
    application = Application(model_dir=args.model_dir, verify_model_dir=args.verify_model_dir, vision=vision, vision_model=args.vision_model)
    server = LocalServer(("127.0.0.1", args.port), make_handler(application))
    print(f"Prescription reader: http://127.0.0.1:{args.port}", flush=True)
    if vision:
        print(f"Vision OCR engine active ({application.recognizer.provider}:{application.recognizer.model}). Crops are sent to that API.", flush=True)
    if application.missing_dependencies():
        print("Interface available. Install requirements.txt to enable recognition.", flush=True)
    elif args.preload_model and application.model_available:
        def preload():
            print("Loading the primary OCR checkpoint in the background…", flush=True)
            try:
                application.recognizer.load()
            except Exception as exc:
                print(f"Checkpoint preload failed ({type(exc).__name__}). The next read can retry.", flush=True)
            else:
                print("Primary OCR checkpoint ready.", flush=True)

        threading.Thread(target=preload, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
