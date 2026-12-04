# DocuFlow AI - OCR Benchmark Report

## 1. Overview

This report documents the initial evaluation of the local
document extraction and OCR subsystem in DocuFlow AI.

The objective is to measure recognition quality, processing
performance, multilingual capabilities, robustness, and
manual review behavior for financial documents.

All reported experiments were conducted using synthetic
documents on a local Windows development environment.

Evaluation date: December 5, 2026

These results represent an initial engineering baseline,
not production-level accuracy claims.


## 2. Hardware Environment

| Component | Specification |
|---|---|
| Processor | Intel Core Ultra 7 255H |
| GPU | NVIDIA GeForce RTX 5050 Laptop GPU |
| GPU Memory | 8 GB |
| System Memory | 24 GB |
| Storage | 1 TB SSD |
| Operating System | Windows 11 |
| Python | 3.11.9 |

OCR processing is CPU-based.

Local language model inference uses the NVIDIA GPU
through Ollama.


## 3. Software Environment

| Component | Version |
|---|---|
| Python | 3.11.9 |
| Ollama | 0.40.21 |
| Language Model | Qwen3 4B |
| Tesseract OCR | 5.4.0.20240606 |
| pytesseract | 0.3.13 |
| pypdf | 7.2.0 |
| pypdfium2 | 5.15.2 |
| Pillow | 13.0.0 |
| Pydantic | 2.14.4 |
| ReportLab | 5.1.3 |

The system operates locally without mandatory paid
OCR or language model APIs.


## 4. Document Processing Architecture

```mermaid
flowchart TD
    A[PDF Document] --> B[Digital Text Inspection]
    B --> C{Text Available on Page}
    C -->|Yes| D[Digital Text Extraction]
    C -->|No| E[PDF Page Rendering]
    E --> F[Image Preprocessing]
    F --> G[Tesseract OCR]
    G --> H[OCR Confidence and Metadata]
    D --> I[Combined Document Text]
    H --> I
    I --> J[Input Size Protection]
    J --> K[Qwen3 Structured Extraction]
    K --> L[Pydantic Schema Validation]
    L --> M[Financial Verification]
    M --> N[Combined Review Decision]
```

Digital and image-only pages can be processed within
the same PDF document.

Unreadable OCR pages cause processing to fail rather
than being silently discarded.


## 5. Synthetic PDF Dataset

The initial PDF dataset contains four distinct invoice
examples and their scanned equivalents.

| Document | Pages | Expected Financial Status |
|---|---:|---|
| Balanced invoice | 1 | Balanced |
| Mismatch invoice | 1 | Mismatch |
| Incomplete invoice | 1 | Incomplete |
| Multipage invoice | 2 | Balanced |

Dataset composition:

- Digital PDFs: 4
- Scanned PDFs: 4
- Total persistent PDF fixtures: 8
- Total pages: 10
- Additional temporary mixed PDF: 1

The scanned fixtures are rasterized copies of the
original digital documents.

They are not independently collected real-world scans.


## 6. Evaluation Metrics

### 6.1 Character Error Rate

CER measures the minimum number of character-level
edit operations relative to the reference text length.

CER = Character edit distance / Reference characters x 100

### 6.2 Word Error Rate

WER measures the minimum number of word-level edit
operations relative to the reference word count.

WER = Word edit distance / Reference words x 100

Both metrics use Levenshtein edit distance.

Whitespace is normalized before comparison.

Capitalization, punctuation, numbers, and reading order
are preserved.

### 6.3 Numerical Recognition

Numerical sequence evaluation compares recognized
numeric strings against expected numeric strings.

Decimal points and comma separators are preserved
where supported by the evaluation script.

Positional matching may penalize subsequent values
when an unexpected value is inserted.

Exact numerical sequence matching is therefore also
reported.

### 6.4 OCR Confidence

OCR confidence is obtained from Tesseract word-level
recognition scores.

Confidence is not treated as a calibrated probability
of correctness.

### 6.5 Invoice Field Accuracy

Invoice field accuracy measures exact agreement with
the expected structured invoice fields after schema
validation.

The evaluated fields are:

- Invoice number
- Vendor name
- Invoice date
- Currency
- Subtotal
- Tax
- Total


## 7. English OCR Baseline

Configuration:

- Language: eng
- PDF rendering resolution: 300 DPI
- OCR engine mode: 1
- Page segmentation mode: 6
- Grayscale and contrast preprocessing

### Dataset-level results

| Metric | Result |
|---|---:|
| Documents evaluated | 4 |
| Pages evaluated | 5 |
| Reference characters | 1761 |
| Character edit operations | 65 |
| Reference words | 241 |
| Word edit operations | 9 |
| Character Error Rate | 3.6911% |
| Word Error Rate | 3.7344% |
| Mean OCR page confidence | 94.68 |
| Average scanned document extraction time | 0.521 s |

### Document-level results

| Document | CER | WER |
|---|---:|---:|
| Balanced invoice | 3.7383% | 3.5088% |
| Mismatch invoice | 3.7383% | 3.5088% |
| Incomplete invoice | 5.6738% | 5.0000% |
| Multipage invoice | 2.7287% | 3.4483% |

The digital PDF text extraction output is used as the
reference text.

Some measured edit operations arise from differences
in document reading order rather than incorrect glyph
recognition.

For example, Tesseract sometimes places the word
INVOICE on the same line as the vendor name.


## 8. Initial Multilingual OCR Evaluation

Four clean synthetic images were generated using
the Nirmala UI font with RAQM text shaping.

| Language Configuration | CER | WER | Numbers |
|---|---:|---:|---:|
| eng | 0.0000% | 0.0000% | 4/4 |
| hin | 7.8125% | 33.3333% | 0/4 |
| mar | 2.9412% | 16.6667% | 4/4 |
| eng+hin+mar | 1.0753% | 6.6667% | 4/4 |

Aggregate results:

- Configurations evaluated: 4
- Configurations producing text: 4/4
- Dataset CER: 2.6846%
- Dataset WER: 14.0000%
- Expected numerical values recognized: 12/16
- Numerical presence recognition rate: 75.00%

The Hindi-only configuration performed poorly when
recognizing Western Arabic numerals.

The Marathi and mixed-language samples also exhibited
Unicode Zero Width Joiner differences.

These differences contribute to the raw character
and word error metrics.


## 9. Hindi OCR Configuration Optimization

Three Hindi documents were evaluated using four
different OCR language configurations.

Total OCR runs: 12

| Configuration | Numbers | Exact Documents | CER | WER |
|---|---:|---:|---:|---:|
| hin | 4/12 | 0/3 | 4.5455% | 22.2222% |
| hin+eng | 4/12 | 0/3 | 5.5556% | 25.0000% |
| eng+hin | 12/12 | 3/3 | 1.0101% | 2.7778% |
| eng+hin+mar | 12/12 | 3/3 | 1.0101% | 2.7778% |

English-first configurations significantly improved
numerical recognition on the tested documents.

Both English-first configurations achieved identical
recognition-quality metrics.

However, one financial label was incorrectly recognized
despite high OCR confidence.

Correct numerical recognition alone does not establish
correct semantic interpretation.


## 10. Multilingual Holdout Validation

Five previously unused synthetic documents were
evaluated with language-specific and general
multilingual configurations.

| Metric | Language-Specific | General Multilingual |
|---|---:|---:|
| Correct numerical values | 20/20 | 20/20 |
| Exact numerical documents | 5/5 | 5/5 |
| CER | 2.3158% | 0.6316% |
| WER | 5.3333% | 4.0000% |
| Documents flagged for review | 0/5 | 0/5 |
| Average OCR time | 0.185 s | 0.192 s |

The general multilingual configuration corrected a
vendor-name recognition error observed in the
English-Hindi configuration.

The general configuration was therefore selected
as the preferred multilingual candidate.

This experiment does not establish generalization
across real-world invoice layouts or fonts.


## 11. Degraded Document Evaluation

Five synthetic validation documents were evaluated
under four controlled degradation conditions.

Total OCR runs: 20

### Degradation conditions

- Clean: original image.
- Low resolution: dimensions reduced by 50%.
- Skewed: image rotated by 5 degrees.
- Severely degraded: dimensions reduced by 75%,
  Gaussian blur, reduced contrast, and rotation.

OCR configuration: eng+hin+mar

### Results

| Condition | Numbers | Exact Documents | CER | WER |
|---|---:|---:|---:|---:|
| Clean | 20/20 | 5/5 | 0.6316% | 4.0000% |
| Low resolution | 20/20 | 5/5 | 0.6316% | 4.0000% |
| Skewed | 19/20 | 4/5 | 1.2632% | 8.0000% |
| Severely degraded | 11/20 | 1/5 | 7.5789% | 29.3333% |

### Aggregate findings

| Metric | Result |
|---|---:|
| Correct positional numerical matches | 70/80 |
| Positional numerical recognition | 87.50% |
| Incorrect numerical sequences | 5 |
| Incorrect sequences flagged for review | 4 |
| Missed numerical warnings | 1 |
| Numerical error review detection rate | 80.00% |

### Important failure cases

Severely degraded documents produced errors involving
missing digits, incorrect digits, and missing decimal
separators.

One skewed Marathi document contained an incorrect
decimal separator without an OCR quality warning.

Another degraded Marathi document contained financial
amounts incorrectly scaled by a factor of 100.

Those incorrect amounts remained mathematically
balanced.

These observations demonstrate that OCR confidence
and arithmetic validation cannot independently
guarantee financial correctness.


## 12. Mandatory OCR Review Policy

Following the degraded-document experiment, DocuFlow AI
introduced mandatory manual verification for every
document containing OCR-derived pages.

The system preserves two separate concepts:

1. OCR recognition quality warnings.
2. Mandatory verification requirements.

A high-confidence scanned document may therefore
require manual verification even when no OCR quality
warning exists.

The original OCR confidence scores and review reasons
are preserved.

### Policy regression results

- Tests passed: 9/9
- Digital PDF support: passed
- Scanned PDF support: passed
- Multipage support: passed
- Mixed PDF support: passed
- Mandatory OCR review: passed
- OCR warning preservation: passed
- Unreadable page protection: passed
- Missing file protection: passed

This policy adds a review flag. It does not itself
correct recognition errors or implement human approval.


## 13. Multilingual Configuration Regression

The general multilingual configuration was tested
against the existing English OCR baseline using
the original scanned PDF fixtures.

| Metric | eng | eng+hin+mar |
|---|---:|---:|
| Pages evaluated | 5 | 5 |
| CER | 3.6911% | 4.7700% |
| WER | 3.7344% | 7.0539% |
| Positional numerical matches | 41/41 | 21/41 |
| Exact numerical pages | 5/5 | 3/5 |
| Average OCR page time | 0.321 s | 0.405 s |

The multilingual configuration introduced unexpected
leading characters on four pages.

Two pages contained an additional numerical token,
which shifted positional numerical comparisons.

The original expected numerical values were retained
in these two examples, but the unexpected numbers
constituted a recognition regression.

The proposed multilingual default did not meet the
regression acceptance criteria.


## 14. Final OCR Configuration Decision

The English configuration remains the default.

| Document Language | Recommended Configuration |
|---|---|
| English | eng |
| Hindi | eng+hin+mar |
| Marathi | eng+hin+mar |
| Mixed English, Hindi, and Marathi | eng+hin+mar |

The multilingual configuration should be explicitly
selected when required.

Automatic document language identification has not
yet been implemented.

Mandatory OCR verification applies to all configurations.


## 15. Final End-to-End Invoice Regression

The complete pipeline was rerun after introducing
the mandatory OCR verification policy.

### Results

| Metric | Result |
|---|---:|
| Integration tests passed | 13/13 |
| Digital invoices processed | 4 |
| Scanned invoices processed | 4 |
| Mixed invoices processed | 1 |
| Correct invoice fields | 63/63 |
| Evaluated field accuracy | 100.00% |
| Average digital processing time | 1.677 s |
| Average scanned processing time | 1.677 s |
| Mixed PDF processing time | 1.505 s |

The equal average digital and scanned processing times
reflect this particular run and do not establish
equivalent processing costs.

The first digital request was slower than later
requests, potentially because of model initialization.

### Final verification behavior

| Document | Financial Status | Review Required |
|---|---|---|
| Digital balanced | Balanced | No |
| Digital mismatch | Mismatch | Yes |
| Digital incomplete | Incomplete | Yes |
| Digital multipage | Balanced | No |
| Scanned balanced | Balanced | Yes |
| Scanned mismatch | Mismatch | Yes |
| Scanned incomplete | Incomplete | Yes |
| Scanned multipage | Balanced | Yes |
| Mixed PDF | Balanced | Yes |

The integration tests also verified:

- OCR review propagation.
- Rejection of unreadable documents.
- Rejection of missing documents.
- Rejection of oversized AI inputs.

A balanced result does not establish document
authenticity or approval for payment.


## 16. Reproducing the Experiments

Run the following commands from the project root
with the Python virtual environment activated.

```powershell
python -m scripts.evaluate_ocr
python -m scripts.evaluate_multilingual_ocr
python -m scripts.evaluate_hindi_configurations
python -m scripts.validate_multilingual_ocr
python -m scripts.evaluate_degraded_ocr
python -m backend.app.services.hybrid_pdf_extractor
python -m scripts.validate_ocr_regression
python -m backend.app.services.hybrid_invoice_pipeline
```

The final invoice pipeline test requires a running
local Ollama server with the qwen3:4b model available.

OCR experiments require Tesseract and the appropriate
English, Hindi, and Marathi trained language files.

Multilingual synthetic image generation requires
RAQM text shaping support and a compatible font.

The current fixture generation scripts use Windows
font locations.

Execution times and recognition behavior may vary
across hardware and software environments.


## 17. Current Limitations

- The PDF dataset contains only four distinct
  underlying invoice examples.
- Most samples use clean synthetic document layouts.
- Multilingual evaluation uses a limited set of
  generated images and one font family.
- Degraded images simulate scanning imperfections
  rather than representing independent real scans.
- Unicode normalization differences affect raw
  multilingual text metrics.
- Numerical sequence correctness does not guarantee
  correct financial field association.
- Multilingual end-to-end AI field extraction has
  not yet been validated.
- OCR confidence thresholds are not calibrated
  using a representative production dataset.
- Digital pages containing both selectable text and
  embedded image-based content may not receive OCR.
- Blank pages may be rejected as unreadable.
- Long-document processing is not yet implemented.
- The current serialized input limit is a conservative
  byte-based guard rather than exact token accounting.
- Financial validation currently focuses on subtotal,
  tax, and total arithmetic.
- Human review approval workflows are not yet
  implemented.
- Document authenticity and fraud are not established
  by arithmetic or OCR checks.
- Production security hardening remains incomplete.


## 18. Future Improvements

- Expand the labeled evaluation dataset.
- Evaluate independently collected, privacy-safe
  real-world invoice and receipt samples.
- Add automatic orientation and deskew correction.
- Evaluate image restoration techniques.
- Investigate alternative local OCR models.
- Introduce multilingual structured extraction tests.
- Improve field-level source evidence.
- Add token-aware long-document processing.
- Implement persistent manual verification workflows.
- Introduce automated regression testing and
  machine-readable benchmark results.


## 19. Conclusion

The initial DocuFlow AI OCR subsystem successfully
integrates digital PDF extraction, local OCR, structured
language model extraction, schema validation, financial
verification, and review recommendations.

Controlled experiments identified both recognition
strengths and important failure cases.

The current implementation prioritizes preserving
document information, exposing uncertainty, and
requiring human verification for OCR-derived data.

The reported results provide a reproducible starting
baseline for subsequent system improvements.
