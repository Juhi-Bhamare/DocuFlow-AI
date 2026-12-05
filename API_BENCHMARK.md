# DocuFlow AI - REST API Benchmark Report

## 1. Overview

DocuFlow AI is a local AI-powered financial document
processing platform designed to automate invoice and receipt
classification, structured data extraction, financial
validation, duplicate detection and document management.

Phase 8 introduces a versioned REST API connecting the
existing AI pipeline, PostgreSQL database and private
document storage.

API version: 0.1.0
Benchmark date: December 6, 2026 (IST)
Environment: Local development

## 2. Test Environment

| Component | Configuration |
|---|---|
| Operating system | Windows 11 |
| Processor | Intel Core Ultra 7 255H |
| GPU | NVIDIA GeForce RTX 5050 Laptop GPU |
| GPU memory | 8 GB |
| System memory | 24 GB |
| Python | 3.11.9 |
| FastAPI | 0.163.2 |
| Uvicorn | 0.55.0 |
| PostgreSQL | 18.7 |
| SQLAlchemy | 2.0.59 |
| Local inference engine | Ollama |
| AI model | Qwen3:4b |
| OCR engine | Tesseract |
| API base URL | http://127.0.0.1:8000 |

No paid AI API services were required for these tests.

## 3. API Architecture

The application uses a modular architecture separating
HTTP endpoints from business logic, database repositories,
AI inference and document storage.

Request lifecycle:

1. Server-generated request identification.
2. Structured application logging.
3. Upload request size validation where applicable.
4. Development bearer-token authentication.
5. Account ownership verification.
6. Application service execution.
7. Database and storage operations.
8. Typed JSON response generation.

## 4. Implemented Endpoints

| Method | Endpoint | Authentication |
|---|---|---|
| GET | / | No |
| GET | /api/v1/health/live | No |
| GET | /api/v1/health/ready | No |
| POST | /api/v1/documents/upload | Yes |
| POST | /api/v1/documents/{document_id}/process | Yes |
| GET | /api/v1/documents | Yes |
| GET | /api/v1/documents/{document_id} | Yes |
| GET | /api/v1/documents/{document_id}/financial | Yes |
| GET | /api/v1/documents/{document_id}/history | Yes |

Interactive API documentation:

- Swagger UI: /docs
- ReDoc: /redoc
- OpenAPI specification: /openapi.json

All six core document endpoints passed individual integration
testing and live HTTP verification.

## 5. API Infrastructure

Implemented infrastructure includes:

- Application factory and resource lifecycle management.
- Validated and immutable API settings.
- Database connection pooling.
- Request-scoped database sessions.
- Shared private document storage.
- Typed request and response schemas.
- Centralized exception handling.
- Unique UUID-based request identifiers.
- Structured JSON application logging.
- Filtered Uvicorn server logging.
- PostgreSQL liveness-independent readiness checking.
- Versioned document router.

## 6. Security Controls

The current local development implementation includes:

- Server-configured development account identity.
- Cryptographically generated 256-bit bearer token.
- Timing-resistant credential comparison.
- Secret masking in configuration representations.
- Rejection of duplicate authorization headers.
- Account-scoped document access.
- Private filesystem storage.
- Standardized HTTP error responses.
- Explicit response field selection.
- Sensitive request data exclusion from custom logs.
- Localhost-only server binding.

Upload restrictions:

| Restriction | Limit |
|---|---|
| Maximum individual PDF size | 10 MiB |
| Maximum complete upload request | 11 MiB |
| Supported file extension | .pdf |
| Accepted media type | application/pdf |
| Required initial file signature | %PDF- |
| Maximum PDF pages during processing | 20 |

The implementation rejects invalid filenames, empty files,
unsupported media types and oversized uploads.

## 7. Individual Verification Results

| Verification category | Passed | Failed |
|---|---:|---:|
| API configuration with development access | 18 | 0 |
| API configuration integration | 7 | 0 |
| Application lifecycle | 7 | 0 |
| Database dependency injection | 6 | 0 |
| Health endpoints | 8 | 0 |
| Centralized error handling | 9 | 0 |
| Error handling integration | 9 | 0 |
| Request tracking | 8 | 0 |
| Request tracking integration | 8 | 0 |
| Safe application logging | 10 | 0 |
| Safe logging integration | 9 | 0 |
| Server logging configuration | 7 | 0 |
| Private storage integration | 8 | 0 |
| Storage dependency injection | 8 | 0 |
| Development access verification | 12 | 0 |
| PostgreSQL development account setup | 4 | 0 |
| Secure token configuration | 6 | 0 |
| Real database-backed authentication | 8 | 0 |
| Upload size middleware | 12 | 0 |
| Upload middleware integration | 8 | 0 |
| PDF upload API | 13 | 0 |
| Document router integration | 9 | 0 |
| First live PDF upload | 7 | 0 |
| Document processing API | 10 | 0 |
| First live AI processing | 9 | 0 |
| Document retrieval API | 10 | 0 |
| Document listing API | 12 | 0 |
| Financial retrieval API | 11 | 0 |
| Processing history API | 14 | 0 |
| End-to-end API regression | 27 | 0 |
| Final live API verification | 13 | 0 |

These are reported successful verification checks from
multiple development steps. They include overlapping tests,
configuration checks and integration scenarios.

They should not be interpreted as an equivalent number of
independent production test cases or a first-attempt pass rate.

## 8. Live PDF Upload Benchmark

Test document: balanced_invoice.pdf

| Metric | Result |
|---|---|
| File size | 2,340 bytes |
| HTTP response | 201 Created |
| Client-observed request duration | 117.715 ms |
| Database registration | Verified |
| Document ownership | Verified |
| Private storage integrity | Verified |
| Verification checks | 7/7 |

## 9. Live AI Processing Benchmark

| Metric | Result |
|---|---|
| HTTP response | 200 OK |
| Client-observed processing duration | 6.939 seconds |
| Persisted internal processing duration | 6.757 seconds |
| Document classification | Invoice |
| Extraction method | Digital text |
| Extracted financial fields | 7/7 correct |
| Duplicate detected | No |
| Processing status | Processed |
| Human approval requirement | Preserved |

### Verified Financial Extraction

| Field | Expected | Extracted |
|---|---|---|
| Invoice number | INV-PDF-001 | INV-PDF-001 |
| Vendor name | ABC Technologies | ABC Technologies |
| Invoice date | 2026-12-05 | 2026-12-05 |
| Currency | INR | INR |
| Subtotal | 10000.00 | 10000.00 |
| Tax | 1800.00 | 1800.00 |
| Total | 11800.00 | 11800.00 |

Financial arithmetic:

10000.00 + 1800.00 = 11800.00

The reported values were preserved and verified using
decimal arithmetic.

The document was processed without review warnings, but
automatic financial registration remained blocked pending
human approval.

The document is a synthetic test fixture. Correct extraction
of these seven fields does not establish general model accuracy.

## 10. Duplicate Processing Benchmark

A permanent end-to-end API regression test was executed
using real PostgreSQL and local AI inference.

| Metric | Result |
|---|---:|
| Original invoice processing | 6.533 seconds |
| Exact duplicate processing | 0.029 seconds |
| Reported duplicate processing speedup | 223.25x |
| Approximate processing time reduction | 99.55% |
| Financial mismatch processing | 2.905606 seconds |
| Complete regression duration | 10.027 seconds |
| Verification checks passed | 27/27 |

The speedup was calculated by the regression script using
unrounded client-side timings.

The displayed original and duplicate durations are rounded.
The mismatch duration was measured by application middleware.

Exact duplicate detection bypasses unnecessary AI inference
and prevents creation of a separate financial record.

These figures represent one regression run rather than
an aggregate performance benchmark.

## 11. Financial Mismatch Verification

The mismatch invoice contained the following amounts:

| Field | Amount (INR) |
|---|---:|
| Subtotal | 10000.00 |
| Tax | 1800.00 |
| Expected total | 11800.00 |
| Reported total | 12000.00 |
| Difference | 200.00 |

The application successfully:

- Detected the arithmetic mismatch.
- Preserved the reported financial amounts.
- Marked the document as requiring review.
- Blocked automatic financial registration.

The application does not silently correct financial evidence.

## 12. Live Retrieval Benchmark

The following results were recorded through the running
localhost HTTP server.

| Endpoint operation | Client-observed duration |
|---|---:|
| Document listing | 58.417 ms |
| Individual document metadata | 8.728 ms |
| Financial data retrieval | 15.041 ms |
| Processing history retrieval | 29.380 ms |

All four retrieval operations completed within 60 milliseconds
during this specific verification run.

Retrieval reads persisted information from PostgreSQL and
does not require repeated AI inference.

Final live API verification:

- Verification checks: 13/13 passed.
- Unique HTTP requests: 15.
- Failed checks: 0.

## 13. Cross-Account Access Verification

Two isolated accounts were used during regression testing.

Verified protections included:

- Account-specific document listing.
- Unauthorized document metadata access rejection.
- Unauthorized financial information access rejection.
- Unauthorized processing history access rejection.
- Unauthorized document processing rejection.

Missing and foreign documents return equivalent
HTTP 404 responses for the tested access scenarios.

Database ownership enforcement currently occurs through
application services and repositories.

## 14. Processing History

The application records document processing attempts with:

- Unique attempt identifier.
- Processing outcome.
- Classification route.
- Processing duration.
- Safe error code.
- Permitted processing metadata.
- Creation timestamp.

Supported outcomes:

- completed
- skipped
- failed

Processing history supports pagination and account-scoped
retrieval.

It is an operational record rather than a tamper-proof
compliance audit log.

## 15. Reproduce the Regression Test

Prerequisites:

- Python virtual environment configured.
- Project dependencies installed.
- PostgreSQL running with the migrated project database.
- Valid private database configuration.
- Ollama running with the Qwen3:4b model available.
- Synthetic PDF fixtures available.

From the project root:

```powershell
.\.venv\Scripts\python.exe -m scripts.test_end_to_end_api
```

Expected successful regression summary:

```text
Checks Passed: 27
Checks Failed: 0
End-to-End API Regression: PASSED
```

Execution time and AI inference results may vary.

Start the local API server using:

```powershell
.\.venv\Scripts\python.exe -m scripts.run_api
```

The regression test creates isolated accounts and temporary
storage. It removes its test records during normal cleanup.

Other verification results in this report include manual and
temporary development scripts, not only the permanent test.

## 16. Current Limitations

The current implementation is a local development backend,
not a production-ready public financial platform.

Known limitations include:

- Temporary single-account bearer-token authentication.
- No production user registration, login or token expiration.
- No PostgreSQL row-level security.
- No production TLS configuration.
- No rate limiting or concurrent upload limits.
- Request buffering before multipart parsing and authentication.
- Synchronous document processing.
- Potential redundant inference during concurrent processing.
- No persistent background job queue.
- Offset-based rather than cursor-based pagination.
- No completed human approval or rejection API.
- No financial record correction API.
- No tamper-proof audit history.
- No complete storage reconciliation mechanism.
- Upload signatures do not establish full PDF validity.
- Readiness currently checks PostgreSQL connectivity only.
- Third-party logging is not comprehensively sanitized.
- No production load or stress testing.
- Limited synthetic-document benchmark coverage.

The reported results do not demonstrate general extraction
accuracy, production throughput or regulatory compliance.

## 17. Conclusion

Phase 8 establishes a functioning REST API for DocuFlow AI,
integrating local AI inference, PostgreSQL persistence,
private document storage and account-scoped access.

The verified workflow supports authenticated PDF uploads,
document processing, financial extraction, duplicate
detection, document listing, financial retrieval and
processing history.

The permanent end-to-end regression test provides a
repeatable verification mechanism for future development.

No paid AI API calls were required.

Further development will focus on production authentication,
human review workflows, frontend integration, additional
security controls and deployment readiness.