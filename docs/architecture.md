# Implemented architecture

The college slides propose Python with Flask or Django and MySQL. The current project is a single-machine research prototype. Its bounded Python HTTP server listens only on loopback. It does not provide multi-host isolation, TLS termination, distributed jobs or production authentication. SQLite transactions are sufficient for local writes. A public or shared installation would need a security review, a supported identity provider or framework and a deployment design. Do not expose this server on a network.

```mermaid
flowchart LR
  A[Browser files or camera] --> B[Local decode and bounded Poppler subprocess]
  B --> C[Oriented preview and PDF word coordinates]
  C --> D[Optional YOLO or projection lines or manual Canvas]
  D --> E[Local TrOCR]
  E --> F[Parse literal fields and generate candidates]
  F --> G{Evidence consistent?}
  G -->|no| H[Review or abstain]
  G -->|candidate| I[Local references and price filter]
  I --> J[Candidate details]
  H --> K[User corrections]
  J --> K
  K -->|signed in and opt in| L[(Private SQLite history)]
  M[Reviewed offline imports] --> I
```

Page coordinates refer to the rotated, resized preview. Rotation invalidates that page's previous readings. PDF text is considered only for agreement within the crop. A match requires visual OCR. Failed or hidden text cannot supply instructions. The optional YOLO weights were absent in the checked installation. Line proposals are limited to 16 per page and can include headers. Extraction cannot reliably split multiple products on one line or link a separate instruction line.

```mermaid
erDiagram
  PATIENT ||--o{ SESSION : owns
  PATIENT ||--o{ PRESCRIPTION : saves
  DOCTOR o|--o{ PRESCRIPTION : optional
  PRESCRIPTION ||--|{ PRESCRIPTION_ITEM : contains
  PRESCRIPTION_ITEM ||--o{ CORRECTION : records
  PRODUCT o|--o{ PRESCRIPTION_ITEM : nullable
  PRODUCT ||--o{ COMPOSITION : includes
  INGREDIENT ||--o{ COMPOSITION : identifies
  PRODUCT ||--o{ CLINICAL : describes
  PRODUCT ||--o{ PRICE : observations
  SOURCE ||--o{ PRODUCT : identifies
  SOURCE ||--o{ CLINICAL : supports
  SOURCE ||--o{ PRICE : supports
```

The additive schema lives in prescription/accounts.py and prescription/catalog.py. Patient IDs are stored on prescriptions. Items store original text, separate dose, frequency, route and duration, evidence JSON and review state. Candidate IDs remain in the evidence. Product foreign keys stay null because there is no qualified confirmation workflow. Browser-supplied readings are user records, never trusted clinical labels. History deletion cascades to items and corrections. Existing reference tables and old local predictions are retained, without a public export route. Protect the machine account and disk. SQLite and backups are not encrypted by this project. Deletion does not guarantee forensic erasure.

## Reader workspace and evidence coordinates

The upload server still decodes and validates each file. For a supported
still image the browser keeps an EXIF-oriented source canvas when its
dimensions match the server's validation result. A resized canvas goes to
layout detection and its bounds scale back into source pixels. Source crops
go to OCR as PNG within the upload budget, with a JPEG fallback. PDF
coordinates refer to the bounded Poppler raster. Rotation transforms
rectangles and preserves item IDs and corrections. Zoom uses CSS width
and scrolling, so source coordinates stay stable.

The first OCR pass retains the raw transcription. Optional single-crop
decoding stores greedy and beam outputs from one encoder pass, plus a
token-limit flag. Name alternatives stay review-only. Typed instruction
spans point into the literal OCR text. Neighboring strips keep their own
text and require association review. SQLite stores the written issue date,
save timestamp and optional operator-maintained doctor specialty. Uploaded
images live in browser memory and are omitted from text history.
