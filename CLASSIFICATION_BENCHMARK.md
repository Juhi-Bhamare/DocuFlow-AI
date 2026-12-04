# DocuFlow AI - Document Classification and Routing Benchmark

## 1. Executive Summary

This report documents the development and evaluation of the local
document classification, receipt extraction, financial validation,
and intelligent routing components of DocuFlow AI.

The system combines local large language model inference,
structured output validation, deterministic verification, and
conservative manual-review policies.

### Key Results

| Metric | Measured Result |
|---|---:|
| Classification smoke tests | 13/13 |
| Classification benchmark accuracy | 95.83% |
| Classification benchmark documents | 24 |
| Classification macro F1-score | 0.9580 |
| Receipt schema tests | 10/10 |
| Final receipt extraction tests | 17/17 |
| Receipt regression field accuracy | 100% |
| Receipt pipeline tests | 11/11 |
| Mocked document router tests | 14/14 |
| End-to-end integration tests | 14/14 |
| End-to-end extracted fields | 87/87 |

These results describe controlled synthetic evaluation datasets.
They do not establish real-world production accuracy.

---

## 2. Evaluation Environment

### Hardware

- Processor: Intel Core Ultra 7 255H
- GPU: NVIDIA GeForce RTX 5050 Laptop GPU
- GPU memory: 8 GB
- System memory: 24 GB
- Storage: 1 TB SSD

### Software

- Operating system: Windows 11
- Python: 3.11.9
- Local inference runtime: Ollama
- Language model: Qwen3 4B
- Model context configuration: 4096 tokens
- Structured validation: Pydantic
- PDF extraction: pypdf
- PDF rendering: pypdfium2
- OCR: Tesseract
- Image preprocessing: Pillow

All evaluated AI inference was performed locally.

No mandatory paid AI APIs were required.

---

## 3. Supported Document Categories

| Category | Description |
|---|---|
| Invoice | A document billing for goods or services |
| Receipt | A document acknowledging received payment |
| Other | An identifiable unsupported document |
| Unknown | A document with insufficient or conflicting information |

Paid invoices remain invoices when their primary purpose
is recording the original bill.

Receipts referencing invoices remain receipts when their
primary purpose is acknowledging payment.

The application does not rely exclusively on individual keywords.

---

## 4. Classification Architecture

```mermaid
flowchart TD
    A[Document Text] --> B[Classification Instructions]
    B --> C[Few-shot Examples]
    C --> D[Local Qwen3 Model]
    D --> E[Pydantic Validation]
    E --> F[Evidence Verification]
    F --> G{Evidence Supported?}
    G -->|Yes| H[Classification Result]
    G -->|No| I[Unknown Category]
```

Classification output contains:

- Document category
- Classification reason
- Supporting document excerpts

The classifier does not expose uncalibrated model-generated
confidence percentages.

---

## 5. Classification Prompt Development

### Initial Zero-shot Experiment

The initial classifier incorrectly categorized a valid
payment receipt as unknown.

The model recognized the receipt title and payment information
but produced an unnecessarily cautious classification.

The initial test run stopped at the second live test.

Therefore, a complete zero-shot accuracy baseline was not measured.

### Few-shot Optimization

Four labeled examples were introduced:

1. Invoice
2. Receipt
3. Other document
4. Unknown document

The instructions were also simplified to distinguish the
primary purpose of invoices and receipts.

### Regression Results

- Live AI classifications: 7/7 correct
- Defensive and mocked tests: 6/6 passed
- Total classifier tests: 13/13 passed

The original receipt classification failure was resolved.

---

## 6. Classification Evidence Verification

Supporting excerpts are checked against the actual
document after whitespace normalization.

Definite classifications without supporting evidence
are downgraded to unknown.

Classifications containing invented excerpts are also
downgraded to unknown.

Few-shot example text is not included in the source
used for evidence verification.

### Important Limitation

Textual evidence verification establishes that an excerpt
exists within the document.

It does not establish that the excerpt logically proves
the predicted document category.

---

## 7. Classification Evaluation Dataset

Dataset location:

tests/fixtures/classification_dataset.json

The dataset contains 24 synthetic English documents.

| Category | Documents |
|---|---:|
| Invoice | 6 |
| Receipt | 6 |
| Other | 6 |
| Unknown | 6 |
| Total | 24 |

Each record contains:

- Unique identifier
- Document name
- Expected category
- Difficulty label
- Document text

Only the document text is provided to the classifier.

Expected labels are used exclusively during evaluation.

The dataset is separate from the few-shot examples.

---

## 8. Classification Evaluation Metrics

Accuracy measures the proportion of correct classifications.

Precision measures the proportion of predictions for
a category that are correct.

Recall measures the proportion of actual examples of
a category that are correctly identified.

F1-score is the harmonic mean of precision and recall.

Macro averaging gives equal weight to each category.

Inference errors are included in the evaluation denominator.

Five evaluation algorithm tests passed.

---

## 9. Classification Benchmark Results

### Overall Results

| Metric | Result |
|---|---:|
| Documents evaluated | 24 |
| Successful inference requests | 24 |
| Correct classifications | 23 |
| Incorrect classifications | 1 |
| Inference errors | 0 |
| Accuracy | 95.83% |
| Macro precision | 0.9643 |
| Macro recall | 0.9583 |
| Macro F1-score | 0.9580 |
| Evidence validation | 24/24 |
| Definite predictions with verified evidence | 19/19 |
| Downgraded classifications | 0 |

Initial synthetic classification accuracy target: 95%.

Measured result: 95.83%.

Target status: MET on this dataset.

### Confusion Matrix

Rows represent actual categories.

Columns represent predicted categories.

| Actual / Predicted | Invoice | Receipt | Other | Unknown | Error |
|---|---:|---:|---:|---:|---:|
| Invoice | 6 | 0 | 0 | 0 | 0 |
| Receipt | 0 | 6 | 0 | 0 | 0 |
| Other | 0 | 0 | 6 | 0 | 0 |
| Unknown | 1 | 0 | 0 | 5 | 0 |

### Category-level Results

| Category | Precision | Recall | F1-score | Support |
|---|---:|---:|---:|---:|
| Invoice | 0.8571 | 1.0000 | 0.9231 | 6 |
| Receipt | 1.0000 | 1.0000 | 1.0000 | 6 |
| Other | 1.0000 | 1.0000 | 1.0000 | 6 |
| Unknown | 1.0000 | 0.8333 | 0.9091 | 6 |

### Difficulty-level Results

| Difficulty | Correct | Accuracy |
|---|---:|---:|
| Easy | 7/7 | 100.00% |
| Medium | 10/10 | 100.00% |
| Hard | 6/7 | 85.71% |

Difficulty labels were manually assigned.

### Performance

| Metric | Result |
|---|---:|
| Average classification time | 0.878 s |
| Median classification time | 0.884 s |
| Maximum classification time | 1.157 s |
| Average input tokens | 693.29 |
| Maximum input tokens | 726 |
| Average output tokens | 71.88 |
| Maximum output tokens | 98 |
| Total evaluation time | 21.091 s |

---

## 10. Classification Failure Analysis

Failed document: CLS-024.

Document category: Partial unidentified financial document.

Expected category: Unknown.

Predicted category: Invoice.

The document contained a reference number, service
description, date, and financial amount.

It did not contain sufficient billing context to
establish that it was an invoice.

All supporting evidence existed in the original text.

The failure was therefore semantic rather than an
invented-evidence failure.

The production classifier was not modified specifically
to pass this benchmark case.

Instead, conservative routing checks were introduced.

Because this case informed the routing rules, its later
routing test is considered a regression test.

---

## 11. Receipt Extraction Schema

The receipt schema supports eight required but nullable fields.

| Field | Meaning |
|---|---|
| receipt_number | Receipt or transaction identifier |
| merchant_name | Payment recipient |
| receipt_date | Receipt or payment date |
| currency | Three-letter currency code |
| subtotal | Explicit pre-tax subtotal |
| tax | Explicit tax amount |
| total_paid | Final reported transaction payment |
| payment_method | Explicit payment method |

Monetary values use Decimal.

Missing financial information is represented by null.

Explicit zero tax is distinguished from missing tax.

All 10 receipt schema test scenarios passed.

---

## 12. Receipt Extraction Optimization

Six synthetic receipt documents containing 48 expected
field values were used during development.

### Experiment 1: Zero-shot Extraction

| Metric | Result |
|---|---:|
| Tests passed | 7/10 |
| Correct fields | 38/48 |
| Field accuracy | 79.17% |
| Average successful extraction time | 1.503 s |

Observed failures:

1. Invalid decimal formatting
2. Unsupported subtotal extraction
3. Missing payment date

A diagnostic inference reproduced the malformed
monetary value:

500.0:00

Pydantic correctly rejected this value.

No automatic punctuation repair was introduced.

### Experiment 2: Few-shot Extraction

Three receipt examples were added.

The examples demonstrated:

- Missing fields represented as null
- Correct decimal formatting
- Payment date extraction
- Receipt identifiers distinct from invoice references
- Cash tendered distinct from transaction cost
- Explicit subtotal and zero-tax handling

| Metric | Result |
|---|---:|
| Tests passed | 10/11 |
| Correct fields | 47/48 |
| Field accuracy | 97.92% |
| Average extraction time | 1.083 s |

The malformed decimal and missing payment date failures
were resolved in the regression tests.

However, the model continued interpreting an individual
parking fee as an explicit subtotal.

### Experiment 3: Deterministic Subtotal Verification

A rule-based source verification layer was introduced.

| Metric | Result |
|---|---:|
| Tests passed | 17/17 |
| Correct final fields | 48/48 |
| Final field accuracy | 100.00% |
| Unsupported subtotals suppressed | 1 |
| Average extraction time | 1.065 s |
| Average input tokens | 890.67 |
| Maximum input tokens | 912 |
| Average output tokens | 86.00 |

### Optimization Comparison

| Strategy | Correct Fields | Accuracy |
|---|---:|---:|
| Zero-shot | 38/48 | 79.17% |
| Few-shot | 47/48 | 97.92% |
| Few-shot and source verification | 48/48 | 100.00% |

Total observed improvement: approximately 20.83 percentage points.

These results use the same six development documents.

They represent regression performance, not an
independent estimate of real-world extraction accuracy.

The final result measures the combined extraction system,
not raw language model accuracy.

---

## 13. Deterministic Subtotal Verification

The verifier recognizes selected English subtotal labels:

- Subtotal
- Sub Total
- Pre-tax Total
- Total Before Tax

It supports selected plain, Western-grouped, and
Indian-grouped monetary formats.

The extracted subtotal must match an explicitly
identified source subtotal.

Unsupported or conflicting amounts are suppressed
and generate manual-review warnings.

The verifier does not automatically invent a replacement
amount.

### Verification Tests

| Scenario | Result |
|---|---|
| Unsupported subtotal | Passed |
| Valid grouped subtotal | Passed |
| Incorrect subtotal amount | Passed |
| Conflicting subtotals | Passed |
| Missed explicit subtotal | Passed |
| Multiline subtotal | Passed |

The verifier currently covers subtotal only.

Other extracted financial fields require additional
source-verification mechanisms.

---

## 14. Receipt Financial Validation

Financial validation uses deterministic Decimal arithmetic.

Expected total = Subtotal + Tax

Difference = Reported total paid - Expected total

### Financial Statuses

| Status | Meaning |
|---|---|
| Balanced | Reported amounts satisfy the arithmetic rule |
| Mismatch | Reported amounts differ from the expected total |
| Incomplete | Required financial information is unavailable |

The receipt pipeline preserves:

- Extraction verification warnings
- Missing-field warnings
- Financial validation warnings

A balanced receipt may still require manual review.

All 11 receipt pipeline tests passed.

This includes two live AI integration tests and
nine deterministic or mocked tests.

Balanced arithmetic does not establish source accuracy,
document authenticity, or authorization for payment.

---

## 15. Intelligent Document Routing

The document router extracts each PDF once.

The resulting document text is reused for classification
and the selected financial processing pipeline.

```mermaid
flowchart TD
    A[PDF Upload] --> B[Hybrid PDF Extraction]
    B --> C[Document Classification]
    C --> D{Routing Eligibility}
    D -->|Invoice| E[Invoice Pipeline]
    D -->|Receipt| F[Receipt Pipeline]
    D -->|Other| G[Unsupported]
    D -->|Unknown or Blocked| H[Manual Review]
    E --> I[Unified Processing Result]
    F --> I
    G --> I
    H --> I
```

### Routing Rules

| Classification | Condition | Route |
|---|---|---|
| Invoice | Recognizable billing indicators | Invoice |
| Receipt | Recognizable payment indicators | Receipt |
| Invoice or receipt | Insufficient indicators | Manual review |
| Other | Unsupported document type | Unsupported |
| Unknown | Insufficient classification evidence | Manual review |

The original classification is preserved even when
the routing decision blocks financial processing.

All 14 mocked document router tests passed.

---

## 16. End-to-End Integration Evaluation

The integration evaluation uses real PDF files,
actual OCR, local Qwen3 inference, and the production
financial processing pipelines.

Mocks with wraps are used only to observe real service
calls and verify execution counts.

### Test Distribution

| Document Type | Count |
|---|---:|
| Digital invoices | 4 |
| Scanned invoices | 4 |
| Hybrid invoice | 1 |
| Digital receipts | 2 |
| Scanned receipt | 1 |
| Unsupported document | 1 |
| Ambiguous document | 1 |
| Total | 14 |

### Results

| Metric | Result |
|---|---:|
| Documents tested | 14 |
| Tests passed | 14 |
| Tests failed | 0 |
| End-to-end pass rate | 100.00% |
| Invoice fields in passed cases | 63/63 |
| Receipt fields in passed cases | 24/24 |
| Total fields in passed cases | 87/87 |
| Temporary fixture cleanup | Passed |

### Processing Performance

| Extraction Method | Average Processing Time |
|---|---:|
| Digital text | 2.173 s |
| OCR | 2.719 s |
| Hybrid | 2.835 s |

Total integration test time: 34.101 seconds.

The digital processing average includes unsupported
and blocked documents, which do not execute a
financial extraction pipeline.

Therefore, these timings are not directly equivalent
workload comparisons.

---

## 17. Routing Protection Regression

The ambiguous document from the classification
benchmark was converted into a digital PDF.

During end-to-end testing:

- AI classification: Invoice
- Routing decision: Manual review
- Invoice pipeline executed: No
- Receipt pipeline executed: No
- Review required: Yes
- Test result: Passed

The classifier's original mistake remained visible.

The routing eligibility layer prevented inappropriate
financial processing.

This demonstrates the value of deterministic safeguards
around probabilistic AI components.

---

## 18. OCR Review Policy

Every document containing OCR-derived text requires
manual verification.

This policy remains active even when:

- OCR confidence is high
- Classification succeeds
- Financial extraction succeeds
- Financial arithmetic is balanced

The unified router preserves OCR review warnings.

All six OCR-containing integration documents were
flagged for manual review.

---

## 19. Reproduction Commands

Run these commands from the project root with the
Python virtual environment activated.

Start the configured local Ollama server before
executing live AI evaluations.

### Classification Schema

```powershell
python -m backend.app.schemas.document_classification
```

### Document Classifier

```powershell
python -m backend.app.services.document_classifier
```

### Classification Benchmark

```powershell
python -m scripts.evaluate_classification
```

### Receipt Schema

```powershell
python -m backend.app.schemas.receipt
```

### Receipt Extraction

```powershell
python -m backend.app.services.receipt_extractor
```

### Receipt Processing Pipeline

```powershell
python -m backend.app.services.receipt_pipeline
```

### Document Router

```powershell
python -m backend.app.services.document_router
```

### End-to-End Integration Evaluation

```powershell
python -m scripts.test_document_routing
```

The end-to-end test creates and automatically cleans
up temporary synthetic PDF fixtures.

---

## 20. Known Limitations

1. Evaluation datasets are small and synthetic.

2. Classification evaluation is English-only.

3. Receipt extraction development tests were reused
   during optimization.

4. Correct null values contribute to field accuracy.

5. Routing heuristics recognize selected English
   billing and payment indicators.

6. Unusual document layouts may be routed to
   manual review unnecessarily.

7. Evidence verification does not establish
   semantic correctness.

8. Subtotal verification does not verify every
   extracted financial field.

9. The arithmetic validator does not fully support
   discounts, tips, refunds, or additional charges.

10. Long-document processing remains limited by
    a temporary serialized input size restriction.

11. Prompt injection defenses are preliminary.

12. Processing times depend on hardware, model
    loading, caching, and document complexity.

13. PDF parsing and resource limits require further
    security testing before public deployment.

14. Review flags exist, but a complete human
    approval workflow has not yet been implemented.

15. The routing regression cases are not an
    independent benchmark of routing generalization.

---

## 21. Future Evaluation and Improvements

- Larger independently labeled document datasets
- Real-world anonymized financial documents
- Independent receipt extraction benchmark
- Multilingual classification and routing
- Per-field precision and recall
- Critical financial field evaluation
- Broader source-grounding verification
- Adversarial prompt injection evaluation
- Routing false-positive and false-negative analysis
- Long-document processing
- Human approval and correction workflows
- Automated regression testing
- Persistent machine-readable benchmark reports

---

## 22. Conclusion

DocuFlow AI successfully integrates local document
classification, receipt extraction, financial validation,
and conservative document routing.

The system achieved 95.83% classification accuracy
on a 24-document synthetic benchmark.

The optimized receipt extraction system correctly
returned all 48 expected field values on six
development regression documents.

The unified document processing workflow passed
all 14 controlled end-to-end integration tests.

These results establish a functional local prototype
with measurable performance and explicit limitations.

Further independent evaluation and security testing
are required before production deployment.
