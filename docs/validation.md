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

## 16 December 2026 • development only

Starting revision fb79e4768fc29d4de49340782053884a44957f96. Local implementation 2fec76f and research tooling d736fc2. CPU-only PyTorch 2.15.0, Transformers 5.24.1, approximately 8 GB RAM. No CUDA, reviewed independent Indian cohort, trained detector or verified epoch 8 export available. No training epochs, calibration, locked evaluation or deployment. No new publisher package imported.

The archived direct crop checks on four reused items from one page give the following diagnostics. They share handwriting and cannot support population intervals or model selection.

| Local export | Exact | CER | WER |
|---|---:|---:|---:|
| medicine_ocr_best | 0/4 | 89.47% | 100% |
| epoch3 | 1/4 | 36.84% | 80% |
| medicine_ocr_validation_preview | 1/4 | 31.58% | 60% |

The new seeded intake (42, all four available crops) exercised the page, line proposal and read handlers directly with epoch3 and its local processor. Loaded SHA-256 590659f291831fec610705fc5d444fa165e7db083fb2b36175ecaa43270b101e. Catalog snapshot d1d70668d444c11452b2a89c0189709d249e54d08365636347c2fa07f1deaf9f. No second model. Greedy generation, 32 new tokens. Peak RSS 1,770,016 KiB. Wall time includes host contention.

| Development reference | OCR | UI status | Seconds |
|---|---|---|---:|
| Azee | Ace | needs review | 126.17 cold |
| Tusq | Tusq | needs review | 6.45 |
| Dolo 650 | Dalo Bio | catalog match unavailable | 41.08 |
| Pan | Pain | catalog match unavailable | 18.77 |

No identity acceptance. No full-page p95 estimate. Protect against plausible but wrong short readings and investigate digit confusions before increasing coverage. No evidence of improved handwriting accuracy. Synthetic layout regressions changed from 1 to 3 proposals for three bordered entries, 3 to 6 for six two-column entries and 16 to 20 for twenty entries. These counts do not measure real detection recall.

Frontend smoke and JavaScript syntax checks passed. Playwright extension connection timed out, local socket creation was denied and the offline npm cache lacked the runner. Browser suites and current screenshots remain unverified. Earlier screenshots and CI apply only to the older version.

Final local run on 664d3a8 passed all 160 Python tests with two SWIG deprecation warnings in 290.72 seconds. A prior run hit a 40-second pdfinfo timeout. The isolated PDF and study retry passed 7/7 and the full rerun passed with processor limits unchanged.

## 17 December 2026

The seeded epoch3 run (seed 42, line proposals, same four development crops as December 16) retained the same raw outputs. The Azee crop still read Ace, but the short-name rule withheld the Ace candidate. Tusq stayed family-only after the padding check. Pan and Dolo 650 stayed unmatched. Exact transcription remained 1/4. Zero exact products identified. This run preceded the legacy length extension to four characters and addition of Dolo use information. No new weights or independent estimate. Single-model repeat reading adds inference cost and does not detect systematic mistakes.

Playwright used the running local page with controlled OCR for a Crocin 650 mg tablet and genuine local catalog data. The card displayed use, adverse effects and unavailable price, the drawer included links, and the layout fit a 390-pixel viewport. No browser inference claim. The existing backend initially returned 404 on the new product endpoint and requires restart.

### Correction workflow

The focused workspace run passed 52 tests including bare numeric suffixes, strength and form conflicts, rejected empty corrections and explicit selection. Playwright exercised the updated UI with controlled OCR and intercepted lookup responses built from the updated Python handlers. The original reading remained visible, no automatic product choice appeared, explicit selection showed the local manufacturer summary and an unknown correction cleared it. The older listening server gave 404 for both lookup routes. The new live route integration test in browser/reader.spec.cjs requires restarting that server or running in CI.

### Direct development crop comparison

Epoch3, CPU, two threads, one full crop per call encoded with pages.encoded, no layout stage. Compared original RGB, grayscale autocontrast with 1 percent cutoff and a white border of max(2, height // 8) pixels. All three read one of four correctly ignoring case. Azee became Ace and Pan became Pain on every pass. Dolo 650 became Dalo Gso, Dolo Gso and Dalo Gso respectively. Tusq read Tusq, tusq and Tusq. No default processing change or new model. These are reused development crops, not independent accuracy evidence.

Final local rerun passed 175 Python tests with two SWIG deprecation warnings, plus the Node frontend smoke tests. The in-memory HTTP handler test exercises correction and explicit product lookup, incompatible numbers and cross-origin rejection. The dashboard now warns if a running backend lacks the catalog lookup version. The Playwright extension timed out on the live recheck.

### 18 December 2026

The supplied screenshot yielded six groups before the spacing change and three afterward. On manually isolated regions, epoch3 read Capsule, Cild and Zo. The combined name and number produced Cild 2a. Automatic recognition of this handwriting remains unresolved. The correction handler returned one compatible option for the user-provided spelling with a 20 suffix. A synthetic timing-mark test bypassed word inference, and standalone schedule text returned no product. No independent accuracy claim. Final run passed 190 Python tests and the frontend smoke checks. The Playwright extension connection timed out.

### 19 December 2026 • marked list regression

Used the screenshot's reduced page preview locally, masking the green interface outlines for layout diagnostics. The original prescription file was unavailable. On the cleaned JPEG preview the old fallback returned seven proposals, including two header fragments. The new list fallback returned four nonoverlapping row windows with four word crops, also after repeated JPEG encoding. The /api/pages → /api/locate → /api/read handlers ran directly with local epoch3, CPU, greedy word OCR. Readings in order were Ace, Tusq, Pain and Dalo. Only Tusq remained a family-level review candidate. No exact product resolved. This is inspected development evidence with no confirmed labels. No change to weights or claim of better OCR accuracy. The list heuristic can choose the wrong word or miss unmarked entries. Full-line scanning remains available.

The local run passed 215 Python tests with two SWIG warnings. Node smoke checks verified crop coordinates and full-row preservation.

### 19 December 2026 • medicine-only review and decoder comparison

Development diagnostics on the local epoch3 preview, CPU, batch size two,
RGB originals, shared encoder output, no sampling, maximum 32 new tokens.
Reproduce using the README comparison command. The run used an equivalent
temporary driver and the committed reporting function. No new training.
Case-insensitive OCR scores were identical for greedy and three beams.

| Previously seen development inputs | Exact | CER | WER | Direct catalog candidates |
|---|---:|---:|---:|---:|
| Four bilingual page crops | 1/4 | 36.84% | 80% | 1/4 |
| Four RxHandBD practice crops | 4/4 | 0% | 0% | 2/4 |

Both decoders read Ace for Azee, Dalo Gso for Dolo 650 and Pain for Pan.
The resolver returned no candidate for those three readings. It also withheld two
correct short practice readings. The background check passed all eight crops.
These examples cannot establish generalization or full-page accuracy. The probe
measures direct catalog resolution before secondary verification. No change to
model weights, decoding policy or acceptance thresholds was justified.

The four typed instruction regressions in test_instruction_words_stay_out_of_name
extracted the intended name in 0/4 cases before and 4/4 after. The cases address
meal phrases, teaspoon notation and duration separators after a frequency.
This measures parsing given the text. Handwriting errors still affect the result.
The smooth background and gradient test checks that OCR is never invoked on
those two controls. The UI test keeps a header and follow-up text outside the
candidate list and allows review.

221 Python tests passed with two SWIG warnings. The additional decoder probe
test passed separately. Node UI checks passed. Browser test syntax checked.
Playwright extension connection timed out and standalone Chromium failed on
restricted socket operations. Browser behavior remains unverified for this change.

Both decoders yielded zero direct medicine candidates on six rendered text
controls (patient header, return visit, blood pressure, follow-up, date and
fluids). Some raw readings were wrong. These synthetic controls establish
neither a real-page false-positive rate nor an improvement over earlier versions.

### 2026-12-19 • public numbered demo

The Health Copilot demo documented in sources.md was selected for its reference
description, inspected and used for layout development. No independent benchmark.
Both runs used the local epoch3 preview (SHA-256 590659f291831fec610705fc5d444fa165e7db083fb2b36175ecaa43270b101e).
The original backend took 555 s, proposed 11 regions including a merged header
and returned zero candidates. The revised backend took 226 s, proposed three
name regions and returned the following review-required evidence. Timings
include cold loading and concurrent work on a CPU laptop.

| Raw | Catalog output | Remaining issue |
|---|---|---|
| Amodipine | Amlodipine spelling suggestion | missing letter |
| Telmisartan | Telmisartan generic candidate | strength and exact product unresolved |
| Ferrous Ascoribate | Ferrous Ascorbate spelling suggestion | extra letter and missed Folic Acid continuation |

The catalog was expanded after inspection. Do not score these as three correct
identities. No strength, combination or product was confirmed. The heuristic
requires at least three aligned markers and a separated right column. It may
miss other layouts. Use scan all lines and manual review.

Playwright uploaded the demo on the live original server. The duplicate browser
scan was cancelled partway through. The live read endpoint returned the above
raw text for targeted crops. The updated full scan ran separately through
scripts.run_pages.analyze. In a separate Chromium tab, replay of those actual
readings with the new resolver verified two suggestion cards and a sourced
Telmisartan drawer. The live server still used the earlier layout code.
224 pytest checks and Node smoke checks passed.

### 19 December • letter and direction follow-up

See MODEL_CARD.md and docs/character-trial.json for the rejected CTC experiment.
An updated epoch3 diagnostic used the actual Chromium JPEG captured from the
public demo. Numbered crops were run through the local Python application,
including neighboring text. Ferrous Ascoribate generated an optional deletion
at character 14, giving Ferrous Ascorbate. Nearby text contained 100mg and
Folic Acid, followed by an unreliable number. On the second item the model
returned A 0 mg. Zero strengths and split numbers are now unresolved. A
regression also caught a leading decimal being interpreted as a list marker.
No catalog strength was inserted. These are inspected regression examples.

Playwright replayed actual OCR and new local catalog results in a separate
Chromium tab. It verified a labeled Ferrous Ascorbate suggestion, adjacent
Folic Acid, the spelling edit, the example combination effects and the Torque
link. Replaying the new instruction parser response for a manually entered
1-0-0 displayed the tentative three-slot interpretation. This is not a live
end-to-end pass on the new backend. The running server returned 404 on
/api/instruction. The full Python suite passed 238 checks with two SWIG
warnings. Node smoke checks passed. The browser spec was syntax checked.

## Integrated reader release checks

The pre-change local checkout was d466d53, 20 commits ahead of the recorded
remote develop ref. The launch directory was a mirror of the working copy.
The sandbox could neither connect to a local server on port 8000 nor bind
a replacement server. The Chromium extension was available for a fixture
replay. The fixture was an artificial prescription drawn in Canvas and was
used for both screenshots in docs/screens/reader-before-integrated.png and
docs/screens/reader-after-integrated.png. It verified 360, 768, 1280 and
1440 pixel widths without horizontal overflow, the mobile switch, 150%
zoom, and keyboard opening of the detail drawer. It used controlled
candidate output and does not establish live upload or OCR correctness.

A fresh real CPU probe exercised the application decoder on the same four
previously inspected page crops (Azee, Dolo 650, Pan, Tusq). It loaded
medicine_ocr_best by its verified b389ddf… digest. Greedy and first beam
each got 0/4 raw exact, CER 89.47%, WER 100%. No emitted alternative was an
exact reference match. Peak process memory was 594,292 KiB. The earlier
epoch3 comparison on these same four crops is reported above. The smaller
checkpoint and three-beam search provided no basis to change defaults.

Layout alone on the local public demo, 1024 × 1536 pixels, returned three
name boxes and ten nearby evidence strips in each version. This intake has
only one page and no independent cohort. It cannot measure recognition
generalization, review precision or prescription completeness. The single
page is development evidence and is excluded from final research gates.

The focused regression suite covers fractional slots, week days, durations,
concentration, quantity, digit conflicts, source revisions, coordinate
rotation, exposure of unknowns, and a PDF rejection check. A concurrent
run hit a Poppler wall timeout. Twelve focused checks passed on rerun,
including the PDF case. No representative confidence calibration was run.
The 200 item group minimum and precision, coverage and recall gates are
unmet. No trained region detector, new fine-tuned weights or approved
national catalog import was delivered in this update.

### Full-page development run and final checks

The seeded runner completed one public demo with seed 47. The fresh
before-run received SIGTERM before persisting a report. The archived
comparator and updated result refer to identical image bytes
(b08e759bdb7c598033f2914f1dbdd0b8f1bf3ec2a9aa2c4c6031ba91d0fee217)
and the same epoch3 weights. On the three **primary name crops**, both
runs had raw exact 1/3, CER 5.26% and WER 50%. The exact name was
Telmisartan. Amlodipine and Ferrous Ascorbate both needed spelling review.
Three of three names were present as generic output or suggestions.
This descriptive review count excludes complete product and combination
accuracy. No product was accepted by the research policy.

The updated run captured 5 mg, tentative once-daily text, a malformed
Telmisartan strength and a separate Folic Acid continuation with an
unreliable number. Context retained under the proposal is still
review-required. This page failed complete-medication and instruction
correctness. The archived run did not export context OCR. It cannot be
used for an instruction extraction improvement estimate.

Archived elapsed time was 225.9 s with peak RSS 1,784,248 KiB. Updated
elapsed time was 875.2 s with peak RSS 1,755,368 KiB. The elapsed values
include cold load, context work and different concurrent CPU load.
One inspected page cannot characterize production p50, p95 or a speed
regression in isolation. The smaller checkpoint probe took 298.6 s
including cold load, then 11.9, 11.6 and 15.3 s on the next crops.
Private outputs are not committed. The local public demo comparison
exports are outputs/integrated-demo-archived.json and
outputs/integrated-demo-updated.json.

The resource-bounded suite passed 255 tests with the standalone real
encoder-backprop test deselected. The editor display tests used
controlled responses and no live Python socket. The GitHub read connector confirmed the remote commit. Shell push could not
resolve github.com. The connector returned HTTP 403 for creating the
repository tree, so the local develop commits are available in a verified
Git bundle.

The 255-test run deselected the real encoder loss test. Running the loss
alignment file separately passed all three tests, including that case.
Taken together, these runs cover 256 distinct Python tests. Local versions
were Python 3.13.18, PyTorch 2.15.0+cpu, Transformers 5.24.1,
Pillow 12.3.0, NumPy 2.5.5, RapidFuzz 3.14.7 and pytest 9.2.0.
