# Scope and evidence matrix

Baseline checked on develop at 6eb166a against the original report, easha.docx and Prescription_Reader_Information_System.pptx in the parent workspace. The two requested (1) filenames were absent. The corresponding unsuffixed originals were read, not modified. Equivalence to other revisions is unverified. The report records earlier experiments. This matrix separates observed behavior from planned scope.

| Requirement | Baseline evidence | Current status and changed files | Validation or missing resource |
|---|---|---|---|
| Stack and submitted design | app.py, SQLite, Canvas, local TrOCR | Implemented local stack, partial college architecture. docs/architecture.md records the deliberate server and database differences | HTTP handler tests and schema creation |
| Historical tests and revision | 6eb166a matched remote, 116 Python tests reproduced | Implemented audit | Prior browser run and timing have no independently replayable trace |
| Image, multiple upload, camera, paste, drop | Single selection | Implemented web/index.html and web/app.js, mobile capture hint | browser/reader.spec.cjs covers input simulation. Physical camera unverified |
| Format and size limits | Client and recognizer checks | Implemented prescription/pages.py, actual decoding, orientation, 8 MiB, 16 MP, 6 pages | tests/test_workspace.py |
| Scanned and digital PDF | Missing | Partial. Poppler rendering and coordinate words, line comparison only | Two scanned pages tested. No representative digital PDF corpus |
| Script support | Latin training labels | Partial. Latin-only notice and output filter, no script classifier | Non-Latin OCR hallucination remains possible |
| Automatic and manual regions | Optional detector, no weights in local models | Partial. Projection proposal fallback, Canvas rotation, correction and retry | Synthetic two-line tests. No measured page recall on real pages |
| Multiple readings and details | Prior review page | Implemented web assets, one drawer, evidence and source links, partial results | Browser smoke and deterministic renderer checks |
| Responsive, accessible states | Prior desktop UI | Partial. Stacked grid, pointer crop and number fields, focus restoration, cancellation, stale response checks | Physical touch and comprehensive accessibility checks outstanding |
| Instruction association | No extraction | Partial. prescription/catalog.py retains literal same-line spans and uncertainty | Regex tests, no inference of omitted treatment or cross-line association |
| Raw evidence and versions | Legacy predictions | Partial. prescription/workspace.py and accounts.py keep text, boxes, source, model folder and seed versions when saved | No signed chain of custody. Local amendments may differ from seed |
| Catalog and independent assets | 82 CSV rows and 84 effective names including generics | Partial. data/india.json and normalized tables store source, product, composition, clinical fields and prices | Ten structured Indian entries. Alias and combination coverage sparse |
| Resolution and abstention | RapidFuzz threshold 90, margin 5, exact short names | Partial. Related checkpoint disagreement blocks display, strength and form checked, no automated acceptance | Conflict, short-name and near-miss tests. Calibration blocked by missing representative validation data |
| Corrections and training consent | Shared review images and export | Implemented user corrections with history audit. No automatic training intake | Ownership and cascade tests. Professional review remains external |
| Clinical sources | Ten legacy rows with uses | Partial. Extracted Indian leaflet facts and unavailable states | No comprehensive licensed monographs or independent clinical approval |
| Prices | No verified observations | Partial. INR pack and category validation, freshness filter and links | Synthetic price tests. No permitted current feed, ranges and per-unit display deferred |
| Sync, validation and rollback | CSV importer | Partial. scripts/reference_admin.py imports checksummed reviewed JSON, HTTPS retries, cache, atomic rollback and quarantine digest | No authenticated vendor adapters. Review source terms first |
| Registration and sessions | Missing | Implemented local accounts, scrypt, random HttpOnly SameSite cookies, eight-hour expiry | tests/test_workspace.py. No public identity service, password recovery or production hardening |
| Doctor and admin | Missing | Partial. Separate directory, doctor create/update/archive, source/product switches | Role tests. Imports and initial promotion use an operator CLI |
| Private history | Shared predictions | Implemented opt-in text history and deletion by owner. Images are transient | Old predictions preserved outside web routes. No automatic image backup |
| Data acquisition | BD and RxHandBD history | Partial. docs/rxhandbd-counts.json, scripts/vocabulary.py and source register | Labels audited, full archives and some annotations unavailable |
| Indian supervised training | No authorized representative set | Blocked. scripts/annotation_audit.py supports local intake | Requires de-identification, consent, group IDs, reviewed labels |
| Leakage | Exact pixels and name split | Partial. Optional group checks, difference hash and alias holdout validation | Missing writer IDs and perceptual-hash limitations prevent independence claims |
| Detector and alternative OCR | YOLO training tools, two related previews | Partial. Projection baseline and TrOCR checkpoints measured separately | No installed detector, external printed OCR benchmark or trained Indian model |
| Epoch 8 | Historical test JSON verified, weights absent | Blocked. Existing training and recovery scripts retained. scripts/check_export.py reloads a local model | Missing artifact, private persistent storage and CUDA training runtime |
| Memory and latency | Earlier first request reportedly over two minutes | Partial. Serialized analysis and bounded HTTP workers. Cold and warm process checks | Concurrent resource pressure and timeouts possible. No batch or quantization claim |
| Metrics, gates and CI | Raw closed/open scoring | Partial. scripts/page_metrics.py, scripts/run_pages.py, tests/test_study.py, Playwright and CI configuration | No locked Indian page benchmark. CI execution requires runner |
| Delivery | Existing develop only | See git history for submitted commits | No merge or deployment |

### December 16 implementation evidence

| Requirement | Status | Files and checks |
|---|---|---|
| Concentrations, aliases, conflict handling and active sources | Implemented for tested patterns | prescription/catalog.py, store.py and tests/test_workspace.py |
| Column and border handling, explicit limits | Partial, heuristic regions only | prescription/pages.py, detector.py, tests/test_workspace.py |
| Readiness, evidence, exclusion, sign-in preservation and separate user choices | Partial, live browser verification blocked | prescription/workspace.py, web/app.js, browser/reader.spec.cjs |
| Training integrity and independent evaluation | Partial, no representative cohort | scripts/annotation_audit.py, train_expanded_ocr.py, calibrate.py, run_pages.py, page_metrics.py, tests/test_study.py |
| National coverage, new OCR and trained detector | Blocked on authorized releases, annotations and compute | docs/sources.md, MODEL_CARD.md |

### 19 December • character and instruction review

| Requirement | Status | Evidence and limits |
| --- | --- | --- |
| Character training | Implemented experiment, rejected for serving | scripts/train_characters.py, scripts/inspect_characters.py and docs/character-trial.json. CPU Colab run and fresh-process reload. No independently labeled character boxes. |
| Letter-level spelling review | Implemented | prescription/catalog.py uses the catalog shortlist, then at most two Levenshtein edits. No arbitrary permutations. web/app.js shows an unconfirmed preview when available. |
| Uses, effects, precautions, references | Partial | data/medicines.csv and local SQLite notes for selected ingredients. Product-specific scope retained. No new price observations. |
| Strength, continuation and instruction review | Partial | prescription/pages.py, prescription/workspace.py and web/app.js. Numbered layouts only for automatic neighboring strips. Recognition can miss decimals, doses and instructions. Manual entry and source review remain required. |
| Live browser test after restart | Blocked | Playwright replay verified candidate details and timing. Original server process still lacks the instruction endpoint. |

### Integrated reader refresh

Rechecked the three supplied Office files in the parent workspace. The
readable files were easha.docx, Prescription_Reader_Information_System.pptx
and Prescription_Reader_Project_Report.docx. No (1) revisions were present.
The slides propose MySQL and a Python framework. The implemented local
HTTP server and SQLite preserve the patient, doctor, prescription and item
relationships. User corrections and catalog selections remain separate
from professional review.

| Area | Status | Evidence |
|---|---|---|
| Upload, selection and page review | Implemented with bounded raster fallback | web/index.html, web/style.css, web/app.js and prescription/pages.py |
| Source crops, zoom and rotation | Implemented for supported still images and raster PDFs | Source dimension check, scale transform, rotation and stable IDs |
| Difficult OCR and ranked alternatives | Experimental | Opt-in three-beam decoding for single crops, full-string safety checks, no learned confusion matrix or calibration |
| Dosage and schedule | Partial | Typed spans for literal fractions, weekdays, durations, concentration and quantity. Neighboring fields remain uncertain |
| Doctor and dates | Implemented basic metadata | SQLite migration, profile specialty, distinct written issue date and saved timestamp |
| National reach | Blocked | CDCI/DISB distribution terms and actual packages needed, no independent Indian coverage denominator |
| Detector and new weights | Blocked | No verified training set with page relationships or GPU runtime |
