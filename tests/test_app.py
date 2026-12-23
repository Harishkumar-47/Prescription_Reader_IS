"""Exercise HTTP handlers and persistence without installing the AI stack."""

import io
import json
import tempfile
import time
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch
from zipfile import ZipFile

from app import Application, make_handler
from prescription.artifacts import prepare_model


class FakeRecognizer:
    def predict(self, image):
        if image != "test-image":
            raise ValueError("Invalid image.")
        return "Aceta", b"test-png-bytes"


class FakeSocket:
    def __init__(self, request):
        self.request = io.BytesIO(request)
        self.response = bytearray()

    def makefile(self, *args, **kwargs):
        return self.request

    def sendall(self, data):
        self.response.extend(data)


class AppTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / "web").mkdir()
        for name in ("index.html", "app.js", "style.css"):
            (self.root / "web" / name).write_text(f"asset: {name}")
        (self.root / "data").mkdir()
        (self.root / "data/medicines.csv").write_text("medicine_name,generic_name,source\nAceta,Paracetamol,test fixture\n")
        metric = {"examples": 1, "correct": 1, "exact_match_accuracy": 1.0, "character_error_rate": 0, "word_error_rate": 0}
        with ZipFile(self.root / "prescription_ai_model.zip", "w") as archive:
            for name in ("config.json", "processor_config.json", "tokenizer.json", "model.safetensors"):
                archive.writestr(f"medicine_ocr_best/{name}", "{}")
            archive.writestr("clean_splits.json", json.dumps({key: [{"text": "Aceta", "image": "unused.png"}] for key in ("train", "validation", "test")}))
            archive.writestr("final_results.json", json.dumps({"before_training": metric, "after_training": metric}))
            archive.writestr("medicine_ocr_best/training_history.json", json.dumps({"best_epoch": 1, "history": [{}]}))
        self.app = Application(self.root, FakeRecognizer())

    def request(self, method, path, payload=None, origin=None, content_type="application/json",
                *, handler=None, background=False):
        body = json.dumps(payload).encode() if payload is not None else b""
        headers = [f"{method} {path} HTTP/1.0", "Host: 127.0.0.1:8000", f"Content-Length: {len(body)}", f"Content-Type: {content_type}"]
        if origin:
            headers.append(f"Origin: {origin}")
        if background:
            headers.append("X-Reading-Mode: background")
        socket = FakeSocket(("\r\n".join(headers) + "\r\n\r\n").encode() + body)
        handler = handler or make_handler(self.app)
        handler.log_message = lambda *args: None
        handler(socket, ("127.0.0.1", 1234), None)
        head, data = bytes(socket.response).split(b"\r\n\r\n", 1)
        return int(head.split()[1]), data

    def test_home_and_reference_load_without_public_training_statistics(self):
        status, data = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"index.html", data)
        status, data = self.request("GET", "/api/state")
        self.assertEqual(status, 200)
        state = json.loads(data)
        self.assertNotIn("model", state)
        self.assertEqual(state["detection"]["mode"], "manual")
        self.assertEqual(state["medicines"][0]["name"], "Aceta")

    def test_correction_and_product_http_contract(self):
        from prescription import catalog
        catalog.sync(self.app.store, Path("data/india.json").read_bytes())
        self.assertEqual(json.loads(self.request("GET", "/api/state")[1])["catalog_lookup_version"], 1)
        reading = {"text": "Dolo 650 tablet"}
        status, body = self.request("POST", "/api/correction", reading)
        self.assertEqual(status, 200)
        choices = json.loads(body)
        self.assertNotIn("product", choices)
        choice = dict(reading, id=choices["options"][0]["id"])
        status, body = self.request("POST", "/api/product", choice)
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["catalog"], choices["catalog"])
        self.assertEqual(data["product"]["identity"]["id"], "in-dolo-650")
        self.assertIn("uses", data["product"]["sources"])
        self.assertEqual(data["product"]["prices"], [])
        self.assertEqual(self.request("POST", "/api/product", dict(choice, text="Dolo 500 tablet"))[0], 400)
        self.assertEqual(self.request("POST", "/api/correction", reading, origin="https://example.org")[0], 403)

    def test_recognize_review_and_export(self):
        status, data = self.request("POST", "/api/recognize", {"image": "test-image"})
        self.assertEqual(status, 200)
        result = json.loads(data)
        self.assertEqual(result["raw_text"], "Aceta")
        self.assertEqual(result["medicine_name"], "Aceta")
        self.assertEqual(result["status"], "matched")
        self.assertEqual(result["information"]["generic_name"], "Paracetamol")
        self.assertIsNone(result["id"])
        self.assertEqual(self.app.store.records(), [])
        self.assertEqual(self.request("GET","/api/export")[0],404)
        self.assertEqual(self.request("POST","/api/review",{})[0],403)

    def test_disconnected_client_does_not_trigger_second_response(self):
        for failed_write in (1, 2):
            for error in (BrokenPipeError, ConnectionResetError):
                with self.subTest(failed_write=failed_write, error=error):
                    writes = 0
                    sendall = FakeSocket.sendall

                    def disconnect(socket, data):
                        nonlocal writes
                        writes += 1
                        if writes >= failed_write:
                            raise error
                        sendall(socket, data)

                    with patch.object(FakeSocket, "sendall", disconnect):
                        body = b'{"image":"test-image"}'
                        request = (
                            b"POST /api/recognize HTTP/1.0\r\n"
                            b"Host: 127.0.0.1:8000\r\n"
                            b"Content-Type: application/json\r\n"
                            + f"Content-Length: {len(body)}\r\n\r\n".encode()
                            + body
                        )
                        make_handler(self.app)(FakeSocket(request), ("127.0.0.1", 1234), None)
                    self.assertEqual(writes, failed_write)

    def test_background_read_can_finish_after_submission_connection_closes(self):
        release = Event()
        self.addCleanup(release.set)

        def read(path, payload, token):
            self.assertEqual((path, payload, token), ("/api/read", {"image": "fixture"}, ""))
            if not release.wait(5):
                raise RuntimeError("Test did not release the reader.")
            return {"raw_text": "Aceta"}

        handler = make_handler(self.app)
        with patch.object(self.app.workspace, "dispatch", read):
            status, body = self.request("POST", "/api/read", {"image": "fixture"},
                                        handler=handler, background=True)
            self.assertEqual(status, 202)
            ticket = json.loads(body)
            with patch.object(self.app.recognizer, "loading", True, create=True):
                pending_status, pending_body = self.request("POST", "/api/reading-status", ticket, handler=handler)
                self.assertEqual(pending_status, 202)
                self.assertTrue(json.loads(pending_body)["model_loading"])
            self.assertEqual(self.request("POST", "/api/reading-status", ticket,
                                          origin="https://example.org", handler=handler)[0], 403)
            self.assertEqual(self.request("POST", "/api/read", {"image": "fixture"},
                                          handler=handler, background=True)[0], 503)
            release.set()
            until = time.monotonic() + 3
            while time.monotonic() < until:
                status, body = self.request("POST", "/api/reading-status", ticket, handler=handler)
                if status != 202:
                    break
                time.sleep(0.01)
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body), {"raw_text": "Aceta"})

    def test_unreviewed_predictions_are_excluded_from_export(self):
        self.app.action("/api/recognize", {"image": "test-image"})
        with ZipFile(io.BytesIO(self.app.store.export())) as archive:
            self.assertFalse(any(name.startswith("images/") for name in archive.namelist()))

    def test_handwriting_demo_runs_recognition_without_adding_history(self):
        before = self.app.store.records()
        result = self.app.action("/api/recognize", {"image": "test-image", "source": "handwriting_demo"})
        self.assertEqual(result["medicine_name"], "Aceta")
        self.assertIsNone(result["id"])
        self.assertEqual(self.app.store.records(), before)

    def test_review_requires_confirmation_and_rejects_typed_demo(self):
        result = self.app.action("/api/recognize", {"image": "test-image", "source": "typed_demo"})
        for confirmed in (False, True):
            status, _ = self.request("POST", "/api/review", {"id": result["id"], "text": "Aceta", "confirmed": confirmed})
            self.assertEqual(status, 403)

    def test_unverified_notes_do_not_change_trusted_reference(self):
        status, _ = self.request("POST", "/api/medicines", {"name": "New medicine"})
        self.assertEqual(status, 403)
        self.assertNotIn("New medicine", self.app.store.medicines())
        self.assertNotIn("new medicine", self.app.matcher.names)
        self.assertFalse(any(row["name"] == "New medicine" for row in self.app.state()["medicines"]))

    def test_request_validation_and_cross_origin_protection(self):
        for payload in ([], {"name": 123}, {"name": ""}):
            self.assertEqual(self.request("POST", "/api/medicines", payload)[0], 400 if isinstance(payload,list) else 403)
        self.assertEqual(self.request("POST", "/api/medicines", {"name": "Aceta"}, origin="https://example.org")[0], 403)
        self.assertEqual(self.request("POST", "/api/medicines", {"name": "Aceta"}, content_type="text/plain")[0], 415)
        self.assertEqual(self.request("POST", "/api/recognize", {"image": "bad-image"})[0], 400)
        self.assertEqual(self.request("GET", "/../app.py")[0], 404)

    def test_model_archive_paths_are_checked_before_extraction(self):
        path = self.root / "bad.zip"
        with ZipFile(path, "w") as archive:
            archive.writestr("../outside.txt", "bad")
        with self.assertRaisesRegex(ValueError, "unsafe"):
            prepare_model(path, self.root / "bad-model")
        self.assertFalse((self.root.parent / "outside.txt").exists())


if __name__ == "__main__":
    unittest.main()


def test_real_demo_assets_have_local_reference_entries(tmp_path):
    import base64
    from PIL import Image
    from prescription.reference import load_reference
    from prescription.store import Store
    root = Path(__file__).resolve().parents[1]
    store = Store(tmp_path, [])
    store.import_reference(load_reference(root / "data/medicines.csv"))
    examples = json.loads((root / "web/handwriting.json").read_text())
    assert len(examples) == 4
    for example in examples:
        with Image.open(io.BytesIO(base64.b64decode(example["data"], validate=True))) as image:
            assert image.size == (128, 128)
            image.verify()
        info = store.lookup_information(example["name"])
        assert info["generic_name"] and info["uses"] and info["information_source"]
