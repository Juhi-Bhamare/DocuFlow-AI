
# DocuFlow AI

### Local-First AI Document Intelligence Platform

> Transform documents into searchable knowledge, structured information and source-grounded AI conversations.

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-Frontend-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Database-4169E1?logo=postgresql&logoColor=white)
![Ollama](https://img.shields.io/badge/Ollama-Local_AI-black)
![Status](https://img.shields.io/badge/Status-Working_MVP-success)



## Demo

![DocuFlow AI demo: asking questions about a scanned Marathi invoice](https://github.com/user-attachments/assets/38d5eefa-e9d0-423d-a4af-429aee54dac7)

Upload a scanned Marathi invoice → OCR and local indexing (bge-m3) → ask questions in plain language → get an answer cited to its source page. When the document has no evidence for an answer, DocuFlow says so instead of guessing.

**Full walkthrough (1:39):**

https://github.com/user-attachments/assets/3a9c416e-9b49-4f5c-bcca-bbfc1df6d580


## Overview

DocuFlow AI is a full-stack, local-first document intelligence platform
that combines document processing, multilingual OCR, structured
information extraction, semantic search and retrieval-augmented
generation (RAG).

Users can upload digital or scanned PDFs, extract information, build
semantic search indexes and interact with their documents through
persistent, source-cited AI conversations.

The application runs AI inference locally using Ollama, eliminating
the requirement for paid cloud AI APIs.

## Problem Statement

Manually reading, organizing and validating business documents is
time-consuming and prone to errors.

DocuFlow AI addresses this problem by combining automated document
processing with local AI-assisted analysis, while preserving document
ownership, source traceability and human review requirements.

## Key Features

### Document Intelligence

- Digital and scanned PDF processing.
- Multilingual OCR using English, Hindi and Marathi language data.
- Invoice and receipt classification.
- Structured financial information extraction.
- Deterministic financial validation.
- Multi-level duplicate detection.
- Persistent document review reasons.
- Processing history and private PDF downloads.

### AI-Powered Document Conversations

- Local large language model inference using Qwen3.
- Semantic embeddings using BGE-M3.
- Page-aware document chunking and indexing.
- Cosine similarity-based semantic retrieval.
- Retrieval-augmented generation (RAG).
- Source-cited answers with document page references.
- Document summarization and contextual follow-up questions.
- Persistent conversation history.
- Real-time response streaming using Server-Sent Events (SSE).
- Response cancellation and retry support.
- Configurable English, Hindi and Marathi AI responses.
- Insufficient-evidence handling for unsupported questions.

### Authentication and Security

- Account registration with email and mobile OTP verification.
- Password-based authentication.
- Password recovery and change workflows.
- Access and refresh token management.
- Secure session management and session revocation.
- Request rate limiting.
- Document ownership verification.
- Cross-account data isolation.
- Private document access.
- Account deletion workflow.

Email verification uses a local development SMTP service.
Mobile OTP delivery is simulated in the development environment.

### Modern User Workspace

- Responsive React and TypeScript frontend.
- Personalized document dashboard.
- PDF upload and document management.
- Searchable document library.
- Integrated PDF viewer.
- Interactive AI conversation workspace.
- Clickable source citations.
- Extracted financial information display.
- Document processing and indexing status.
- Light and dark themes.
- Profile, security and preference settings.

## Application Workflow

1. Register or sign in to a private workspace.
2. Upload a digital or scanned PDF.
3. Process the document to extract text and relevant information.
4. Inspect extraction results and any review warnings.
5. Build a semantic search index.
6. Open the AI document workspace.
7. Ask questions or request document summaries.
8. Inspect source citations against the original PDF.

## System Architecture

```mermaid
flowchart TD
    U[User] --> F[React and TypeScript Frontend]
    F --> A[FastAPI Backend]

    A --> AUTH[Authentication and Session Management]
    A --> DOC[Document Processing Pipeline]
    A --> RAG[RAG and Conversation Engine]

    DOC --> PDF[PDF Text Extraction]
    DOC --> OCR[Tesseract OCR]
    PDF --> CLASS[Document Classification]
    OCR --> CLASS

    CLASS --> VAL[Financial Extraction and Validation]
    VAL --> REVIEW[Document Review and Duplicate Detection]

    DOC --> STORE[(PostgreSQL)]
    REVIEW --> STORE
    AUTH --> STORE

    RAG --> CHUNK[Page-Aware Document Chunking]
    CHUNK --> EMB[BGE-M3 Embeddings]
    EMB --> STORE

    RAG --> SEARCH[Semantic Evidence Retrieval]
    SEARCH --> STORE
    SEARCH --> LLM[Qwen3 Local LLM via Ollama]

    LLM --> SSE[Streaming Answers and Citations]
    SSE --> F
```

## Technology Stack

| Layer | Technologies |
|---|---|
| Programming Languages | Python 3.11, TypeScript |
| Backend | FastAPI, Pydantic, Uvicorn |
| Frontend | React, TypeScript, Vite, Tailwind CSS |
| Routing | React Router |
| UI Components | Radix UI, Lucide |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Database Migrations | Alembic |
| Local AI Runtime | Ollama |
| Large Language Model | Qwen3 4B |
| Embedding Model | BGE-M3 |
| AI Architecture | Retrieval-Augmented Generation |
| OCR | Tesseract |
| PDF Rendering | PDF.js |
| Streaming | Server-Sent Events |
| Development Email | Mailpit |
| Backend Testing | unittest, standalone regression scripts |
| Frontend Testing | Vitest, Playwright |
| Version Control | Git, GitHub |

## Repository Structure

```text
DocuFlow-AI/
├── backend/
│   └── app/
│       ├── db/
│       ├── schemas/
│       ├── services/
│       ├── main.py
│       ├── auth_routes.py
│       ├── document_routes.py
│       └── document_review_routes.py
├── frontend/
│   ├── src/
│   │   ├── app/
│   │   ├── features/
│   │   └── shared/
│   └── package.json
├── scripts/
├── docs/
├── AGENTS.md
└── README.md
```

## Running Locally

### Prerequisites

- Python 3.11
- Node.js 24 LTS and npm
- PostgreSQL
- Ollama
- Tesseract OCR
- Mailpit for development email verification

Configure the application's local PostgreSQL connection, authentication,
development SMTP settings and simulated SMS delivery using a private
`.env` configuration.

Do not commit credentials or private environment files.

### Local AI Models

Install the required models through Ollama:

```bash
ollama pull qwen3:4b
ollama pull bge-m3
```

Keep Ollama running locally.

### OCR Configuration

Install Tesseract OCR with English language data.

For multilingual document processing, also install:

- Hindi (`hin`)
- Marathi (`mar`)

The Windows backend launcher supports automatic discovery of Tesseract
in common installation locations.

### Start the Backend

From the repository root, using the configured Python 3.11
virtual environment:

```powershell
.\.venv\Scripts\python.exe -B -m scripts.run_api
```

Local API:

http://127.0.0.1:8000

Interactive API documentation:

http://127.0.0.1:8000/docs

### Start the Frontend

In a separate terminal, using Node.js 24 LTS:

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

Open:

http://127.0.0.1:5173

Vite forwards API requests to the local backend while preserving the
browser origin.

See [Frontend development](frontend/README.md) for additional details.

## Testing and Validation

DocuFlow AI includes automated regression tests and manual
end-to-end verification.

### Backend Regression Suite

```powershell
.\.venv\Scripts\python.exe -B -m scripts.run_backend_regressions
```

The regression runner supports offline, integration and AI test phases.

```powershell
.\.venv\Scripts\python.exe -B -m scripts.run_backend_regressions --phase offline
```

Use `--phase integration` for database and account workflows,
`--phase ai` for live AI workflows, and `--match` with a module
substring to select individual suites.

Keep the required local services running for integration and AI tests.

### Recorded Development Milestones

| Validation | Recorded Result |
|---|---|
| Backend regression modules | 116 passed |
| Backend unittest cases | 1,604 passed |
| Standalone backend checks | 8 passed |
| Database migration validation | No schema drift at verified milestone |
| Final frontend TypeScript check | Exit code 0 |
| Digital PDF processing | Manually verified |
| Scanned PDF processing | Manually verified |
| Multilingual OCR | Manually verified |
| Local document Q&A | Manually verified |
| Streaming AI conversations | Manually verified |
| Persistent review warnings | Manually verified |
| Unauthenticated review API access | Correctly rejected |
| Windows Tesseract discovery | Verified |

The regression totals represent the previously completed backend
verification milestone, not a fresh full regression run against every
subsequent change.

### API Health Checks

- `GET /api/v1/health/live`
- `GET /api/v1/health/ready`

See [Frontend integration](docs/frontend-integration.md) for API
integration, session refresh, private downloads, SSE contracts
and error handling.

## Development Environment

The application was developed and tested locally using:

| Component | Configuration |
|---|---|
| Operating System | Windows 11 |
| Processor | Intel Core Ultra 7 255H |
| GPU | NVIDIA GeForce RTX 5050 Laptop GPU |
| VRAM | 8 GB |
| RAM | 24 GB |
| Storage | 1 TB SSD |
| Python | 3.11.9 |
| IDE | Visual Studio Code |

## Engineering Highlights

- Full-stack integration of local AI, document processing and
  persistent user workspaces.
- Source-grounded document retrieval with page-level traceability.
- Structured AI output validation.
- Separation of AI-generated responses from deterministic
  financial validation.
- Authenticated API contracts and private document ownership checks.
- Persistent database-backed document and conversation state.
- Asynchronous HTTP response streaming.
- Human review warnings that remain available after page refresh.
- Modular architecture designed for maintainability and testing.

## Project Status

**Working local-first MVP**

- [x] Backend implementation
- [x] Responsive frontend
- [x] Authentication and session management
- [x] PostgreSQL persistence
- [x] Digital and scanned PDF processing
- [x] Multilingual OCR
- [x] Financial extraction and validation
- [x] Duplicate detection
- [x] Semantic indexing
- [x] Retrieval-augmented generation
- [x] Source-cited AI conversations
- [x] Persistent conversation history
- [x] Streaming AI responses
- [x] Persistent document review explanations
- [x] Account settings and preferences

## Future Roadmap

- [ ] Advanced agentic document workflows
- [ ] Human review approval and correction workflow
- [ ] Multi-document AI conversations
- [ ] Business analytics dashboards
- [ ] CSV and Excel export
- [ ] Expanded multilingual AI evaluation
- [ ] Production email and SMS delivery
- [ ] Simplified installation and deployment
- [ ] Production security and performance hardening

## Current Limitations

- The current version is designed for local development.
- Document conversations are scoped to individual documents.
- OCR accuracy depends on document quality and installed language data.
- Local AI responses can contain inaccuracies and require verification.
- Long-document summaries may not cover every section exhaustively.
- AI inference performance depends on available hardware.
- Development email and simulated SMS are not production delivery services.
- Final comprehensive regression and production security audits remain pending.

## Author

**Juhi Bhamare**

B.E. in Artificial Intelligence and Machine Learning

Interests: Artificial Intelligence, Machine Learning,
Generative AI, Agentic AI and Full-Stack AI Engineering.

## License

Project licensing is pending review.

Third-party libraries and AI models remain subject to their
respective licenses.

## Disclaimer

DocuFlow AI is an independently developed AI engineering portfolio
project. It is not currently intended for production processing
of sensitive financial or business documents.

AI-generated answers and extracted financial information should
always be verified against their original sources.

---

## Application Screenshots

### AI Document Workspace
Interactive PDF viewer with local LLM-powered conversations,
semantic retrieval and page-level source citations.

![AI Document Workspace](docs/screenshots/ai-workspace.png)

### Dashboard
Centralized workspace for document management, processing
statistics and recent document activity.

![Dashboard](docs/screenshots/dashboard.png)

### Document Processing and Indexing
Automated document classification, text extraction and
semantic indexing using BGE-M3 embeddings.

![Document Processing](docs/screenshots/document-processing.png)

### Financial Data Extraction
Structured extraction of invoice details, vendor information,
subtotal, tax, total amount and processing history.

![Financial Data Extraction](docs/screenshots/financial-extraction.png)

