# Validation log • 14 December 2026

* The historical 116-test suite on 6eb166a passed before implementation. The expanded full local run passed 139 Python tests with two SWIG warnings. One additional digital PDF test passed separately. It checks positioned text and an invisible text object. An earlier test hit the 16-second wall limit on pdfinfo during concurrent model load. The retry passed with a 40-second subprocess wall limit. CPU and memory limits remain in place.
* CI initially selected Ubuntu 26.04, which the pinned Playwright installer did not support. The workflow now uses 24.04. The PDF fixture generator was corrected to use a seekable in-memory buffer. Mocks only stand in for recognition in deterministic tests. The separate heavy model job requires REAL_MODEL.
* The sandbox denied new listening sockets. Playwright used the running local server. The initial instance returned 404 on the new account API. After restart the updated server returned 200. No public deployment was made.
* Playwright selected the built-in RxHandBD Paracetamol example. Line proposals found one region without detector weights. The first read timed out at 240 seconds and immediate retry reported a busy worker. Once the worker became available a live read succeeded in about 186 seconds. Both previews said Paracetamol. We checked the card, source links, detail drawer and focus restoration. This is training material, not independent validation.
* Browser analysis now allows ten minutes per request with cancellation. This does not reduce compute time. Inference may finish on the server after client cancellation. For limited RAM try the single smaller checkpoint first.
* A two-page blank PDF rendered, navigated to page two and produced an empty result. Empty input was rejected. Paste, drop and simulated camera input each replaced the preview and cleared old cards. Rotation and manual controls opened. No physical camera was tested.
* At 390 pixels the document width matched the viewport. A sticky status banner overlapped the heading when scrolling. It now uses normal flow. Screenshots show the de-identified bundled sample only.
* Offline regression results and hashes are in MODEL_CARD.md and docs/model-manifest.json. We have no independent Indian locked set, qualified product annotations, detector weights, final v3 weights or current authorized price feed.

The [successful CI run on fcecf00](https://github.com/Harishkumar-47/Prescription_Reader_IS/actions/runs/49353902307) reported 138 passed and 2 skipped in Python and 8 passed and 2 skipped in the browser matrix. The lightweight CI job does not install the large model stack. The live Paracetamol check is separate.

[Reader](screens/reader.jpg) · [Candidate drawer](screens/details.jpg) · [Mobile](screens/mobile.jpg)
