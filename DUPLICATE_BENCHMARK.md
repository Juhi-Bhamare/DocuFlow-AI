# DocuFlow AI - Duplicate Detection Benchmark

## 1. Executive Summary

DocuFlow AI implements a three-level duplicate detection
system for financial documents using deterministic
fingerprinting and conservative review policies.

The system supports:

- Exact file duplicate detection
- Normalized document text matching
- Financial identity matching
- Account-scoped comparisons
- Fingerprint version compatibility
- Duplicate review decisions
- Early termination of unnecessary AI processing
- Preservation of existing document review warnings

### Verified Results

| Metric | Result |
|---|---:|
| Component and mocked integration tests | 78/78 |
| End-to-end integration tests | 12/12 |
| Combined tests passed | 90/90 |
| End-to-end scenario pass rate | 100% |
| Exact duplicate early exits | 2/2 |
| Expected duplicate matches | 6/6 |
| Expected non-matches | 6/6 |
| Observed false positives | 0 |
| Observed false negatives | 0 |
| Integration evaluation duration | 23.721 seconds |

These results represent controlled synthetic test scenarios,
not independently validated production accuracy.

## 2. Evaluation Environment

Benchmark date: 05 December 2026

Hardware:

- Intel Core Ultra 7 255H
- NVIDIA GeForce RTX 5050 Laptop GPU
- 8 GB GPU VRAM
- 24 GB RAM
- 1 TB SSD

Software:

- Windows 11
- Python 3.11.9
- Ollama 0.40.21
- Qwen3 4B
- Tesseract OCR 5.4.0
- Pydantic 2.14.4
- pypdf 7.2.0
- pypdfium2 5.15.2
- pytesseract 0.3.13

Duplicate fingerprinting uses Python standard library
modules and does not require a GPU or external AI API.

## 3. System Architecture

```mermaid
flowchart TD
    A[Uploaded PDF] --> B[SHA-256 File Hash]
    B --> C{Exact File Match?}
    C -->|Yes| D[Hold Registration]
    C -->|No| E[Document Router]
    E --> F[PDF Extraction and OCR]
    F --> G[Document Classification]
    G --> H[Financial Extraction and Validation]
    H --> I[Normalized Text Fingerprint]
    H --> J[Financial Identity Fingerprint]
    I --> K[Duplicate Comparison Engine]
    J --> K
    K --> L[Duplicate Review Policy]
    L --> M[Consolidated Review Decision]
    D --> M
```

## 4. Implementation Components

| Component | Responsibility |
|---|---|
| file_hasher.py | Exact file SHA-256 fingerprinting |
| text_hasher.py | Normalized text fingerprinting |
| financial_identity.py | Structured financial fingerprinting |
| duplicate_detector.py | Account-scoped fingerprint comparison |
| duplicate_review_policy.py | Duplicate handling decisions |
| duplicate_aware_pipeline.py | Integration with document processing |
| test_duplicate_detection.py | End-to-end evaluation |

The existing document router remains independently
usable and was not replaced by duplicate detection logic.

## 5. Level 1 - Exact File Detection

The file hashing service generates SHA-256 fingerprints
from the original binary contents of uploaded files.

Implementation details:

- Binary file reading
- Incremental hashing
- 64 KiB reading chunks
- Maximum file size of 10 MiB
- Empty file rejection
- Missing file rejection
- Directory rejection
- 64-character hexadecimal fingerprints

Renaming a file does not change its SHA-256 fingerprint.

An exact fingerprint match triggers an early exit
before document extraction, OCR or AI inference.

## 6. Level 2 - Normalized Text Detection

Extracted document text is normalized before hashing.

Normalization rules:

- Unicode NFC normalization
- Leading and trailing whitespace removal
- Consecutive whitespace normalization
- Preservation of letter case
- Preservation of punctuation
- Preservation of numerical values
- Preservation of currency symbols
- Preservation of word order

Generated page markers are excluded by collecting
individual page text directly.

Normalization version: 1.0

Matching normalized text fingerprints indicate
potential document duplication.

## 7. Level 3 - Financial Identity Detection

Financial identity fingerprints are generated from
validated structured document fields.

| Invoice | Receipt |
|---|---|
| Invoice number | Receipt number |
| Vendor name | Merchant name |
| Invoice date | Receipt date |
| Currency | Currency |
| Invoice total | Total paid |

The document type and fingerprint version are also
included in the canonical identity representation.

Missing essential fields prevent financial
fingerprint generation.

Monetary values are normalized using exact Decimal
representations without floating-point conversion.

Financial identity version: 1.0

Financial identity matches require manual verification
because matching identities do not guarantee that every
financial field or document detail is identical.

## 8. Duplicate Match Priority

| Priority | Match type |
|---:|---|
| 1 | exact_file |
| 2 | normalized_text |
| 3 | financial_identity |
| 4 | no_match |

The comparison engine preserves all available matching
evidence and identifies the strongest match.

Matches are sorted by match priority and document ID.

Exact-file early exits only contain file-level evidence
because additional document processing is skipped.

## 9. Account Isolation

Each fingerprint record contains:

- Document ID
- Account scope ID
- File fingerprint
- Optional text fingerprint
- Optional financial fingerprint
- Text normalization version
- Financial identity version

Documents belonging to different account scopes are
excluded from duplicate comparisons.

Self-comparisons are excluded.

Duplicate existing document IDs are rejected within
the relevant comparison scope.

This provides preliminary logical isolation.

Authentication, authorization and database-enforced
tenant isolation are not implemented in this phase.

## 10. Duplicate Review Policy

| Match type | Action | Block automatic registration |
|---|---|---|
| exact_file | hold_exact_duplicate | Yes |
| normalized_text | manual_review | Yes |
| financial_identity | manual_review | Yes |
| no_match | continue_processing | No, unless another check requires review |

No document is automatically deleted.

A no-match result does not constitute financial approval.

The consolidated pipeline preserves review warnings
from OCR, classification, missing information and
financial validation.

These registration flags are policy outputs rather
than database-enforced restrictions.

## 11. Automated Component Testing

| Component | Passed | Runtime |
|---|---:|---:|
| File hashing | 10/10 | 0.103 s |
| Text hashing | 14/14 | 0.004 s |
| Financial identity | 17/17 | 0.002 s |
| Duplicate comparison | 16/16 | 0.002 s |
| Duplicate review policy | 9/9 | 0.001 s |
| Duplicate-aware pipeline | 12/12 | 0.038 s |
| Total | 78/78 | 0.150 s |

The duplicate-aware pipeline component tests use a mocked
document router with actual fingerprinting and duplicate
comparison services.

## 12. End-to-End Evaluation Methodology

The integration suite uses:

- Existing synthetic digital invoice fixtures
- Existing synthetic scanned invoice fixtures
- Exact binary file copies
- PDFs rewritten with different metadata
- Newly generated invoice layouts
- Synthetic receipt PDFs
- Incomplete financial documents
- Unsupported document categories
- Simulated account scopes

The original invoice and receipt are retained as
temporary in-memory reference fingerprint records.

Other test documents are compared against these records.

Actual PDF extraction, OCR where applicable, local AI
inference and financial validation are performed.

Router calls are monitored to verify that exact duplicate
matches bypass document processing.

Temporary generated fixtures are removed after evaluation.

## 13. End-to-End Evaluation Results

| ID | Scenario | Actual Match | Review | Seconds |
|---|---|---|---|---:|
| 1 | First invoice upload | No match | No | 4.689895 |
| 2 | Identical renamed invoice | Exact file | Yes | 0.000902 |
| 3 | Modified PDF metadata | Normalized text | Yes | 2.007042 |
| 4 | Redesigned invoice | Financial identity | Yes | 2.269996 |
| 5 | Different invoice identifier | No match | No | 2.132452 |
| 6 | Identical file in another account | No match | No | 2.164133 |
| 7 | Scanned invoice copy | Financial identity | Yes | 2.903141 |
| 8 | First receipt upload | No match | No | 2.484487 |
| 9 | Identical receipt re-upload | Exact file | Yes | 0.001003 |
| 10 | Reformatted receipt | Financial identity | Yes | 2.232507 |
| 11 | Incomplete invoice | No match | Yes | 1.923432 |
| 12 | Unsupported document | No match | Yes | 0.867199 |

All 12 integration scenarios passed.

## 14. Duplicate Detection Metrics

For this controlled evaluation, a positive result means
an expected duplicate fingerprint match.

| Metric | Count |
|---|---:|
| True positives | 6 |
| True negatives | 6 |
| False positives | 0 |
| False negatives | 0 |

| Metric | Observed value |
|---|---:|
| Precision | 100% |
| Recall | 100% |
| F1 score | 100% |
| Accuracy | 100% |

### Strongest Match Distribution

| Match type | Count |
|---|---:|
| Exact file | 2 |
| Normalized text | 1 |
| Financial identity | 3 |
| No match | 6 |

These metrics apply only to the twelve controlled
integration scenarios and must not be generalized
to real-world documents.

## 15. Early-Exit Performance

### Invoice

Original processing:

4.689895 seconds

Exact duplicate processing:

0.000902 seconds

Observed speedup:

5199.44 times

Observed processing-time reduction:

Approximately 99.98%.

### Receipt

Original processing:

2.484487 seconds

Exact duplicate processing:

0.001003 seconds

Both exact duplicates resulted in zero document
router calls.

The measured speedup comes from avoiding unnecessary
document extraction and AI inference.

It is not an improvement in the underlying model's
inference speed.

The measurements are from a single evaluation run.
Model loading, caching, hardware state and filesystem
performance can influence timing.

## 16. Review Policy Verification

The integration tests confirmed:

- Exact invoice duplicates were held.
- Exact receipt duplicates were held.
- Text duplicates required manual review.
- Financial identity matches required manual review.
- Cross-account matching was excluded.
- OCR warnings were preserved.
- Missing financial field warnings were preserved.
- Unsupported documents were blocked from automatic
  registration.
- No-match results did not override existing review
  requirements.

The scanned invoice matched through financial identity
while preserving the mandatory OCR review warning.

The metadata-modified invoice preserved both normalized
text and financial identity matching evidence.

## 17. Security and Data Integrity

Implemented safeguards:

- File size restrictions
- Empty file rejection
- Fingerprint validation
- Version-compatible comparison
- Logical account scope filtering
- Immutable fingerprint record models
- Duplicate document ID rejection
- Missing financial identity exclusion
- Source file hash verification after processing
- Conservative duplicate review policies

The source file hash verification detects many file
modifications but does not guarantee protection against
all concurrent file changes.

Secure immutable upload storage will be required.

## 18. Known Limitations

Current limitations include:

- Small synthetic evaluation dataset
- No independent real-world duplicate benchmark
- No persistent fingerprint database
- No authenticated user accounts
- No database-level account isolation
- No transactional duplicate registration enforcement
- No concurrent-upload protection
- No fuzzy business name matching
- No semantic document similarity
- No automated human approval workflow
- Potential OCR and AI extraction errors
- No automatic detection of every conflicting document
  with the same reference but a different amount
- Financial fingerprints unavailable when essential
  identity fields are missing

Matching financial fingerprints do not independently
prove that documents describe the same transaction.

Different spellings, formatting differences not covered
by normalization and incorrect extracted fields can
prevent duplicate matches.

No-match results only indicate the absence of matching
available fingerprints in the supplied reference records.

## 19. Future Development

Planned improvements:

- PostgreSQL fingerprint persistence
- Account-scoped database indexes
- Transactional duplicate registration safeguards
- Authenticated document ownership
- Secure upload storage
- Human duplicate review workflows
- Review audit history
- Duplicate conflict detection
- Broader real-world evaluation datasets
- API and frontend integration

These improvements remain pending.

## 20. Reproduction Instructions

Activate the existing Python virtual environment.

Run component tests from the project root:

```powershell
python -m backend.app.services.file_hasher
python -m backend.app.services.text_hasher
python -m backend.app.services.financial_identity
python -m backend.app.services.duplicate_detector
python -m backend.app.services.duplicate_review_policy
python -m backend.app.services.duplicate_aware_pipeline
```

Start the local Ollama server before running the live
integration evaluation.

The existing Qwen3 4B model and OCR configuration
must be available.

Run:

```powershell
python -m scripts.test_duplicate_detection
```

Expected successful summary:

```text
Tests Passed: 12/12
Tests Failed: 0
End-to-End Pass Rate: 100.00%
Exact Duplicate Early Exits: 2
Temporary Fixtures Cleaned: True

ALL 12 DUPLICATE DETECTION TESTS PASSED
```

Execution times may vary between runs.

## 21. Conclusions

DocuFlow AI successfully demonstrated three-level
duplicate document detection across the evaluated
digital invoices, scanned invoices and receipts.

The implementation combines deterministic fingerprinting,
local AI extraction, account-scoped comparison and
conservative review policies.

All 78 component and mocked integration tests and
all 12 live integration tests passed.

Persistent storage, authenticated access controls,
transactional enforcement and broader independent
evaluation are required before production deployment.
