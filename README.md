# Prescription Reader Information System

The existing stack remains **Python http.server**, **SQLite**, **PyTorch + Transformers TrOCR**, and plain **HTML/CSS/JS** with Canvas cropping.

## Four separate stages

1. **DETECT** medicine-name regions when a trained detector is installed; otherwise select a region manually.
2. **READ** each crop with the existing TrOCR checkpoint, producing raw text.
3. **MATCH / ABSTAIN** using RapidFuzz against local brand and generic names. Low similarity, insufficient text, and ambiguous near-ties return `status: "unreadable"` with no medicine candidate.
4. **LOOK UP** information using the matched name as an exact SQLite key. The model never generates medicine facts.

The website lists possible matches requiring review, stored information, or **Unreadable — not sure**. It displays no training statistics, accuracy figures, losses, or epoch counts.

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
cd /home/steve/Projects/Doctor_Prescription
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

## Use the reader

Upload a PNG/JPEG/WebP up to 8 MB and fewer than 16 million pixels. In manual mode, select **one medicine name** by dragging or using the numeric crop fields, then click **Read selected name**. Repeat for other names to build the medicine list. If automatic detection is available, click **Find medicine regions**, inspect its boxes, and click **Read detected names**. Manual selection remains available.

Every match is a suggestion requiring visual confirmation. Uncertain readings display no guessed medicine or medicine information. Raw OCR is shown only under **Unverified raw reading**. Correct verified labels can be saved and exported through Review history. Older database records without matching metadata are displayed as unverified; the schema migration preserves them.

The typed practice sample is not a handwriting benchmark and cannot be saved as handwriting training data. Do not add synthetic practice crops or existing test images to future training as new real examples.

## Medicine names and database-only information

`data/medicines.csv` is the authoritative reference. Its columns are:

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

## Tests and files

```bash
uv pip install --python .venv/bin/python -r requirements-dev.txt
.venv/bin/python -m pytest -q
node --check web/app.js
```

Tests cover near-miss matching, abstention, thresholds, DB-only information, legacy DB migration, optional detection, name-held-out splitting, case sensitivity, CER/WER and removal of website training statistics. Tests injecting OCR outputs verify the pipeline, not medical handwriting performance.

Original file roles remain: app.py serves HTTP; prescription/store.py stores SQLite; prescription/recognizer.py runs TrOCR; web/ contains the interface. Added detector.py, matching.py, reference.py and pipeline.py keep stage boundaries explicit. Data remains in data/app/. Manual reading sends only selected crops; explicitly requested detection sends the full image.
