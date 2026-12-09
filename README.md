# DocuFlow AI

### Autonomous Document Intelligence and Business Automation Platform

> From unstructured documents to intelligent decisions.

## Overview

DocuFlow AI is a locally powered AI document intelligence
and business automation platform designed to transform
unstructured business documents into structured,
validated and actionable information.

The platform aims to combine local artificial intelligence,
document processing, agentic workflows, retrieval-augmented
generation and deterministic business validation.

## Project Status

The backend supports account and session management, PDF upload and processing,
private downloads, page-aware indexing, cited answers, and persistent document
conversations with server-sent events. The frontend foundation includes a
responsive workspace shell, account authentication, and a private document
dashboard with upload, processing, and indexing. The AI workspace renders
private PDFs and streams local, citation-grounded conversations.

## Run the frontend locally

Start the backend in one terminal with the command below. In a second terminal,
use Node.js 24 LTS and npm from the repository root.

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

Open `http://127.0.0.1:5173`. Vite forwards `/api/v1` to the local backend
and preserves the browser origin. See [Frontend development](frontend/README.md)
for checks and project structure.

## Run the backend locally

Use the existing Python 3.11 virtual environment from the repository root.
Configure the local PostgreSQL account, development Mailpit SMTP and simulated
SMS in a private `.env`. Use Ollama on loopback with `qwen3:4b` and `bge-m3`,
and install Tesseract with English language data. The optional multilingual OCR
benchmarks also require Hindi (`hin`) and Marathi (`mar`) data.

```powershell
.\.venv\Scripts\python.exe -B -m scripts.run_api
```

The local server exposes Swagger at `http://127.0.0.1:8000/docs`.
`GET /api/v1/health/live` checks the API process and
`GET /api/v1/health/ready` checks PostgreSQL connectivity.

## Run the backend regressions

```powershell
.\.venv\Scripts\python.exe -B -m scripts.run_backend_regressions
```

The runner checks dependency consistency, local delivery settings, Ollama
models, English OCR, the Alembic head and schema drift. It runs standalone
checks and unittest suites in separate processes and exits nonzero on failure.
It uses the configured local development database, synthetic accounts and
per-suite test rate-limit namespaces. Keep PostgreSQL, Ollama and Mailpit
running during the suite. Real model inference can take several minutes.

Use `--phase offline` for checks without live services, `--phase integration`
for database and account workflows, or `--phase ai` for live document and AI
workflows. Combine a phase with `--match <module substring>` to rerun a suite.

See [Frontend integration](docs/frontend-integration.md) for the same-origin
proxy setup, refresh and download flow, SSE contract, and error handling.

Batch 9 verification passed all 116 regression modules, including 1,604
unittest cases and eight standalone checks. Alembic reported head
`e91c6b8a207f` with no schema drift. The optional Hindi and Marathi OCR
benchmarks were outside this run because their language data was unavailable.

## Problem Statement

Businesses spend significant time manually reading,
extracting, verifying and organizing information from
invoices, receipts and other business documents.

DocuFlow AI aims to reduce repetitive manual work
through intelligent document processing and automation.

## Project Objectives

- Local AI inference without mandatory paid AI APIs.
- Intelligent document processing using OCR.
- Structured information extraction.
- Automated data validation.
- Human-in-the-loop verification.
- Agentic AI workflows.
- Document-based question answering with citations.
- Secure and persistent user workspaces.
- Business analytics and automation.
- Export verified information to CSV and Excel.

## Technology Stack

| Component | Technology |
|---|---|
| Programming Language | Python 3.11 |
| Backend | FastAPI |
| Frontend | React, TypeScript, Vite, Tailwind CSS, React Router and Lucide |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Local AI Inference | Ollama |
| Document Intelligence | OCR and PDF Parsing |
| Embedding persistence | PostgreSQL |
| Testing | unittest and standalone regression scripts |
| Version Control | Git and GitHub |

Technology choices may change based on compatibility,
licensing, benchmarking and project requirements.

## Development Environment

- Operating System: Windows 11
- Processor: Intel Core Ultra 7 255H
- GPU: NVIDIA GeForce RTX 5050 Laptop GPU
- GPU Memory: 8 GB
- RAM: 24 GB
- Storage: 1 TB SSD
- Python: 3.11.9
- IDE: Visual Studio Code

## Development Progress

- [x] Project requirements defined
- [x] Hardware verified
- [x] Development environment verified
- [x] Python virtual environment configured
- [x] Git repository initialized
- [x] Git ignore rules verified
- [x] Repository-specific Git identity configured
- [x] Local AI inference setup
- [x] Document processing prototype
- [x] Backend implementation through persistent chat and SSE
- [ ] Frontend development
- [x] Authentication and authorization
- [x] Document management
- [ ] Agentic AI workflows
- [x] Retrieval-augmented generation
- [ ] Business automation
- [ ] Testing and AI evaluation
- [ ] Security review
- [ ] Deployment

## Author

Juhi Bhamare

B.E. Artificial Intelligence and Machine Learning

## License

To be determined after reviewing dependency
and model licensing requirements.

## Disclaimer

DocuFlow AI is currently a development project.
Planned features are not yet implemented or validated.
The platform is not currently intended for production
processing of sensitive business documents.
