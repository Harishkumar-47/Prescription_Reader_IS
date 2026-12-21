# Photo detection and preprocessing PR

## Before and after

The deterministic generator makes seven non-clinical layouts with five independently
positioned text lines apiece. It includes a flat control, perspective and angled
photos, a shadow, rules and a tilted scan with no distinguishable sheet edge.
It uses the matching and IoU functions from `scripts/page_metrics.py`. Predictions
from enhanced images map back to the source coordinates. Recall uses a one-to-one
IoU ≥ 0.5 match. Mean IoU counts a missed line as zero. These are repeated
generated layouts for engineering checks. They do not measure prescription or
medicine accuracy.

| Detector and settings | Matched lines | Mean IoU | Proposals |
| --- | ---: | ---: | ---: |
| Before, original projection path | 10/35 | 0.264 | 16 |
| Rectification alone | 32/35 | 0.849 | 37 |
| Rectification and optional whole-page illumination | 35/35 | 0.952 | 35 |
| Rectification and optional small-angle deskew | 32/35 | 0.858 | 37 |
| After, default rectification and local contrast line fallback | 35/35 | 0.950 | 35 |
| Optional docTR DBNet 1.2.0, before | 27/35 | 0.638 | 35 |
| Optional docTR DBNet 1.2.0, after rectification | 35/35 | 0.881 | 35 |

The default projection fallback had higher mean IoU on these rectified fixtures. DBNet remains opt-in for other layouts. Its benchmark ran
in Colab with the generated pages and public detector weights. No private
checkpoint or upload went to Colab. Ruled-line removal in the crop raster
changed neither recall nor mean IoU and was dropped. The existing detection-mask
rule suppression remains.

Generate the two annotated examples with
`.venv/bin/python scripts/photo_benchmark.py --images outputs/photo-rectification`.
The images `before.png` and `after.png` show the same generated shadowed page.
The fixture uses multiplicative shading so dark ink stays dark.
No images or datasets are tracked by this PR.

## Private TrOCR crop ablation

The local maintainer checkpoint (epoch3, safetensors SHA-256
`590659f291831fec610705fc5d444fa165e7db083fb2b36175ecaa43270b101e`)
ran both configurations on the same eight previously inspected development
word crops and six printed controls. Greedy decoding and all matching settings
were identical. Do not treat the crops as an independent test set.

| Group | Exact before → after | CER before → after | WER before → after |
| --- | --- | --- | --- |
| Four difficult page crops | 1/4 → 1/4 | 36.84% → 31.58% | 80% → 60% |
| Four practice crops | 4/4 → 4/4 | 0% → 0% | 0% → 0% |
| Six unrelated printed controls | 0 medicine suggestions → 0 | — | — |

The profile stays off by default because the sample is small and exact accuracy
did not move. Set `RX_CROP_CLEANUP=1` to run the measured combination. There is no
binarization step. The full-page and closed/open-vocabulary accuracy changes still
require the private checkpoint and the maintainer's independently labeled data.

## Reproduce

From the repository root, use your Python environment and private data paths.

```bash
PYTHON=../.venv/bin/python # Use .venv/bin/python when the environment is inside the checkout.
"$PYTHON" scripts/photo_benchmark.py
RX_LOCAL_LINES=0 "$PYTHON" scripts/photo_benchmark.py
RX_LOCAL_LINES=0 RX_ILLUMINATION=1 "$PYTHON" scripts/photo_benchmark.py
RX_LOCAL_LINES=0 RX_DESKEW=1 "$PYTHON" scripts/photo_benchmark.py
RX_LOCAL_LINES=0 "$PYTHON" scripts/photo_benchmark.py --generic
OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 "$PYTHON" scripts/compare_decoding.py \
  /private/TrOCR /private/development-crops --greedy-only
OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 "$PYTHON" scripts/compare_decoding.py \
  /private/TrOCR /private/development-crops --greedy-only --crop-steps contrast gray denoise upscale
"$PYTHON" scripts/evaluate.py read --model-dir /private/TrOCR \
  --train /private/training.json --test /private/crops.json --output /tmp/crop-score.json
RX_RECTIFY=0 RX_LOCAL_LINES=0 "$PYTHON" scripts/run_pages.py \
  /private/labeled-photos.json /private/TrOCR /tmp/photo-before.json
"$PYTHON" scripts/run_pages.py /private/labeled-photos.json /private/TrOCR /tmp/photo-after.json
"$PYTHON" scripts/page_metrics.py /tmp/photo-before.json
"$PYTHON" scripts/page_metrics.py /tmp/photo-after.json
"$PYTHON" scripts/calibrate.py /private/calibration-output.json /tmp/photo-policy.json
```

The crop comparison expects `answers.txt` with the eight numbered development
crops `01` through `08`, and adds six non-medicine controls. Use a separate
reviewed cohort with source-photo boxes for page accuracy. Calibration must
use fresh output with the same pipeline fingerprint and switches. The generated
fixture's regions cannot calibrate an acceptance policy.

## Commit map

1. `43c6c1f` rectifies detached sheets and maps evaluation boxes to source coordinates.
2. `392d19c` adds the measured opt-in DBNet text backend and graceful fallback.
3. `024c6f9` measures crop cleanup and makes the measured combination opt-in.
4. `75f5a89` adds reshoot guidance for shadows, uncertain boundaries and empty detection.
5. `b584a4a` improves local contrast projection for shadowed lines and scopes the study fingerprint.
6. The final documentation commit records metrics and command lines.

## Safety boundaries

Detection and preprocessing affect the pixels and regions sent to the
maintainer's private fine-tuned TrOCR checkpoint. DBNet proposes text regions.
It does not recognize text or identify medicines. The branch keeps the loopback
server, RapidFuzz thresholds, digit guard, short-name exact-match rule, verifier
agreement, conservative abstention and medical caveats. It adds no default
dependency and includes no weights, private data, secrets or generated datasets.
