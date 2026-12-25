# Prescription Reader Information System

The existing stack remains **Python http.server**, **SQLite**, **PyTorch + Transformers TrOCR**, and plain **HTML/CSS/JS** with Canvas cropping.

## Read a prescription

Use a current desktop browser. Install Linux Poppler (pdfinfo, pdftoppm, pdftotext) and util-linux (prlimit) for local PDF rendering. Use JPEG, PNG, WebP or an unlocked PDF, up to 8 MiB per file, 16 megapixels per image and six pages total. Camera capture depends on the device file picker. No upload is sent to a third party. The word recognizer is experimental for Latin-script text only.

1. Choose files, drop, paste or use the camera. Check the preview and rotate if necessary.
2. **AI Scan** tries the optional detector, then proposes dark text lines if no detector boxes are available. Expect extra regions and misses. Add a region manually by dragging on the preview or editing pixel coordinates.
3. Each crop runs through local TrOCR. A PDF layer is checked for agreement with rendered OCR inside the region. It cannot supply a medicine or instruction independently. Only literal, same-line instruction patterns are shown. Review all abbreviations.
4. Select a candidate to highlight the crop and view source-backed details. Correct the text or recrop it. The system does not confirm a medicine, choose a formulation from a family name, or calculate a patient dose. Prices are unavailable unless a reviewed pack observation exists.

See [current coverage](MODEL_CARD.md), [scope matrix](docs/requirements-matrix.md), [design](docs/architecture.md), and [sources](docs/sources.md).

## Run

Development changes are maintained on `develop` in [Harishkumar-47/Prescription_Reader_IS](https://github.com/Harishkumar-47/Prescription_Reader_IS). `main` is reserved for the final integrated version.

For a fresh checkout:

```bash
git clone https://github.com/Harishkumar-47/Prescription_Reader_IS.git
cd Prescription_Reader_IS
git switch develop
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python -r requirements.txt -r requirements-dev.txt
```

Model weights and raw datasets are not committed. Before starting recognition, copy the existing `prescription_ai_model.zip` into the project root, or restore its extracted model files to `models/medicine_ocr_best`. The original checkpoint archive is larger than GitHub's normal file limit; keep model exports separately. Local SQLite records, credentials and browser logs are also excluded. Tests use small fixtures and do not require the private local model archive.

```bash
cd /path/to/Prescription_Reader_IS
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python app.py
```

Open **http://127.0.0.1:8000**. No Flask/Django or external database server is needed. Keep the terminal running. This is a loopback-only local development server.

For a fresh CachyOS/Arch installation:

```bash
sudo pacman -S --needed uv
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python torch --index-url https://download.pytorch.org/whl/cpu
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python app.py
```

CPU inference works; CUDA is used if available. Model and processor files are extracted from `prescription_ai_model.zip` to `models/medicine_ocr_best`. Installed recognition loads checkpoint files locally without contacting Hugging Face.

The interface can start without a checkpoint and shows that reading setup is needed. Recognition remains disabled until a local model is installed and the server is restarted.

To install and test the expanded export alongside the original checkpoint:

```bash
.venv/bin/python scripts/prepare_model.py --archive /path/to/expanded_ocr_candidate.zip --destination models/medicine_ocr_candidate
.venv/bin/python app.py --model-dir models/medicine_ocr_candidate
```

The installer accepts the original `medicine_ocr_best/` layout and the expanded `model/` or `best_model/` layout, including BART vocabulary/merges and safetensors shards. It validates paths and required files before an atomic replacement. Replacing an existing incomplete directory requires `--force`; use a new candidate destination to preserve the original model. Medical information remains an independent local database lookup.

## Run it on any machine, free (one command)

Anyone can run the accurate reader for free. The Gemini free tier is **per Google account**, so each person uses their **own** free key (never share one) from https://aistudio.google.com/apikey — no card, no GPU.

**Getting the free key** (open [AI Studio API keys](https://aistudio.google.com/apikey), accept the terms with **Continue**, click **Create API key**, then copy it):

![How to get a free Gemini API key](docs/get-free-gemini-key.gif)

```bash
git clone https://github.com/Harishkumar-47/Prescription_Reader_IS.git
cd Prescription_Reader_IS && git switch develop
./setup.sh      # makes the env, downloads the catalog, asks for YOUR free key, launches
```

`setup.sh` is for vision mode and installs only Pillow, rapidfuzz and numpy (no PyTorch). The steps it runs are spelled out below if you prefer to do them by hand.

## Higher accuracy: hosted vision OCR and the expanded catalog

Two independent changes raise end-to-end "find the medicine" accuracy. Use either or both.

**1. Vision OCR engine.** Hosted vision is optional. In this mode AI Scan sends all pages to the configured third-party API. Crop Scan sends the selected region, which defaults to the whole preview until you drag a smaller box. Use only authorized, de-identified inputs. For private material use a local checkpoint with hosted vision disabled.

```bash
# FREE — Google AI Studio key (https://aistudio.google.com/apikey), no card, no GPU.
export PRESCRIPTION_VISION_PROVIDER=gemini GEMINI_API_KEY=...
.venv/bin/python app.py --vision                       # or PRESCRIPTION_VISION_OCR=1
# If the default model id errors, pass the current flash model from AI Studio:
.venv/bin/python app.py --vision --vision-model gemini-3.5-flash-lite

# Anthropic (paid). Any vision-capable model id works.
export PRESCRIPTION_VISION_PROVIDER=anthropic ANTHROPIC_API_KEY=sk-...
.venv/bin/python app.py --vision --vision-model claude-opus-5-6

# Any other OpenAI-compatible endpoint (another vendor, or a local gateway).
export PRESCRIPTION_VISION_PROVIDER=openai OPENAI_API_KEY=... OPENAI_BASE_URL=https://...
.venv/bin/python app.py --vision --vision-model gpt-4o
```

The free Gemini tier has rate limits (check [the pricing page](https://ai.google.dev/pricing)); for a few prescriptions at a time they are generous.

The reading is still an unconfirmed possibility, reviewed exactly like a local reading. No clinical claim is made.

**Two scan modes.** Choose Upload prescription or Open camera. After preview, AI Scan reads all pages sequentially. For Crop Scan drag around one entry, then choose Scan selection. A successful hosted crop replaces the displayed report. A failed scan keeps previous readings and displays an error. Check the page for missed entries. Each result card displays available sourced uses automatically. Click a medicine for its reported form, strength, instructions and additional reference details. The vision API transcribes the document. The drawer uses curated product records first. For a compatible single-ingredient match with missing clinical details, it can request a U.S. label through openFDA and link to the full DailyMed label. The external lookup uses the catalog ingredient and dosage form. Prescription text, images, and patient information are excluded. Indian prices come from the local catalog. For a close spelling with compatible observed strength and form, the drawer can show sourced uses under an explicitly unconfirmed candidate. A matching catalog name alone cannot establish a formulation. Unclear readings can be recropped without typing a medicine name.

**2. Expanded medicine catalog.** The curated `data/medicines.csv` holds only ~80 names, so most real medicines abstain even when read correctly. `scripts/expand_catalog.py` downloads the MIT-licensed [Indian Medicine Dataset](https://github.com/junioralive/Indian-Medicine-Dataset) (~250,000 products) and writes `data/india_medicines.csv` (git-ignored). On the next start `app.py` merges it with the curated list (curated entries win on a name clash). Only names and a clean single-salt alias are kept; strengths, prices and all clinical fields are dropped. A name match stays a possibility to confirm.

```bash
.venv/bin/python scripts/expand_catalog.py   # ~250k names; restart the app
```

## Measure accuracy on 20 real crops

`scripts/get_sample_prescriptions.py` builds a 20-image labelled set from the public Kaggle handwriting dataset (needs `requirements-data.txt` and a Kaggle token; images are git-ignored and not redistributed here). `scripts/evaluate_samples.py` then runs the active engine over them and reports read-exact, matched and mismatched rates.

```bash
.venv/bin/python scripts/get_sample_prescriptions.py
PRESCRIPTION_VISION_PROVIDER=gemini GEMINI_API_KEY=... \
  .venv/bin/python scripts/evaluate_samples.py data/sample_prescriptions --output outputs/samples.json
# score a local TrOCR checkpoint instead:
.venv/bin/python scripts/evaluate_samples.py data/sample_prescriptions --model-dir models/epoch3
```

Matching and lookup use the merged catalog but never run during the raw reading, so a large name list cannot inflate the read-exact rate.

## Private history and administration

Sign in or create an account on the landing page to open the reader. History and Profile appear in the navigation after sign-in. Use Save and exit to store text privately and open /history. New prescription clears the current review without saving.

Use the name and password you chose when creating the account. Existing accounts can sign in with their original login name or a unique full name saved in their profile. Registration names are unique and case-insensitive. Editing your profile name preserves your original sign-in name. Password reset is unavailable.
Profile fields for full name, phone, email, doctor details and treatment name are optional. They stay in local SQLite and are excluded from scan requests.
 Leaving the reader clears unsaved work. /history lists the owner's saved items and corrections. Delete a record to remove its items and correction history. The local /doctors directory never lists patient records. Old prediction images and records remain on disk. Public review and training-export endpoints are disabled. No history or correction grants training permission.

Only the machine operator can promote an existing account. Run this from the app directory. Promotion signs the account out. Sign back in to use /admin to maintain local doctors or enable and disable curated products and sources.

```sh
.venv/bin/python scripts/reference_admin.py promote username
.venv/bin/python scripts/reference_admin.py sync /private/reviewed.json EXPECTED_SHA256
```

The offline sync accepts a reviewed file or HTTPS URL matching the schema in data/india.json. Verify the expected digest independently. Each price needs product, source (type "price observation"), category (MRP, retail, ceiling or scheme), currency INR, positive amount and quantity, pack unit, retrieved ISO date, availability (available or unavailable), optional effective and expires dates. Run updates separately from guest uploads. A conflict aborts the transaction and records a quarantine digest. No vendor contract is assumed. Restart after changing bundled seed data. Do not expose this loopback service publicly.

## Medicine names and database-only information

`data/medicines.csv` is the legacy name reference. Structured Indian candidates come from data/india.json. Its columns are:

```text
medicine_name,generic_name,ingredients,uses,dosage,precautions,source
```

The initial bundle retains all 78 MEDICINE_NAME labels from the existing checkpoint export. That export omitted GENERIC_NAME. Three sourced example pairs from the same dataset are in `data/reference_seed_labels.csv`; other generic mappings and all clinical fields are intentionally empty. This is a small reference list, not a complete drug directory. Generic names are added as independent matching names.

Import the original label files to supply their full available brand/generic mappings:

```bash
.venv/bin/python scripts/import_medicines.py --labels /path/to/Training/training_labels.csv /path/to/Validation/validation_labels.csv /path/to/Testing/testing_labels.csv
```

The importer reads MEDICINE_NAME and GENERIC_NAME, rejects conflicting generic mappings, and never generates clinical fields. Names originate from [Doctor’s Handwritten Prescription BD](https://www.kaggle.com/datasets/mamun1113/doctors-handwritten-prescription-bd-dataset); each seed pair has source provenance. General clinical OCR words are not automatically trusted medicine names.

On startup the CSV is loaded into SQLite's `medicine_reference` table. Only explicitly supplied clinical fields with a source populate `medicine_information`. Information is retrieved after matching with an exact normalized-name SQL lookup. Missing fields are omitted; no available information displays **no information available**. A generic-name mapping is dataset metadata, not an indication or patient-specific dosage recommendation. Curated DB facts persist across restarts unless replaced by explicit CSV information.

User notes and reviewed OCR labels do not authorize new matches. Curate the CSV and restart to extend the trusted reference. Review readings with a qualified professional before medication decisions.

## Matching configuration

`prescription/matching.py` exposes `MATCH_THRESHOLD = 90.0`, `MIN_MATCH_MARGIN = 5.0`, and `SHORT_NAME_LENGTH = 3`. Similarity is RapidFuzz full-string similarity on a 0–100 scale. Case, Unicode width and whitespace are normalized; internal punctuation, word order and strengths are preserved. Short names require exact spelling. Near-ties abstain even above the threshold. Substring/token-set matching is deliberately avoided.

```bash
PRESCRIPTION_MATCH_THRESHOLD=95 .venv/bin/python app.py
```

Examples: Ketotabf can match Ketotab; Atrizine can match Atrizin. Garbage, ambiguous readings and an empty reference list abstain. Similarity is **not OCR confidence**. A matcher cannot detect when OCR substitutes another perfectly spelled real medicine. Consequently, even an exact match is presented as a possible medicine requiring confirmation. Perfect recognition is not promised.

## Optional region detector

No trained detector weights are bundled or claimed to have been trained. Manual cropping works without its library, weights or a GPU.

Use a full-page prescription dataset with medicine-name bounding boxes and prescription/writer-disjoint train/val/test partitions in YOLO format. Its YAML must define exactly one class: `medicine_name` or `medicine`. Word-crop labels do not supply boxes. A candidate is the [200-page Mendeley dataset](https://data.mendeley.com/datasets/k62rfd23kz/2), CC BY 4.0; inspect annotations and language coverage before training.

```bash
uv pip install --python .venv/bin/python -r requirements-detector.txt
.venv/bin/python scripts/train_detector.py --data /path/to/data.yaml --device 0
```

This explicit training command starts from YOLO11 Nano and may download pretrained weights. It saves the result to `models/medicine_detector.pt`; restart afterward. Missing libraries, damaged weights and detector failures fall back to manual. Generic COCO detectors are rejected. Detection caps and clamps boxes and orders them top-to-bottom.

`POST /api/detect` returns regions only. The browser crops them, then `POST /api/recognize` runs READ → MATCH/ABSTAIN → LOOK UP. The word model never performs detection.

## Closed- and open-vocabulary evaluation

`scripts/evaluate.py` reports exact-match, CER and WER **separately** for CLOSED vocabulary (names in the actual fine-tuning manifest) and OPEN vocabulary (names absent from it). No combined headline score is produced. Empty groups are N/A, not zero. Comparison defaults to case-insensitive Unicode/whitespace normalization; `--case-sensitive` preserves case. Punctuation errors remain errors. CER/WER count insertions, deletions and substitutions; insertions can produce rates above 100%.

Score raw OCR predictions before fuzzy correction:

```bash
.venv/bin/python scripts/evaluate.py score --train /path/to/train.json --predictions /path/to/predictions.csv --output /path/to/report.json
.venv/bin/python scripts/evaluate.py score --train /path/to/train.json --predictions /path/to/predictions.csv --case-sensitive
```

The existing export can be scored directly:

```bash
.venv/bin/python scripts/evaluate.py score --train prescription_ai_model.zip --predictions prescription_ai_model.zip
```

All test names in that checkpoint's manifest also occur in its training set. It therefore supplies CLOSED results only; OPEN is N/A.

Prediction CSVs need `prediction` and a reference column: reference, correct_name, text, or MEDICINE_NAME. Empty predictions are errors. JSON row lists, split dictionaries and CSV label manifests are supported. `--train` uses only the training partition. ZIP input reads the existing clean_splits.json and test_predictions.csv.

### Hold out whole medicine names

```bash
.venv/bin/python scripts/evaluate.py split --input /path/to/annotated_names.json --output-dir data/name_holdout --open-fraction 0.2 --closed-fraction 0.2 --seed 42
```

Outputs are train.json, closed_test.json and open_test.json. Every example of a selected name is held out; case variants stay together. Images are deduplicated before splitting and contradictory image/name labels are rejected. At least one example of each closed-test name remains in training. Already-split input uses only train by default, preserving the original frozen test partition.

For pure medicine-word labels the reference identifies the name. **If labels include strengths, instructions or aliases, provide a ground-truth canonical `medicine_name` column** so variants of one medicine stay together. Numeric text labels without an explicit canonical medicine_name are rejected, preventing a new strength from masquerading as a new medicine. The helper does not infer true drug identity from clinical text. Verified name annotations are needed for a valid medicine-recognition claim. Name separation does not establish writer independence; retain source/writer IDs when available.

**Retrain using the new train.json before scoring this split.** Changing a manifest does not erase names learned by an existing checkpoint. Open membership refers to documented fine-tuning names; upstream pretraining vocabulary is not verified.

Run the retrained checkpoint on images:

```bash
.venv/bin/python scripts/evaluate.py read --train data/name_holdout/train.json --test data/name_holdout/open_test.json --partition open_test --model-dir /path/to/retrained_checkpoint --output open_report.json
.venv/bin/python scripts/evaluate.py read --train data/name_holdout/train.json --test data/name_holdout/closed_test.json --partition closed_test --model-dir /path/to/retrained_checkpoint --output closed_report.json
```

Image manifests need accessible image paths. Restore or rewrite Colab-only paths before local inference. Match and lookup never run in OCR evaluation, so a name dictionary cannot inflate unseen-name OCR results.

## Complete expanded training in Colab

The uploaded `dot/Prescription_Reader_V4_Crop_Review.ipynb` is a small experiment: on GPU it uses 640 training crops, freezes the encoder and runs two epochs. It is not the full expanded training run. The deployed checkpoint is still the first model in `prescription_ai_model.zip`; adding scripts does not replace or retrain it.

Open **notebooks/train_expanded_complete.ipynb** in Colab and choose a T4 GPU. This self-contained notebook restores the actual project scripts, installs an isolated training environment, prepares real data, saves checkpoints to Drive, resumes interrupted runs, evaluates, and exports a candidate model. There is no need to upload a `.pyc` or recover old notebook variables. Google sign-in and Drive authorization must be completed by the user.

The notebook combines the original Kaggle medicine-word data with the pinned RxHandBD release, uses all eligible examples rather than a 640-image sample, and trains the full TrOCR base encoder and decoder. Mild rotation, padding, brightness and contrast changes are applied only during training. The image processor remains compatible with the existing recognizer. Validation selects the best checkpoint using the mean CER across sources; the frozen test partition never selects an epoch or a decoding setting.

Training explicitly uses aligned token-wise cross-entropy. The pinned Transformers 4.57.3 encoder-decoder forward shifts decoder inputs, then can select a causal-language-model loss that shifts the target labels again. That makes loss misleading and trains skipped/repeated token sequences. Both training entry points override that loss, and a real tiny encoder-decoder regression test checks the objective and backpropagation. Corrected runs record `loss_alignment` in their settings and use a new `expanded_ocr_v3` output directory. Do not resume weights from the failed, double-shifted pilot as a corrected run. The test set was not used to diagnose this issue.

The preparer checks decoded-pixel duplicates across sources, excludes conflicting labels, preserves test priority, and holds out whole verified medicine names. It also removes occurrences of those held-out names in RxHandBD, including strength-bearing and case variants. Writer independence and resized-duplicate detection remain unverified. The split deliberately differs from the upstream benchmark and from the first training run.

**Common medicines:** data preparation prints train/validation/test label coverage for Dolo, Crocin, Calpol, paracetamol, cetirizine, amoxicillin, azithromycin, ibuprofen, pantoprazole and metformin. These are coverage targets, not automatically generated training labels or medical recommendations. A zero means real, correctly transcribed handwriting is still needed. A positive count means a target occurs in human-labeled text; it does not establish recognition performance or validate a medicine's composition. Adding a drug name to a CSV or rendering it with a font does not teach real doctor handwriting.

The final report separates CLOSED and OPEN verified medicine-name results from seen and unseen **medical text**. RxHandBD instructions, forms and strengths must not be counted as thousands of verified medicine names. Metrics are raw OCR exact-match/CER/WER, case-insensitive, with no combined headline score. Unseen refers to this fine-tuning run, not the pretrained model's undocumented vocabulary.

The notebook first runs a disposable overfit check on distinct training-only crops. It checks the loss against aligned cross-entropy and requires the model to reproduce most sampled labels through free generation. These samples provide no generalization metric. Their weights are discarded; full training starts from fresh pretrained weights. A failed probe stops the notebook before full training.

Equivalent GPU commands, from an environment with `requirements-training.txt` installed:

```bash
python scripts/prepare_expanded_training.py
python scripts/probe_ocr_training.py --manifest data/expanded/run_v2/splits.json
python scripts/train_expanded_ocr.py --manifest data/expanded/run_v2/splits.json --output outputs/expanded_ocr_v3
# After an interruption, use the same data, output, epochs and batch settings:
python scripts/train_expanded_ocr.py --manifest data/expanded/run_v2/splits.json --output outputs/expanded_ocr_v3 --resume
```

Recovery checkpoints include model, optimizer, scaler, scheduler and random-generator state. If the run settings or manifest differ, resume stops rather than silently mixing experiments. `expanded_ocr_candidate.zip` contains `model/`, reports and training provenance. Keep the existing application checkpoint until the candidate has been tested on real held-out handwriting; perfect recognition is not guaranteed.

If training stops after a checkpoint was saved, run the notebook's download cell while the runtime still has its files. It can export a validation preview before held-out evaluation finishes. You can also package a saved run from a CPU terminal:

```bash
python scripts/export_ocr_checkpoint.py outputs/expanded_ocr_v3
```

The preview ZIP contains the model and validation history. Keep `last_state.pt` and the rest of the run directory on persistent storage to resume training.

For an optional second training pass, use the same GPU environment and the original run directory. The [additional Kaggle handwriting](https://www.kaggle.com/datasets/mrdude20/doctor-handwriting-recognition-dataset) includes multiword labels. The importer checks pixels, filters held-out names and assigns distinct new transcriptions to validation. Keep the original image files available.

```bash
python scripts/add_kaggle_words.py outputs/expanded_ocr_v3/training_manifest.json data/expanded/extra.json
python scripts/train_expanded_ocr.py --manifest data/expanded/extra.json --start-from outputs/expanded_ocr_v3/best_model --output outputs/extra_kaggle_v4 --epochs 2
```

Epoch zero represents the initial checkpoint. Validation gives each source equal weight, so review the small additional validation group alongside both larger groups. The existing test set measures the original sources only.

For the **separate detector**, the optional notebook cells download the [200-page Mendeley v2 dataset](https://data.mendeley.com/datasets/k62rfd23kz/2), validate class-0 medicine boxes, reject conflicting annotations, and split whole pages before training the existing YOLO entry point. Box coordinates are not transcriptions, so these pages do not silently become TrOCR supervision.

```bash
python scripts/prepare_detector_data.py
python scripts/train_detector.py --data data/expanded/detector_v2/data.yaml --output models/medicine_detector.pt
```

Regenerate the self-contained notebook after changing its source scripts:

```bash
.venv/bin/python scripts/build_training_notebook.py
```

Dataset downloads and GPU training require internet access and a CUDA runtime. Local unit tests validate preparation, splitting and training helpers; they do not establish a newly trained model's accuracy.

## Reproducible checks

```sh
OMP_NUM_THREADS=2 .venv/bin/python -m pytest -q
node tests/frontend_smoke.mjs
npm install --no-save @playwright/test@1.56.1
npx playwright install chromium firefox
npx playwright test
REAL_FIXTURES="$PWD/data/private/browser.json" REAL_MODEL="$PWD/models/epoch3" npx playwright test --project=chromium
```

Playwright starts the Python server on 8021 for tests. Use an isolated checkout with no private data. The real model test is separately selected. Missing local weights block that test. No npm application server is needed. See docs/study.md for consent, split auditing, offline model reload, and page scoring.

### Optional second reading

With two different local checkpoints installed, run

```sh
.venv/bin/python app.py --model-dir models/epoch3 --verify-model-dir models/medicine_ocr_validation_preview
```

The first model reads each crop. If it matches a reference name, the second model reads the same crop independently. Both readings must match the same canonical name before any information lookup. A disagreement or missing second match gives an unreadable result. The second model cannot override an initial abstention. This mode uses more memory and can reject correct readings. Both checkpoints can make the same mistake, so verify every suggestion against the image. Raw OCR evaluation remains separate.

### Review a new page locally

Run `.venv/bin/python app.py --model-dir models/epoch3` with your existing authorized export. Check readiness at http://127.0.0.1:8000 before uploading. Choose your image or PDF, check orientation, then select Analyze. Compare each raw reading to its crop. Recrop errors, exclude irrelevant regions or undo the last exclusion. Check for missed lines manually. A typed correction and a product choice are recorded separately when you opt to save. Avoid relying on these suggestions for treatment.

For a private seeded development sample use the following command. Output includes private paths and readings. Keep it local. Use a fresh output filename per run.

```sh
.venv/bin/python scripts/run_pages.py data/private/unseen models/epoch3 outputs/sample42.json --seed 42 --count 10
```

See [the study protocol](docs/study.md) for reviewed browser fixtures, training, resume, calibration and final evaluation. [Validation](docs/validation.md) distinguishes development checks from independent results.

### Reading uncertain handwriting

The right column shows the raw reading and review status. With one checkpoint, a candidate triggers a repeat with a small white margin. With two checkpoints, the configured second model checks candidates instead. Disagreement suppresses product details. Neither procedure validates a prescription. Short legacy names and training labels lacking an active information record stay unresolved. These safeguards can also suppress real names.

When several compatible products remain, open the card and check the spelling, strength and form before choosing a variant. The card labels that choice as unverified. The drawer lists the source and date for available fields. Price summaries compare only fresh observations for one product, category and identical pack. A single price stays a single price. No price feed is bundled. Restart Python after updating the code or bundled records.

### Correcting a failed reading

Open the card, enter the name and any visible strength and form, and choose **Confirm my correction**. This preserves the OCR evidence. Choose a product separately only when supported by the original. An unmatched correction clears previous details. The reader treats a two- or three-digit suffix such as the 650 in “Dolo 650 tablet” as a number without a confirmed unit. It can filter choices but cannot establish the strength or a tablet count. After a backend update, restart the server and reload the page to activate both lookup routes.

### Timing marks and short brand numbers

Clear three-part binary timing marks on their own line can bypass the medicine-name reader. The app displays the literal pattern with a possible morning, afternoon and night interpretation for review. Check it with the prescriber before relying on it. Detach a wrongly grouped line in the details view. Unclear, overlapping or cursive marks may still require transcription correction.

For a reviewed transcription such as `Cap Ocid 20`, enter the full line in **Correct transcription**. The bare number narrows catalog choices without assuming its unit. Select the product only if the source supports the exact formulation. Corrections preserve the original OCR and are excluded from automatic training.

### Compare handwriting with the local list

The dashboard searches the bundled CSV plus enabled product brands, aliases and single-ingredient names in SQLite. The stock catalog exposes 93 distinct lookup strings, including overlapping brand and ingredient references. Ten Indian products have identity records. Extend coverage with reviewed imports using the sync instructions above. Uploads and corrections never expand this list automatically.

A similar spelling is review-only. Select the card and use **Copy spelling** to preview a proposed correction with the original numbers and instructions. Check the image before confirming the edit. Incompatible strengths, forms, release types and routes prevent the corresponding product match. A generic name can filter product choices but never establishes a particular brand. A name-only training label supplies no medicine facts. Details and dated pack prices require active reference records.

### Lists with aligned dash markers

For a single-column list with at least three aligned dashes and short prefixes, the fallback detector proposes one word per entry. Blue outlines show which word was read. Check that the highlight covers the intended name. The surrounding row stays visible for review. The focused pass skips the other text, including numbers and directions. Select **Scan all lines** and analyze again to include other areas, or use **Add region** for an individual missed entry. A name on its own never establishes a product strength.


### Reviewing medicine words

The main list shows catalog candidates. **Check other regions** opens uncertain crops,
possible missed names, unrelated text and unassigned timing marks. The raw readings
are available in the detail drawer. Review those regions even if one candidate was found.
Manual retries expand the review area if there is no candidate. Saving includes
candidates, their associated notes and explicit corrections. Uncorrected unmatched
regions are omitted. Very smooth or blank crops prompt a retake before recognition.
Faint handwriting may need a sharper capture.

For a local development comparison using the eight numbered practice crops and
their answers.txt, run the following from the launch directory.

```bash
OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 .venv/bin/python scripts/compare_decoding.py models/epoch3 test_images
```

This compares greedy and three-beam decoding on the same encoder features.
It prints raw OCR, direct catalog candidates and separate practice group scores.
The six rendered controls probe unrelated text. This bypasses page segmentation
and the second crop check. It is unsuitable for estimating deployment accuracy.

### Character experiment and checking nearby text

The default reader remains the installed TrOCR model. For a numbered list with
a separate quantity column, it proposes a name crop first and checks nearby
strips separately for written instructions. Check every source line. A nearby
line may refer to a different ingredient or entry. A strength is not a dose.
The three-slot timing display is a tentative transcription aid only. Use
**Update instructions** to record what is written without changing the name.
Clearing this field restores the original OCR display. Spelling suggestions
are review-only and are not saved as confirmed products. Review the letter
changes and source before copying a spelling.

For the CPU character experiment in an environment with PyTorch, Pillow,
NumPy and KaggleHub, run from the project root.

```bash
.venv/bin/python scripts/train_characters.py --epochs 12
.venv/bin/python scripts/train_characters.py --resume --epochs 24
.venv/bin/python scripts/inspect_characters.py
```

Use a fresh output directory for a new experiment. The last command reloads
the selected checkpoint, verifies the manifest and validation count, then
writes approximate character crops under `character_trial/letter_review/`.
Each interval uses the midpoints between successive CTC emissions on an
exactly transcribed training word. Cursive letters often overlap. These are
unreviewed proposals and must never be imported as verified letter labels.
No training images or letter crops should be committed. The recognizer
cannot output digits and must not be used for strength or scheduling.

### Reader workspace

Use **AI Scan** for page proposals or **Crop Scan** when
you want to control the crop. The preview can rotate, zoom and scroll.
On phones, switch between **Preview** and **Results**. Review the
numbered items and open a card to inspect its original text, instructions
and sourced reference information. The optional alternatives setting
compares three beams with the greedy reading on suitable single crops.
It can increase processing time. Confidence remains unavailable.

Start the measured local checkpoint from the project launch directory.

```bash
OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 .venv/bin/python app.py --model-dir models/epoch3
```

Use the same command and a previous verified model directory to roll back
the model. See [study instructions](docs/study.md) for training,
resume, artifact checks, and seeded page sampling.

### Review rehearsal

See [the browser evidence and rehearsal instructions](docs/submission.md). For local recognition choose **Crop Scan** and **Scan selection** on one word or entry. The reader automatically rechecks eligible unresolved single-name crops after the first pass. It compares a padded contrast copy with three-beam decoding and searches the local catalog. The original remains visible. This costs another inference per eligible crop. **Recheck handwriting** is also available on a result that looks wrong. Cancel stops the queue and keeps completed readings.

A second reading from the same checkpoint is correlated evidence. A catalog spelling is only a possibility. A conflict, an unreadable number, a token limit or an unavailable model cannot be repaired by a web search. No image or OCR text is sent to an external search engine. The drawer links to available sources. **Optional review tools** contains manual correction and catalog browsing. Neither is required for rechecking. No product is selected automatically and there is no calibrated identity percentage.

### Reviewing long lists on a CPU

Start the server with the private checkpoint and open the loopback address printed in the terminal. To test a synthetic 12-name page, use the fixture generator once with a new output path.

```bash
../.venv/bin/python scripts/long_list_fixture.py /tmp/long-reader-test.png
```

Upload the image and expand **Reader settings**. To defer the extra instruction reads on numbered lists, enable **Read nearby instructions only when I open a result and request them** before analyzing. The default still processes detected instruction strips automatically. Deferred instructions are marked as unread. Open a result and choose **Read nearby instructions** to process the strips for just that item. Check every association against the original page. A missed line or an unprocessed strip cannot establish that instructions were absent. The setting has no effect when the detector cannot isolate a separate instruction strip.
