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

## Live Chrome follow-up, 23 December 2026

The following run supersedes the earlier browser availability limitation for these checks. Playwright connected to the user's Chrome extension with the real Python server on port 8003. The app loaded the epoch3 checkpoint with SHA-256 590659f291831fec610705fc5d444fa165e7db083fb2b36175ecaa43270b101e. The test fed the eight authorized development crops through the browser file input and Read single crop. References were withheld from the app. A separate trial sent contrast-stretched copies with white padding, single-name mode and three beams through the same server. This combined trial cannot isolate the effect of preprocessing from decoding. It did not change the model.

| Label | First OCR | First result seconds | Contrast OCR | Contrast seconds |
|---|---|---:|---|---:|
| Azee | Ace | 152.00 | Ace | 85.14 |
| Dolo 650 | Dalo Bio | 30.48 | dolo 6so | 27.54 |
| Pan | Pain | 17.03 | Pain | 31.77 |
| Tusq | Tusq | 41.78 | tusq | 55.41 |
| Paracetamol | Paracetamol | 45.59 | Paracetamol | 64.73 |
| Napa | Napa | 20.23 | Napa | 22.19 |
| Ace | Ace | 17.49 | Ace | 33.60 |
| Alatrol | alatrol | 36.50 | alatrol | 66.37 |

The first crop included remaining checkpoint load time. First-result times include polling. The first pass took 361.08 seconds summed across reads. The seven warm reads had median latency 30.48 seconds. The contrast trial took 386.75 seconds. Case-insensitive raw exact match stayed 5/8. Character edits decreased from 7/44 to 5/44 and word edits from 4/9 to 3/9. Primary name suggestions covered 3/8 (Tusq family, Paracetamol ingredient, Alatrol name). All three were correct at those respective levels. Azee appeared in the alternative sequence list, increasing candidate recall to 4/8. Ace and Napa remained under the short-name guard. Pan and Dolo 650 were not recovered exactly. Neither the raw results nor the candidate lists establish independent test performance. No exact formulation ground truth was available in these eight crops.

The browser experiment used the live API before adding the dedicated optional comparison control. Do not interpret the experiment as a browser pass for the entire updated branch. The ordinary automated Playwright suite is separate. An added real regression test will fail on OCR mismatches and writes a local test result report. Run from the checkout with the Playwright setup above.

```bash
EXPECTED_MODEL_SHA=590659f291831fec610705fc5d444fa165e7db083fb2b36175ecaa43270b101e \
REAL_MODEL="$PWD/../models/epoch3" PRACTICE_DIR="$PWD/../test_images" \
npx playwright test browser/practice.spec.cjs --project=chromium
```

### Follow-up on the live review controls

Chrome with Playwright on port 8003, using the same checkpoint, repeated 01.png through Read single crop. Try a second reading produced Ace again with Azee as an alternate beam. Compare spelling copied Azee to the correction field. Original OCR remained Ace and the product selection stayed empty. This is a review aid. It did not correct the primary transcription.

The real browser run of the generated clinic page reached the first visible result after 26.277 s and finished after 265.904 s. The first medicine line arrived at 113.133 s. The seven proposals included all three expected lines and four extra regions. The timing line now read 1-0-1 and went to schedule review in 0.819 s between observed results. Other raw strings matched the earlier warm table. Automatic named products remained 0/2. No distractor received a confirmed product. This run predates the final change to shadow splitting.

A reviewer entered the printed fixture text Tab. Crocin 650 mg. The drawer withheld uses until explicit selection of Crocin 650 mg tablet. After selection it displayed the use, a reaction warning, NPPA and manufacturer links, and Current price unavailable. The card retained the original contradictory OCR. The chosen record persisted on reopening at 360, 768, 1440 and 1280 CSS pixels with no horizontal overflow in the body or drawer. These were Chrome viewport checks on desktop. The change was human-assisted. The handwritten exact formulation pass condition is still unmet.

On the separate local synthetic layout 09_synthetic_multi.png, the fallback split the top of the F in Fexo into another region. Restricting the local shadow mask to tall bands with evidence of multiple rows changed intact single-box words from 5/6 to 6/6 and total proposals from eight to seven. The heading remains an extra proposal. This was a detector-only check, with no OCR accuracy inferred. A generated thin-stroke regression reproduced the failure before the fix.

Final local checks passed with 291 Python tests, four subtests and two deprecation warnings. Node smoke tests passed. The Playwright extension checks above used the running application. The standalone Playwright runner was unavailable in this checkout.

### Synthetic six-line sheet, 23 December 2026

Offline application dispatch used the original 09_synthetic_multi.png with the local epoch3 SHA above, two CPU threads, an isolated database and default decoding. The browser session ended before the initial scan could be collected. This rerun evaluated the application directly. Seven regions covered six medicine lines and a heading. The heading produced no candidate. Name-only raw OCR matched Aceta, Alatrol, Baclofen, Fexo, Azithrocin and Esoral (6/6, zero character and word errors). Five of six received a name suggestion. Fexo required review under the short-name guard. There were no variant labels or confirmed products. These synthetic examples cannot establish handwriting accuracy or a gain over an earlier model.

The heading took 459.90 seconds including first load. The six regions took 38.15, 38.82, 46.72, 18.98, 51.56 and 37.48 seconds, respectively. Stop the offline run before preloading the browser server on a low-memory machine.

## Numbered lists and difficult photo sections

Generate a repeatable twelve-name layout test in the checkout. The destination must be a new file.

```bash
../.venv/bin/python scripts/long_list_fixture.py /tmp/practice-list.png
```

The headings and notes are distractors. On this generated PNG the previous fallback proposed 46 regions. The updated numbered detector located all 12 name regions, including the two-digit item numbers. Generated lists with 3, 8, 12 and 18 rows also yielded one name box per entry and kept separate strength and instruction strips. These checks cover layouts only.

The existing three-entry demo failed because a width check ruled out the numbered detector on landscape crops. The revised detector yielded 3 rows instead of 16 regions on the same 1000 by 736 medicine section. Playwright passed those new boxes to the live reader using the original browser canvas and private epoch3 model. The first row returned Amodipine with an Amlodipine spelling suggestion. Telmisartan was exact. The last primary and padded readings disagreed, so suggestions were withheld. No change to the agreement rule. Restricting vertical bounds further gave the same three outcomes and was dropped. No dosage accuracy was measured.

Six private photos were evaluated using de-identified sections, excluding personal details. The 31 manual text boxes were development references for geometry, not independent labels or a count of true medicines. At intersection over union 0.5 using scripts.page_metrics.pair, the previous detector overlapped 1/31 boxes (44 proposals). The revised detector overlapped 11/31 (42 proposals). The change came from two lists with repeated left-margin markers. Four sections saw no gain. Some names and suffixes extend beyond these word crops. Each such crop has its original row and a fragment warning. Explicit product selection on a fragment requires a transcription review. Use Include unmarked lines or manual selection for missed entries.

Tests used Playwright with the local browser and original OCR server. The revised Python detector ran separately on the same inputs. The application needs a restart for the new catalog and detector. The new model-free detector, updated catalog and spelling suggestions do not constitute a trained recognition model. No private photos or labels are part of the repository.

### Browser results and recorded-output replay

Playwright used the real epoch3 reader on port 8003 with the prior catalog. The local revised detector supplied the boxes for the new 12-name sheet. The input was synthetic text in DejaVu Sans, not a held-out handwriting test. All names below were defined before OCR. The model, weights and matching thresholds stayed the same. The updated catalog was checked by replaying the recorded OCR strings and the actual padded readings through the Python review logic. This isolates the catalog change and is not a full browser run on the restarted server.

| Name | Raw text | Original candidate | Revised review candidate |
|---|---|---|---|
| Metformin | Metfornin | — | withheld on disagreement |
| Atorvastatin | Atorastatin | — | Atorvastatin |
| Levothyroxine | Levothyroximee | — | Levothyroxine |
| Amoxicillin | Amoxicilin | — | Amoxicillin |
| Losartan | Lasartan | — | — |
| Cetirizine | Cefrizine | — | — |
| Amlodipine | Amodipine | Amlodipine | Amlodipine |
| Telmisartan | Telmisartan | Telmisartan | Telmisartan |
| Paracetamol | Paracetamol | Paracetamol | Paracetamol |
| Baclofen | Baclofen | Baclofen | Baclofen |
| Folic Acid | Fo inc Acid | — | — |
| Azithrocin | Azithrocin | Azithrocin | Azithrocin |

Case-insensitive exact OCR 4/12. Character errors 11/123. Expected name in review candidates 5/12 before and 8/12 in replay. Before secondary checks the catalog alone produced 9/12. The padded Metformin reading disagreed with the first transcription. Product-level accuracy cannot be measured from these labels.

On the six de-identified WhatsApp sections Playwright used the local API with the earlier catalog. Twenty-nine of 31 manually selected regions produced text, two triggered the multiple-line warning and none produced a candidate. The ten new word boxes on the two affected photos were also read by the running checkpoint. None yielded candidates on that catalog. The updated reference list can retrieve additional related names offline, but there are no independently confirmed labels and no basis to count those as correct. No supervised training or clinical validation was performed.

## Development comparison of line readers

Use one authorized, de-identified horizontal line per file. Keep private
files and their JSON manifest outside Git. Use a JSON list with one object
like the following per independently transcribed line. Supply the actual file
SHA-256 and literal transcription, including numbers and punctuation.

```json
[{"image":"example.png","text":"Example 50 mcg","sha256":"REPLACE","authorized":true,"deidentified":true,"reviewed":true,"split":"development"}]
```

Stop the server first to conserve laptop memory. Run separately with the
same manifest. Only run the second command after obtaining permitted local
safetensors, processor, tokenizer and configuration for the line checkpoint.

```bash
export OMP_NUM_THREADS=2 MKL_NUM_THREADS=2
../.venv/bin/python scripts/line_probe.py ../private/lines.json ../models/epoch3 --unit word
../.venv/bin/python scripts/line_probe.py ../private/lines.json ../models/khedim --unit line --beams 4 --tokens 64
```

The probe compares the current word splitter and raw greedy decoding against
whole-line decoding on the same images. It reports case-folded exact line
match, CER, WER, digit/unit disagreements, possible truncations and elapsed
inference time excluding load. Blank and failed segmentations count as empty
predictions. A long generated line can still be an incorrect reading. Verify
the manifest hash matches across reports. This development check does not
assess the page detector, independent doctors, or product selection. No text
is sent to a remote API or included in the aggregate output.

## Local Playwright rehearsal, 24 December 2026

Intel Core i5-10210U, about 7.6 GiB RAM, CPU, two OpenMP and MKL threads.
The running API reported epoch3, SHA-256
`590659f291831fec610705fc5d444fa165e7db083fb2b36175ecaa43270b101e`.
No model was trained or swapped. Tests used local development inputs.

* The three-entry practice section gave three list proposals. The first name
  appeared at 309.7 s including loading, the last at 424.4 s. Total with the
  nearby directions was 844.2 s. Two review suggestions had working drawers
  with uses, effects, source links and unavailable current price. The third
  had conflicting readings. This is too slow for a three-minute cold demo.
* The 12-name synthetic page produced 12 regions. After warmup the first
  result appeared at 43.6 s and the last at 443.3 s. On-demand instructions
  issued zero context calls. Raw exact 4/12, 11/123 character errors.
  The expected name was in the candidates array on 8/12 lines, up from
  5/12 with the earlier catalog. A separate related reference on a
  disagreement was excluded. Chrome opened a completed card during
  processing at desktop size and at 360 px with no horizontal overflow.
* Six de-identified photo sections were loaded together. The running
  pre-patch detector returned 5, 9, 13, 13, 7 and 6 regions respectively
  in 1,961 s including OCR. All 53 yielded some text. Only one returned a
  candidate. No product was resolved. These regions include non-medicines.
  Unknown medicine count and no confirmed transcriptions preclude accuracy,
  false-positive or recall claims. No corrections were entered.
* New Python detector boxes were passed to the browser reader on the same
  source canvases for two sections. These were separate probes because the
  running Python server predated the changes. On eight crops, greedy
  returned 0/8 nonempty candidate arrays. Enabling three beams alongside
  greedy returned 1/8. This extra suggestion has unknown correctness.
  Replaying that response in the updated Chrome drawer preserved the
  alternate reading and left selection empty. The restarted full backend
  including truncation guards still needs local verification.

Target-word overlap measured with scripts/page_metrics.py on development
regions before and after the two localized fallbacks. Reference rectangles
were chosen visually for debugging. They are not identity labels or an
independent benchmark.

| Layout | IoU ≥ 0.5 before → after | Mean best IoU before → after |
|---|---|---|
| Offset numbering, generated | 0/5 → 5/5 | .293 → .630 |
| Offset numbering, photo section | 0/5 → 5/5 | .074 → .624 |
| Clipped dashes, generated | 1/3 → 3/3 | .444 → .745 |
| Clipped dashes, photo section | 0/3 → 3/3 | .285 → .742 |

The new masks can omit unmarked lines. Inspect the whole page and rerun
with Include unmarked lines when needed. Strong crop overlap can still
produce wrong letters or a missing product. The local test run passed 312
Python tests and four subtests. The Node smoke suite also passed after the
drawer change. No calibration or clinical validation was performed.

## Automatic retry check

The single-crop and page flows now retry eligible unresolved names on a
padded contrast copy after producing first-pass results. The drawer keeps
manual tools optional. The second reading cannot select a product.
For a lone exact alternative without general information, the reader checks
the local catalog for a matching brand and links only its identity sources.
A prefix hit alone cannot supply a name, formulation or price.

On the previously inspected 01.png development crop the local epoch3
checkpoint returned Ace (89.8 s including load) and then Ace with Azee
among the beam alternatives (35.3 s). The test called the local Python
dispatch with a NumPy/Pillow reproduction of the browser contrast transform.
Replaying both results and the actual catalog response in the Node DOM
harness displayed Possible · Azee and the NPPA identity link, preserved Ace
and left selection unset. This is one reused case. No accuracy gain or
calibrated probability can be inferred. The Chrome extension timed out and
local browser sockets were unavailable, so the updated Playwright scenario
has not run. The Node suite and 28 focused Python tests passed.

### Follow-up live browser retry

Playwright subsequently reconnected to Chrome on port 8003 with the same
epoch3 fingerprint and frontend b6cfed7. Read single crop on 01.png made
two real /api/read requests without a typed name. Original and contrast
greedy outputs were both Ace. The alternate beam supplied Azee and the
card showed Possible · Azee. At desktop and 360 px widths the drawer
showed the NPPA identity link and unavailable confidence. At 360 px the
body fit the viewport. The optional spelling input was hidden. Opening
View reference retained the original Ace with no correction, product or
selection. There was no confirmed formulation, clinical information or
current price for this ambiguous reading. This supersedes the connection
limitation for this one live check only. The full browser suite was not run.
