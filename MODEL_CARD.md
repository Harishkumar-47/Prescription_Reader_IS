# Local recognition model card

Scope is Latin-script word crops. A displayed candidate is a suggestion requiring review. No treatment recommendations, automatic dispensing, certified identity or complete prescription reading is supported. Unknown script, poor contrast, unseen handwriting and two similar names are important failure modes. Region proposals can miss words or include unrelated handwriting.

## Provenance

* The original checkpoint derives from microsoft/trocr-small-handwritten. The two local previews derive from [microsoft/trocr-base-handwritten](https://huggingface.co/microsoft/trocr-base-handwritten). They are related models. The smaller model is the default. Pass --model-dir and optionally --verify-model-dir to choose alternatives. A mismatch in normalized readings prevents a candidate in the new workflow.
* See [the local manifest](docs/model-manifest.json) for file hashes and measured process timings. Weights stay outside Git. Restore from your authorized archive with scripts/prepare_model.py. Generic upstream weights cannot reproduce fine-tuning. Check hashes and run scripts/check_export.py after transfer.
* The recovered [v3 report](docs/historical-v3.json) selected epoch 8 by mean validation CER, with 6,172 training crops, 1,293 validation and 2,408 test in the historical split. No final v3 weights were found. There is no evidence of completion for the optional extra 89-image experiment. No new training or quantization was performed in this implementation.

## Historical evidence only

| v3 raw OCR group | Crops | Exact | CER | WER |
|---|---:|---:|---:|---:|
| Familiar medicines | 627 | 96.01% | 2.30% | 4.08% |
| Held-out medicines | 680 | 28.38% | 27.82% | 73.24% |
| Familiar medical text | 669 | 69.81% | 19.66% | 33.47% |
| Held-out medical text | 432 | 30.56% | 28.56% | 70.25% |

Raw, case-insensitive, no fuzzy corrections. These scores do not apply to installed preview weights. Writer and clinic independence are unknown. Neither Bangladesh source represents an Indian clinical benchmark.

## Fresh process checks • 14 December 2026

Same four reused crops from a single external page, ordered Azee, Dolo 650, Pan and Tusq. Azee was mistaken for Ace in a previous check. Pan was read as Pain and Dolo 650 as Dalo Gso. Tusq alone is ambiguous. The separate Paracetamol demo is training material. None of these samples belongs in a locked test. The table is diagnostics only. No accuracy gain is inferred.

| Local folder | Correct / 4 | CER | WER | First call, seconds | Warm min–max, seconds | Peak RSS KiB |
|---|---:|---:|---:|---:|---:|---:|
| medicine_ocr_best | 0 | 89.47% | 100% | 24.69 | 0.97–2.69 | 644528 |
| epoch3 | 1 | 36.84% | 80% | 49.36 | 7.23–22.75 | 1752560 |
| medicine_ocr_validation_preview | 1 | 31.58% | 60% | 346.25 | 9.62–39.90 | 1683528 |

Linux x86_64, i5-10210U, roughly 8 GB memory, CPU, two OpenMP threads. First call includes imports and model initialization, then the same first crop is repeated before the other warm calls. Each model ran in a separate process, with competing activity including browser work. RAM numbers are process peaks, not the combined footprint. Time differences do not isolate a cause. Four correlated crops cannot estimate population performance.

## Gates for a future locked study

Freeze the document list, references, thresholds and model hashes first. Predeclared research gates per primary group require at least 200 labeled identities, a 95% Wilson lower bound on accepted precision of at least 0.95, acceptance of at least half of proposed regions, and at least 0.65 correct accepted item recall. Report missed items and extra regions separately. Wilson intervals are descriptive. Correlated pages require a larger writer-clustered study before deployment decisions. No release gate has been met. The app does not auto-accept any product. No comparable locked before/after results, region recall, Indian script claims or calibrated probabilities exist.

## Data coverage

See [sources](docs/sources.md). There are ten structured Indian product entries, nine with at least a sourced use, zero current price observations, and 84 separate legacy reference names including generics. Do not sum these overlapping counts. The catalog includes no guarantee of market availability. Legacy URLs and clinical coverage require further professional review. More licensed data, clinical review, page annotations and independent testing are required.

### December 16 decision

Retain the existing checkpoints. No new training run, promotion, detector weights or independent Indian evaluation. Zero eligible Indian benchmark pages, writers, clinics and items were available in this checkout. None of the research gates can be established. The four inspected Bangladesh crops in the [validation log](docs/validation.md) remain development examples. Model hashes are unchanged. Roll back a candidate by restarting with the prior explicit model directory. Never substitute an upstream checkpoint for a missing local export.

## 19 December 2026 • experimental character recognizer

The production default remains the explicitly selected local TrOCR preview.
A separate small CNN, bidirectional GRU and CTC model learned lowercased
character sequences from the BD v1 Kaggle word labels, using 160 × 32 grayscale
input, 40 time steps, seed 47 and AdamW. Colab provided two CPU cores,
PyTorch 2.14.1+cpu and no GPU. Training ran 12 epochs, then resumed through
epoch 24. Epoch 23 was selected by validation exact matches. A fresh process
reloaded it and reproduced 271/756 exact matches (35.85%). All 756 names
appeared in training. No held-out name, writer or Indian test score is available.

The experiment used 2,903 training crops and 756 validation crops covering
78 lowercased names. Decoded grayscale duplicates were grouped, inconsistent
groups dropped and test-group examples excluded. Writer, clinic and near-copy
independence were not established. The alphabet contains 23 Latin letters,
space and hyphen. It does not include j, q, w or digits. This model cannot
read strength or dose reliably and is excluded from medicine decisions.

The local reload produced 0/4 exact on the previously inspected bilingual
crops and 0/4 on RxHandBD practice examples, versus the existing epoch3
1/4 and 4/4. This rejected the experimental model for deployment. No threshold
was tuned to promote its output. The 17,640 CTC interval proposals came from
2,816 correctly transcribed training words. Letter boundaries are estimates,
not verified supervision. Proposals were generated after training and remain
in the temporary Colab runtime. Rerun the inspector to recreate them.

## Integrated reader update

The locally verified weight inventory includes epoch3
`590659f291831fec610705fc5d444fa165e7db083fb2b36175ecaa43270b101e`,
medicine_ocr_best
`b389ddff73c4f6faa48196ad69d22096c8479df45b5c0f6f03d738a940fe7c`
and medicine_ocr_validation_preview
`f36eef679d55778cb7c4512b704e887863cb9c5f94f05351089edbd8188e5dba`.
The machine has 7.6 GiB RAM and about 171 GiB available storage. No local CUDA
device or verified cloud GPU was accessible. No new weights were fitted.
The epoch3 launch remains the recommended measured local configuration.
The historical epoch 8 artifact remains absent.

The optional decoder shares one encoder pass between greedy and three beams
on a single crop, with a cap of 32 generated tokens. EOS absence at the cap
marks a potentially truncated reading. Raw sequence scores are search
scores. No per-letter probability or identity probability is estimated.
Catalog candidates produced from other sequences stay review-only.
The current data lack the independent labels and group sizes needed to
fit confusion weights or calibrate identity. Research gates remain unmet.
