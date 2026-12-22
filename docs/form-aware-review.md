# Form-aware prescription review

This branch is based on `develop` at `655eaf2`. It retains that branch's page segmentation and private TrOCR checkpoint. The photo work stays available in [PR #1](https://github.com/Harishkumar-47/Prescription_Reader_IS/pull/1) for a separate comparison on reviewed real pages. Running both branches' page pipelines on the same seven generated photo fixtures found 10/35 text regions at IoU ≥ 0.5 on `develop` and 35/35 on the photo branch. Mean IoU over all reference regions was 0.264 and 0.950 respectively. The fixtures measure layout on generated text. They cannot establish medicine detection or handwriting accuracy on the submitted photographs.

## What the reader does

- Separates leading `T`, `Tab`, `Cap`, `Syp`, and other recognized form labels from the medicine name. The original OCR and field spans remain available. The structured catalog filters by the observed form, strength, route and release where written. A label such as `syrup` cannot turn an arbitrary liquid or tablet listing into a match.
- Shows a source-backed catalog preview for a plausible brand or alias spelling edit when one enabled product agrees with explicit strength and form. The edit uses the existing similarity, ambiguity and digit rules. It remains a suggestion and requires review. Candidate-specific details and prices always belong to the record being viewed.
- Keeps connected handwriting in the existing word/entry OCR path. The spelling panel shows the proposed letter changes against the original transcription. Percent confidence remains unavailable because there is no representative calibration for this input.
- Exposes the existing **Include unmarked lines** fallback next to **Analyze Prescription**. Use it when list detection misses entries. Extra lines can include directions or unrelated writing.
- Returns a reading ticket quickly and polls for OCR completion so a cold model load can outlast an individual connection. Processing remains loopback-only. One crop job runs at a time, and a small in-memory result buffer expires after two minutes.

## Measured checks

| Fixed OCR text fixtures | develop | Form-aware branch |
| --- | ---: | ---: |
| Expected product proposal with compatible form and strength | 2/5 | 5/5 |
| Wrong product proposal on conflicts, alternatives or unknown text | 0/8 | 0/8 |
| Source-backed preview for `Tab-Crocinn 650 mg` | Unavailable | Crocin 650, review required |

The fixtures start after OCR and are covered by `tests/test_workspace.py`. They isolate the form and matching change. They do not measure the model on new handwriting. The active seed has 93 medicine reference rows, 10 structured products, clinical content for 9 of those products, and 0 price observations. The reference rows and the structured product records serve different purposes.

An in-process smoke test with the private `epoch3` checkpoint read the bundled `Paracetamol` crop as `Paracetamol`, returned sourced information and required review. A cold read took 609 seconds on this machine during testing. The browser allows up to 15 minutes per background reading while checking status over short connections. This single bundled crop is a workflow check.

## Research reviewed

| Source | Relevant finding and decision |
| --- | --- |
| [DaZaiOsamu007 PrescriptionOCR](https://github.com/DaZaiOsamu007/PrescriptionOCR_TrOCR) | Separates detection, crop OCR and dictionary validation. Its README describes PaddleOCR, RxHandBD and hosted extraction. The same separation works locally. External extraction and the textbook-derived catalog require separate authorization and evidence. |
| [sanketnaik99 doctors-prescription](https://github.com/sanketnaik99/doctors-prescription) and [NIST EMNIST](https://www.nist.gov/itl/products-and-services/emnist-dataset) | The project trains a classifier on isolated EMNIST characters and uses contour crops. Its character validation cannot be transferred to connected prescription handwriting. The earlier local character trial also remains experimental. |
| [YOLO–TrOCR dictionary-refinement study](https://ieeexplore.ieee.org/abstract/document/11662060) and [aman081 TrOCR project](https://github.com/aman081/TrOCR-Medical-Prescription-Detection) | Support evaluating a trained region detector with a word recognizer as separate stages. Their reported results do not establish performance of our installed checkpoint or on unfamiliar Indian prescriptions. |
| [bilingual-prescription-mining-trocr](https://github.com/RakibmAmmar/bilingual-prescription-mining-trocr) | Uses sequence recognition, lexicon edits and a separate knowledge base. Here, text edits are exposed for review and factual details come from enabled local sources. |
| [RxHandBD v3](https://data.mendeley.com/datasets/dsb5r6vskg/3) and [Zenodo release](https://zenodo.org/records/18478741) | Related word-image releases report 5,578 crops, 4,463 training and 1,115 test. They are Bangladesh word data. The source register records the audited vocabulary count and overlap concerns. |
| [Curated prescription regions v2](https://data.mendeley.com/datasets/k62rfd23kz/2) | Publisher describes 200 de-identified Bangladesh prescription pages with medicine-name boxes, CC BY 4.0. Candidate for a region-detection study after auditing the actual boxes and groups. |
| [NRCeS national releases](https://www.nrces.in/services/national-releases) | Common Drug Codes flat files can supply Indian products and forms. DISB is a separate source for drug information. The publisher points to each package's `License.txt`; the packages and terms are needed before an import. |

No upstream code, model weights or catalog records were copied into this branch. No new training or held-out Indian handwriting evaluation ran. A reviewed Indian page benchmark with actual crop, name, form and instruction labels is needed to compare the detectors and check whether they help on the user's cases.

## Run locally

```bash
OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 ../.venv/bin/python app.py --port 8002 --model-dir ../models/epoch3
```

Run from the sibling `form-aware-review` worktree with the existing virtual environment and private checkpoint in the parent folder. Use [the local reader](http://127.0.0.1:8002/), choose a file or use **Try real handwriting**, and select a region or analyze the page. Click a card to open the evidence and details drawer. For an authorized reviewed page benchmark, see [the study protocol](study.md).
