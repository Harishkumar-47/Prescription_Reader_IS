# Data register • reviewed 14 December 2026

Missing licenses, exact versions, release hashes and dates are unknown. Public links do not grant unrestricted republication. No patient files or vendor archives are included here. The retrieval date refers to this metadata review unless an actual download is identified.

## A • handwriting and document assets

* [Doctor's Handwritten Prescription BD](https://www.kaggle.com/datasets/mamun1113/doctors-handwritten-prescription-bd-dataset). Kaggle owner mamun1113, Bangladesh. The Kaggle dataset metadata API returned version 1, updated 2024-05-10, 21,135,644 bytes and the license label “Database: Open Database, Contents: © Original Authors”. Do not reuse images without rights. Historical inputs were 4,680 medicine crops, three CSVs with IMAGE, MEDICINE_NAME and GENERIC_NAME. The original small-model split excluded six conflicting rows and 271 duplicate copies. The full archive was not freshly rechecked.
* [RxHandBD](https://zenodo.org/records/18478741), Md. Masudul Islam, Zenodo v1, 4 February 2026, MIT. RxHandBD.zip publisher MD5 c096859fcccb33655edaf34e4c1e7a06. ZIP range reads retrieved both CSV members. Deflate and member CRC checks succeeded. See rxhandbd-counts.json for actual hashes. The 4,463 and 1,115 rows produce 1,787 raw strings, 1,769 with outer whitespace removed, 1,559 with case folding alone, 1,540 with both, and 1,539 after also collapsing internal spaces. This reproduces both figures without establishing the publisher's exact procedure. Mixed medical text is not a product list. [Mendeley v3](https://data.mendeley.com/datasets/dsb5r6vskg/3) lists CC BY 4.0. Treat mirrors as related until proved independent. No separate image count credit.
* [Curated BD pages](https://data.mendeley.com/datasets/k62rfd23kz/2), Mendeley Data v2, 200 pages, CC BY 4.0. The card describes YOLO labels. Local validation tooling checks class and normalized bounds. Actual release boxes, class semantics and grouping have not been audited here. No detector installed.
* [Bilingual prescription data](https://data.mendeley.com/datasets/tg2hm7n2bs/2), Mendeley Data v2, Bangladesh, CC BY 4.0. The card describes 1,000 images and bilingual annotations. Literal spelling versus translation remains unresolved. Excluded from training. Reused four existing manual crops from one page only for regression checks.
* [mrdude20 Kaggle words](https://www.kaggle.com/datasets/mrdude20/doctor-handwriting-recognition-dataset), previous audit 89 examples, 71 training, 16 validation, two excluded. Training completion, rights, geography and version unverified. [Unlabeled Kaggle pages](https://www.kaggle.com/datasets/mehaksingal/illegible-medical-prescription-images-dataset), 129 pages from the earlier inventory, no supervised use. No authorized Indian writer cohort available.

## B • product identity

The initial CSV has 82 explicit rows, including 78 historical label names, and 84 effective names after adding generics. It mixes markets. Ten rows contain legacy use text. This is separate from the five Indian product records. Brand families can contain multiple incompatible variants.

* [NRCeS hub](https://www.nrces.in/services/national-releases), [CDCI Flat Files release](https://www.nrces.in/download/files/pdf/CommonDrugCodesForIndia_ReleaseNotes_20260831.pdf), C-DAC, 31 August 2026. Release notes list substance, dose form, generic, branded and supplier masters. License.txt inside the package controls reuse. The download is behind a form. Package files, terms and master row counts unverified. Zero records imported.
* [ABDM registry](https://drugregistry.abdm.gov.in/dr/v3), [sandbox](https://drugregistrysbx.abdm.gov.in/dr/v3) and [PIB announcement](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2278991&lang=1&reg=48). API existence does not specify a contract. No usable schema, authorization or credentials were obtained. No invented requests.
* [RxNorm](https://www.nlm.nih.gov/research/umls/rxnorm/overview.html) and [DailyMed](https://dailymed.nlm.nih.gov/dailymed/about-dailymed.cfm) cover US terminology and labels. Neither was used for Indian product or pricing assertions.
* [Indian Medicine Dataset](https://github.com/junioralive/Indian-Medicine-Dataset), junioralive, GitHub, MIT license. Community-compiled list of ~250,000 Indian products with salt composition. `scripts/expand_catalog.py` downloads it and writes `data/india_medicines.csv` (git-ignored): product names become matching names and a single clean salt becomes a generic alias; strengths, combinations, prices, manufacturers and all clinical fields are dropped. These are matching names and dataset metadata only, not verified identities, indications or doses. The content is not independently audited; treat a name match as a possibility requiring confirmation, exactly as for the curated list.

## C • clinical facts

* [DISB v1.25 link](https://www.nrces.in/download/files/pdf/DISB_Release_Note_v1.25.pdf). NRCeS describes a REST bundle. The release PDF and packaged license/API were not successfully inspected. Do not assume complete adverse-effect coverage. [MIMS Integrated](https://cds.mims.com/faqs/) describes licensed integration. No contract or import.
* data/india.json contains manually reviewed, paraphrased factual extracts from public Indian product information. Review is technical source checking, not clinician approval. Crocin India 500/650 mg tablets (two), GSK India Calpol tablets (two), Blue Cross TUSQ-Dx liquid (one), Micro Labs Dolo 650 tablet (one, identity and limited use). Source URL, publisher, date, section/revision limitations and usage notes are in each source object. Manufacturer, release or safety fields absent in the extract remain unavailable. No full leaflet redistribution. No publisher file hashes were obtained. The local extract digest below identifies the transformation. Ingredient, identity and clinical records carry source IDs. Before distributing any larger extracts verify the applicable terms.

## E • optional hosted vision OCR

The default recognizer is the local TrOCR checkpoint and sends nothing off the machine. The optional `--vision` engine (`prescription/vision_recognizer.py`) instead sends each crop to a third-party vision API for a large accuracy gain on real handwriting with no GPU. It supports Google Gemini (a free AI Studio key, [pricing/limits](https://ai.google.dev/pricing)), Anthropic, or any OpenAI-compatible endpoint. This leaves the machine: do not enable it for prescriptions whose patient details must stay local. Review the provider's data-retention and privacy terms before use ([Anthropic API data retention](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention)). The engine is off unless explicitly selected, uploads only the cropped region, and its reading is still an unconfirmed possibility reviewed exactly like a local reading.

## D • Indian prices

* [NPPA Pharma Sahi Daam](https://nppaipdms.gov.in/NPPA/PharmaSahiDaam/searchMedicine) is offered as a manual lookup. No verified machine interface or current permitted observations. [PMBI product list](https://www.pmbi.co.in/ProductList.aspx) is scheme-specific. [PMBI copyright](https://www.pmbi.co.in/copyright.aspx) requires permission for reproduction. No approval was obtained and no rows were copied. A zero price does not mean free.
* Store each verified pack separately. No merging, conversion, range or unit-price inference. A 90-day window is a conservative display policy, not a guarantee of current availability. No public provider sync is enabled.

## Reproducible local SHA-256 inventory

- data/medicines.csv 77d65a198ddc1378bee5dec6aadd58c4148973c40a3b955feaac7d009482565d
- data/india.json b720cd9826ae2444feec013ae56ea548b20d9c8769787dfa4c479adb103abefa
- web/handwriting.json a04afc9bb0b6ebf38cb1435a9c6978699950d7c57766d36bf33e629d0c3b4c96
- docs/rxhandbd-counts.json 741b8cfa5edcb4dc2992cd38b68721b4e5e751b711c3fb7284b828f77f54f542

### 17 December 2026

[Micro Labs fever and pain overview](https://www.microlabsltd.com/therapy/fever-pain-management) explicitly identifies Dolo-650. The local extract adds one use field only, linked by product ID. This undated manufacturer page supplies no current pack price or complete adverse effect information. No other strength inherits that statement. Six structured Indian identities have a sourced use, four have serious-effect text, zero have current prices. Coverage outside this small reference is unknown.

### 18 December 2026

The [NPPA India worksheet, page 22](https://nppa.gov.in/storage/uploads/archive/2019/01/workingsheet-18-5-16.pdf#page=22) identifies Ocid 20 mg capsules and omeprazole. The [Zydus 2025 product list](https://www.zydushealthcare.com/wp-content/uploads/2025/09/Product-List-GST-change.pdf#page=10) also distinguishes Ocid 20 from Ocid DSR. Historical prices were excluded. One Indian identity was added. Only that matching single ingredient and quantity can use the supplementary [NHS UK omeprazole guidance](https://www.nhs.uk/medicines/omeprazole/). This is general ingredient guidance, with no claim about Indian indications or personal suitability. The [Goa FDA booklet](https://dfda.goa.gov.in/images/PDF-DOCUMENTS/indianpharma.pdf#page=5) illustrates three timing positions. The UI presents a tentative reading requiring confirmation. No online photos or private prescription images were added to training.

### 19 December 2026

One historical identity record from [NPPA, 2022 worksheet, page 21](https://nppa.gov.in/uploads/year2022/51-CP-3rd-Phase.pdf#page=21) covers Azee 500 mg tablets. Two tablet identities and limited fact extracts come from [Alkem's PAN 20/40 prescribing information](https://www.alkemlabs.com/pdf/adverse/PAN.pdf). No historical price was added. These sources establish catalog entries only. They cannot establish the spelling on any patient's page. The sample was inspected for development and excluded from independent testing.

### 2026-12-19 • numbered page diagnostic and generic name update

* [Health Copilot sample](https://github.com/shivendra2008/health-copilot/blob/27dba4366c34cdff392a70ac7ffaad6b0966eb34/samples/Handwritten%20Prescription.png), published by shivendra2008, marked demo for testing. One public image read locally for development. SHA-256 b08e759bdb7c598033f2914f1dbdd0b8f1bf3ec2a9aa2c4c6031ba91d0fee217. Three numbered entries according to the [project README](https://github.com/shivendra2008/health-copilot/blob/27dba4366c34cdff392a70ac7ffaad6b0966eb34/README.md). No claim of independent writers, Indian clinical provenance or real patient handwriting. No redistribution or training rights assumed. Exclude this sample from final testing.
* [National Health Mission, India, medical officer module §5.2.3](https://nhm.gov.in/New-Update-2025-26/Whats-new/NCD-Medical-Officers.pdf#page=80), 2025–26 publication path, accessed 2026-12-19. Three generic names and a short hypertension use statement. No dosage import.
* [CDSCO drug data](https://cdscoonline.gov.in/CDSCO/soam/drug_data.jsp), India, dynamic register, entries 2855, 3104 and 3286, accessed 2026-12-19. Five ingredient names only. No transfer of combination uses to individual ingredients or evidence of an exact marketed product.

The two reference updates are limited manual factual extracts. No bulk download, license grant, independent clinical review, price, exact product or new trained weights. Source file hashes and immutable publisher revisions were unavailable for these two extracts. The CSV tracks the reference URL on each row.

### Character experiment and candidate references • 19 December 2026

* [BD word images, Kaggle v1](https://www.kaggle.com/datasets/mamun1113/doctors-handwritten-prescription-bd-dataset) were downloaded in Colab with KaggleHub. The annotation fields are IMAGE, MEDICINE_NAME and GENERIC_NAME. The character target uses the literal lowercased MEDICINE_NAME only. The source does not supply isolated-character targets in these tables. No redistribution rights inferred. Keep trials and crops private.
* [US MedlinePlus amlodipine](https://medlineplus.gov/druginfo/meds/a692044.html) and [telmisartan](https://medlineplus.gov/druginfo/meds/a601249.html) supplement NHM uses with selected adverse effects and precautions. Generic-level only.
* [Torque Ferimac-XT](https://frontend.torquepharma.com/ferimac-xt) describes an Indian iron/folic-acid combination. Its limited examples are labeled as relating to that combination. They do not establish a prescription's exact product, dose, price or other formulations. Clinical summaries are manually extracted, unverified by a clinician. No bulk import. Publisher revisions unavailable.

### Integrated review source check

* [NRCeS national releases](https://www.nrces.in/services/national-releases)
  describes the CDCI Flat Files masters and DISB software. The publisher
  directs implementers to each package's License.txt. The archive bytes
  and License.txt were unavailable during this run. No master records or
  live service schema were imported.
* [RxHandBD v3](https://data.mendeley.com/datasets/dsb5r6vskg/3) reports
  5,578 word crops, 4,463 train and 1,115 test, under CC BY 4.0. The
  [Zenodo release](https://zenodo.org/records/18478741) remains a separate
  version reference. A mirror may share the same handwriting. No new
  independent writer or crop totals are inferred from these links.
* [Prescription regions v2](https://data.mendeley.com/datasets/k62rfd23kz/2)
  describes 200 de-identified Bangladesh pages with YOLO-format boxes,
  CC BY 4.0. [Bilingual prescription pages v2](https://data.mendeley.com/datasets/tg2hm7n2bs/2)
  describes 1,000 Bangladesh prescription images with Bangla and English
  annotations, CC BY 4.0. Package bytes and per-item relationship labels
  were unavailable. No page training was started.

The bundled snapshot has 93 legacy rows, 17 with use statements. The
structured seed has 10 products, 9 with clinical statements and zero price
observations. These counts describe bundled resources. There is no measured
Indian population coverage denominator in this workspace.

### Azithromycin ingredient guidance

For the existing Indian Azee 500 mg tablet identity, the UK NHS [overview](https://www.nhs.uk/medicines/azithromycin/about-azithromycin/) and [side effects](https://www.nhs.uk/medicines/azithromycin/side-effects-of-azithromycin/) were reviewed by the publisher on 30 January 2026 and consulted on 23 December 2026. The local summaries apply only to the recorded single ingredient and strength. Each field retains its source. They establish neither Indian approval nor patient-specific use. The catalog contains no current verified price for this pack.

The Alatrol name record links to [NHS cetirizine guidance](https://www.nhs.uk/medicines/cetirizine/), consulted on 23 December 2026. This is UK ingredient information. It cannot establish a particular strength, brand variant, price or Indian indication.

### Practice sheet references reviewed 23 December 2026

The local CSV stores factual summaries and original links. No upload goes to the reference sites. These references describe ingredients or named products from the stated market. They cannot identify an Indian pack or supply a price.

* [Beximco therapeutic index](https://beximco-pharma.com/cdn/bpl/publications/pdf/bexinfo_Therapeutic_Index.pdf#page=63) for Azithrocin, including gastrointestinal effects.
* [Eskayef](https://skfbd.com/product/esoral-1) for the Esoral ingredient, with [NHS esomeprazole](https://www.nhs.uk/medicines/esomeprazole/) for general guidance and adverse effects.
* [Square](https://www.squarepharma.com.bd/product-details.php?pid=33) for Fexo and its indications, with [NHS fexofenadine](https://www.nhs.uk/medicines/fexofenadine/) for side effects.
* [NHS baclofen](https://www.nhs.uk/medicines/baclofen/) and [NHS adult paracetamol](https://www.nhs.uk/medicines/paracetamol-for-adults/) for ingredient-level information. The existing Ace, Aceta and Napa mappings do not establish a particular variant.

Short names remain blocked from automatic identification. The reviewer may explicitly browse the exact spelling. A brand spelling beside a malformed number cannot establish the missing strength.

### Long-list development review

The new Metformin, Atorvastatin, Levothyroxine, Amoxicillin, Losartan and Cetirizine entries and the expanded Folic Acid entry link to the corresponding NHS ingredient pages. These are general UK summaries, checked on 23 December 2026, with no patient advice, product confirmation or Indian price. [Beximco](https://beximco-pharma.com/cdn/bpl/product/pdf/relentus.pdf) identifies the Bangladesh brand Relentus. The associated information also draws on [MedlinePlus](https://medlineplus.gov/druginfo/meds/a601121.html). A reading from an unlabelled development crop prompted that lookup. It is not a verified label.

### Comparison with public OCR projects

Reviewed the following project documentation. No third-party code, models, datasets or hosted inference were installed or imported. These are architectural comparisons. No scores are comparable to independent prescription item accuracy on our inputs.

| Repository | What its evidence covers | Decision |
|---|---|---|
| [PrescriptionOCR_TrOCR](https://github.com/DaZaiOsamu007/PrescriptionOCR_TrOCR) | PaddleOCR detection and RxHandBD TrOCR. The listed CER and exact match figures are targets. | Keep layout separate from transcription and avoid transmitting prescriptions to the described hosted extractor. No reuse license verified. |
| [doctors-prescription](https://github.com/sanketnaik99/doctors-prescription) | The reported validation score concerns an EMNIST character CNN. | Keep connected handwriting intact. Review local contrast and segmentation independently. No reuse license verified. |
| [SimpleHTR](https://github.com/githubharald/SimpleHTR) | MIT code, IAM word and line recognition with sequence decoding. | Match crop granularity to recognition training. The IAM validation figures cannot establish drug identity. |
| [docTR](https://github.com/mindee/doctr) | Apache 2.0 code, document detection and recognition architectures. | Investigate detection separately if the lightweight layout fallback misses a list. No extra detector enabled here. |
| [EasyOCR](https://github.com/JaidedAI/EasyOCR) | Apache 2.0 code, CRAFT and CRNN. | General text detection does not supply medicine-to-instruction links. |
| [Microsoft TrOCR](https://github.com/microsoft/unilm/tree/master/trocr) | IAM checkpoints and text recognition evaluation. The repository refers to its root license and component-specific terms. | Retain the maintainer's private checkpoint. Public pretrained weights do not reproduce it. |

Two additional Bangladesh references were checked after the unlabelled development run. [Opsonin Renova](https://www.opsonin-pharma.com/uploads/pdf/pdf_1613639592.pdf) and [NHS paracetamol](https://www.nhs.uk/medicines/paracetamol-for-adults/) support the ingredient note. [ACI Cartilex](https://www.aci-bd.com/Brand/Cartilex.pdf) describes a combination for the plain brand. Do not transfer it to [Cartilex Plus](https://www.aci-bd.com/Brand/Cartilex%20Plus.pdf). Neither a confirmed product nor an Indian price follows from a name alone.

### External line-reader comparison, 24 December 2026

The [khedim model card](https://huggingface.co/khedim/Medical-Prescription-OCR)
describes a 61.6M-parameter TrOCR-small trained on entire line crops
(20,250 train, 2,526 validation, 2,517 test). It reports a line CER of
0.0184 with four final evaluation beams. Its full-prescription word metric
does not measure missed detections or exact medicine identities. The card
does not establish independent Indian writers, coverage of difficult
handwriting, or the equivalence of the line data to our phone photographs.
File access requests contact sharing. No terms were accepted, files obtained,
rights assumed or weights deployed. See the local comparison in submission.md.
