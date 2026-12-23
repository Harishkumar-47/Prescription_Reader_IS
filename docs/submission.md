# Local review rehearsal

Based on develop 655eaf2. Selected form review and asynchronous reading files were ported from 96e39bc. The detector remains the develop fallback. There is no new OCR model. Treat this as a development rehearsal with known failures.

## Start from the project directory

```bash
cd ~/Projects/Doctor_Prescription/submission
export OMP_NUM_THREADS=2 MKL_NUM_THREADS=2
../.venv/bin/python app.py --port 8003 --model-dir ../models/epoch3 --preload-model
```

Open http://127.0.0.1:8003 after the terminal reports readiness. Only use authorized de-identified fixtures. Do not preload another instance during the benchmark. Stop the app before starting a benchmark on an 8 GB laptop.

## Three-minute review script

Rehearse first. Allow additional time for inference, especially cold start. Have a completed run available and label it as such if the live run exceeds the slot.

1. **0:00–0:50** Upload the existing cropped practice image 05.jpg from the parent test_images folder. Use Read single crop. Compare the handwriting and original transcription. A generic name alone cannot establish a brand.
2. **0:50–1:50** Open a previously processed crop with an independently documented formulation. Show raw OCR. If the transcription is wrong, enter the reference spelling in Correct transcription and explicitly identify this as a human correction. Choose a specific variant only where the source supports it. Show the dated sources, uses and adverse effects. If only the name is labeled, leave the variant unresolved. No verified current pack price is bundled.
3. **1:50–3:00** Use the synthetic page generated below. Demonstrate the result overlays, collapsed other text, manual recrop, and cancellation. If whole-page inference is slow, demonstrate Analyze selected list on the middle entries. Explain missed or incorrect lines. Saving to history is optional.

## Reproduce

```bash
cd ~/Projects/Doctor_Prescription/submission
export OMP_NUM_THREADS=2 MKL_NUM_THREADS=2
../.venv/bin/python -m pytest -q
node tests/frontend_smoke.mjs
../.venv/bin/python -c 'from scripts.submission_probe import fixture; fixture(True).save("/tmp/reader-page.png"); fixture(False).save("/tmp/reader-entry.png")'
../.venv/bin/python -u scripts/submission_probe.py --model-dir ../models/epoch3 --handwriting ../test_images --full
```

The probe uses DejaVu Sans and the local application dispatcher. It prints raw text. Use only the documented practice files. Whole mode presents the whole entry to a word model as a diagnostic. Split mode uses the standard word splitter. PDF and browser rendering are separate checks.

For the browser suite the repository Playwright config expects .venv inside the checkout. With the shared parent environment and Node installed, run the following locally. No application npm server is needed.

```bash
test -e .venv || ln -s ../.venv .venv
npm install --no-save --package-lock=false @playwright/test
npx playwright install chromium
npx playwright test --project=chromium
REAL_MODEL="$PWD/../models/epoch3" REAL_CROP=/tmp/reviewed-crop.json npx playwright test --project=chromium -g 'real single crop'
```

Use a private JSON label file only for a permitted independently reviewed crop. Example schema for a hypothetical fully written line follows. Replace the path and expected values from independent labels before testing. The existing name-only Dolo fixture does not establish the form.

```json
{"image":"/absolute/path/to/authorized-crop.png","sha256":"590659f291831fec610705fc5d444fa165e7db083fb2b36175ecaa43270b101e","raw_text":"Dolo 650 mg tablet","fields":{"strength":["650 mg"],"form":["tablet"]},"candidate":"Dolo","status":"candidate identified","product_id":"in-dolo-650","use_fragment":"manufacturer lists","effect_fragment":"severe allergic reactions"}
```

## Evidence boundaries

- Synthetic page truth at y=300,490,590 includes two named medicines and one unresolved entry. Distractors are clinic, patient, timing and footer. All branches proposed the same seven bands. Region recall 3/3 by vertical containment, four nonmedicine proposals. This counts proposed regions before text routing. No real handwriting detection gain has been established.
- Two verified remote side tips were 267490e and 7fb1aa5. Comparisons ran in the available local worktrees, including local edits on photo and the two additional form commits. Develop and the integration worktree were separate.
- Clinical coverage is limited to the bundled records. The adult paracetamol adverse effect summary for Dolo uses [NHS adult paracetamol guidance](https://www.nhs.uk/medicines/paracetamol-for-adults/), reviewed March 24, 2026. This UK ingredient information is labeled separately from the Indian source for product use. No purchase links are asserted.
- Never treat exact string equality, character similarity, or user selection as professional verification. No new training, calibrated confidence, writer-disjoint evaluation or clinical validation was performed.

## Development runs on 23 December 2026

Intel Core i5-10210U, 7.6 GiB RAM, CPU with two OpenMP and MKL threads. Tests overlapped the probe and the host used swap. No speedup can be inferred from these elapsed seconds. Python dispatch ran without a browser because loopback binding was denied. Both extension connection and standalone Chromium failed. No visible-result time was measured.

| Input | Develop default | Integration default | Whole diagnostic |
|---|---|---|---|
| Printed Crocin 650 mg tablet | crocin 650 Injection Tablet, 464.65 cold | same, 64.14 warm | Croving5omgtablet, 634.87 cold |
| Handwritten Dolo 650 | Dalo Bio, 37.39 | same, 31.30 | Dalo Gso, 19.19 |
| Handwritten Paracetamol | Paracetamol, 59.55 | same, 45.82 | Paracetamol, 30.87 |
| Handwritten Tusq | Tusq, 45.23 | same, 37.23 | Tusq, 30.04 |

The practice JPEG was decoded and PNG-encoded for integration. Ignoring case, handwriting exact matches and suggestion coverage were 2/3 on both branches, CER 4/23 (17.39%). Both proposals were correct at ingredient or family level. No full variant labels were available. Printed exact 0/1, CER 9/20 split and 6/20 whole. Both modes abstained. Whole decoding stays optional.

Integration application initialization took 4.03 seconds. Warm page probe on the synthetic image used these regions in order. The 17.41 second locate measurement happened before loading weights. Detector proposals were identical across branches. The same synthetic page on develop, local form and local photo returned in 6.28, 8.17 and 1.03 seconds respectively, in separate processes under variable load.

| Expected | Actual | Warm read seconds |
|---|---|---|
| CLINIC | cl Nex c | 43.323 |
| Patient: Example | patient example | 27.686 |
| Tab. Crocin 650 mg | Tablet crocin 650 Injection | 57.806 |
| 1-0-1 | I-o-1 | 24.708 |
| Tab. Calpol 500 mg | Tablet Calrol 500 Injection | 48.350 |
| Cap. Q??t | Capsule Azizt | 46.090 |
| Clinic hours | c inic nours | 60.676 |

Combined detection and warm read times sum to 326.04 seconds, excluding UI and load. Name/product proposals 0/3, resolved named items 0/2, distractors proposed as medicines 0/4. Unreadable identity was kept unresolved. Header, schedule and footer OCR errors can still create extra review regions. No tuned response for these images was added.

284 Python tests and four subtests passed in the main run. Subsequent focused runs also passed manual multi-line rejection, partial name search, source restrictions and correction followed by variant lookup. Node smoke checks passed. Real and mocked Playwright suites remain unverified.
