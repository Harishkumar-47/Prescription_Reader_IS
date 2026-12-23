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
