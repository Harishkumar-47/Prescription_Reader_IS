# Running a study locally

## Data and split review

Keep authorized de-identified files under data/private outside version control. Use separate signed permissions for patient data use, qualified review and training. Do not import user history. Fit a locked split before any model selection. Use stable pseudonymous identifiers within the whole collection, not filenames that change on export. Retain the original unreadable rows in the annotation source. A private JSON array can contain records shaped like the example below. Values are placeholders, not evidence.

```json
[{"image":"data/private/word.png","source":"study-v1","consent":true,"deidentified":true,"review":"qualified","text":"example","family":"example","aliases":["example"],"patient":"p-1","prescription":"r-1","page":"q-1","original":"crop-1","doctor":"w-1","clinic":"c-1","split":"test","held_out":true,"evaluation_group":"open_vocabulary_medicines"}]
```

Use train, validation or test. Mark unreadable:true and leave text blank for illegible cases. Enter aliases under the same canonical family and mark whole open families held_out. Every readable record needs the source and its evaluation_group. Do not infer product identity from a transcription alone. Provide separately reviewed item boxes, full-product IDs and original field strings when available. Missing writer or clinic IDs must be disclosed. Reject split overlaps, investigate near matches, and never automatically classify a near duplicate as genuine independent data. The simple hash can miss rotations and crops. Supply source IDs and do a human audit. Keep training-only synthetic experiments apart.

```sh
.venv/bin/python scripts/vocabulary.py /authorized/RxHandBD.zip
.venv/bin/python scripts/annotation_audit.py data/private/rows.json data/private/splits.json
```

The annotation check is a preflight, not authorization. Do not modify a locked set after looking at its results. The older BD setup lacks some identifiers and cannot establish a writer-disjoint Indian study.

## Training and reload

Use the isolated GPU setup in README with requirements-training.txt. The following output directory must be on authorized persistent storage. Paths are examples. Keep the full run directory private. The optimizer, scheduler, scaler, generator states and run settings are needed for --resume. Never load third-party optimizer files.

```sh
python scripts/prepare_expanded_training.py
python scripts/probe_ocr_training.py --manifest data/expanded/run_v2/splits.json
python scripts/train_expanded_ocr.py --manifest data/expanded/run_v2/splits.json --seed 42 --output /private/persistent/rx
python scripts/export_ocr_checkpoint.py /private/persistent/rx --evaluated
(cd /private/persistent/rx && sha256sum best_model/* last_state.pt *.json > SHA256SUMS)
python scripts/check_export.py /private/persistent/rx/best_model data/private/smoke.json
```

Replace the manifest with the audited Indian split only after review. For a baseline use --start-from with the authorized local Base checkpoint. Re-run the identical training command with --resume after interruption. The trainer selects on validation CER. Freeze matcher settings separately on a calibration cohort before final tests. The test step runs at the end of the existing training command, so use a development test partition there and keep the final locked pages outside the trainer. smoke.json is an array of image and text pairs. It must contain only nonempty reference strings. The reload command measures cold load and repeats the first sample as the first warm call. It does not publish OCR text. Checkpoint fingerprints are generated after export. For active runs use storage snapshots to protect the whole directory.

## Page and field study

Use a JSON array of pages with preview-space pixel coordinates [left,top,width,height]. Images must already be oriented at up to 2200 pixels on the longest edge. Supply the same pages for every checkpoint. Use stratified batches. Tag vocabulary as familiar, held_out or mixed and do not count mixed pages as either pure group. Use writer and clinic strata such as unseen or unknown, never names or personal identifiers.

```json
[{"id":"page-1","image":"data/private/page.png","source":"study-v1","country":"IN","style":"handwritten","quality":"poor","vocabulary":"held_out","writer":"unknown","clinic":"unknown","truth":[{"box":[20,30,160,40],"text":"example","product_id":null,"dose":null,"route":null,"duration":null,"frequency":null}]}]
```

```sh
.venv/bin/python scripts/run_pages.py data/private/pages.json models/epoch3 outputs/base-pages.json
.venv/bin/python scripts/run_pages.py data/private/pages.json models/epoch3 outputs/check-pages.json --verify models/medicine_ocr_validation_preview
.venv/bin/python scripts/page_metrics.py outputs/base-pages.json
.venv/bin/python scripts/page_metrics.py outputs/check-pages.json
```

Truth and prediction boxes pair greedily by highest IoU of at least 0.5. Raw OCR metrics apply only to paired, transcribed regions. Detection recall counts missed items. Literal fields use exact equality on available truth, including missed items as errors. Unknown product truth is reported separately. Acceptance coverage uses proposed regions, including extras, and recall uses labeled truth. Current outputs set accepted=false. Candidate IDs remain proposals. A future calibrated decision file must explicitly identify accepted decisions. Rejecting everything fails the gate. No precision estimate exists when no product is accepted. Review groups with unknown labels individually. For cropped OCR use scripts/evaluate.py separately. Do not treat fixture tests as accuracy evaluation.
