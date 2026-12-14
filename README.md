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

The interface can start without a checkpoint and shows that reading setup is needed. Recognition remains disabled until a local model is installed and the server is restarted.

To install and test the expanded export alongside the original checkpoint:

```bash
.venv/bin/python scripts/prepare_model.py --archive /path/to/expanded_ocr_candidate.zip --destination models/medicine_ocr_candidate
.venv/bin/python app.py --model-dir models/medicine_ocr_candidate
```

The installer accepts the original `medicine_ocr_best/` layout and the expanded `model/` or `best_model/` layout, including BART vocabulary/merges and safetensors shards. It validates paths and required files before an atomic replacement. Replacing an existing incomplete directory requires `--force`; use a new candidate destination to preserve the original model. Medical information remains an independent local database lookup.

## Use the reader

Upload a PNG/JPEG/WebP up to 8 MB and fewer than 16 million pixels. In manual mode, select **one medicine name** by dragging or using the numeric crop fields, then click **Read selected name**. Repeat for other names to build the medicine list. If automatic detection is available, click **Find medicine regions**, inspect its boxes, and click **Read detected names**. Manual selection remains available.

Every match is a suggestion requiring visual confirmation. Uncertain readings display no guessed medicine or medicine information. Raw OCR is shown only under **Unverified raw reading**. Correct verified labels can be saved and exported through Review history. Older database records without matching metadata are displayed as unverified; the schema migration preserves them.

Use **Try real handwriting** to cycle through four unmodified prescription word crops from Md. Masudul Islam, [RxHandBD v1](https://zenodo.org/records/18478741) (MIT license, P4076, P3157, P3031 and P4144). These are training examples. They provide no independent evidence of accuracy. Only the pixels go to OCR. The interface compares the returned match with the separate dataset label, hides mismatched information and excludes demos from history and export. Restart the Python server after updating the reference CSV. Do not add synthetic practice crops or existing test images to future training as new real examples.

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

## Tests and files

```bash
uv pip install --python .venv/bin/python -r requirements-dev.txt
.venv/bin/python -m pytest -q
node --check web/app.js
```

Tests cover near-miss matching, abstention, thresholds, DB-only information, legacy DB migration, optional detection, name-held-out splitting, case sensitivity, CER/WER and removal of website training statistics. Tests injecting OCR outputs verify the pipeline, not medical handwriting performance.

Original file roles remain: app.py serves HTTP; prescription/store.py stores SQLite; prescription/recognizer.py runs TrOCR; web/ contains the interface. Added detector.py, matching.py, reference.py and pipeline.py keep stage boundaries explicit. Data remains in data/app/. Manual reading sends only selected crops; explicitly requested detection sends the full image.

### Optional second reading

With two different local checkpoints installed, run

```sh
.venv/bin/python app.py --model-dir models/epoch3 --verify-model-dir models/medicine_ocr_validation_preview
```

The first model reads each crop. If it matches a reference name, the second model reads the same crop independently. Both readings must match the same canonical name before any information lookup. A disagreement or missing second match gives an unreadable result. The second model cannot override an initial abstention. This mode uses more memory and can reject correct readings. Both checkpoints can make the same mistake, so verify every suggestion against the image. Raw OCR evaluation remains separate.
