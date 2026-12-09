# DocuFlow AI

DocuFlow AI is a local-first, privacy-focused document analysis and conversation assistant. The backend uses Python 3.11, FastAPI, PostgreSQL, SQLAlchemy and Alembic. Local PDF parsing and OCR feed document processing and page-aware indexing. Ollama runs Qwen3:4b for generation and BGE-M3 for embeddings. RAG answers use validated citations, and persistent conversations support POST-based server-sent events. Development verification uses Mailpit and simulated SMS.

Keep HTTP routes, services, persistence models and migrations in their existing layers. Work exclusively inside this project, preserve application data and existing behavior, use the existing Python virtual environment, and avoid paid services and unnecessary dependencies. Work in substantial feature batches and automate editing, testing and debugging. Obtain explicit approval before committing, pushing, deleting existing work or resetting a database.

Never expose credentials, tokens, environment secrets or private documents. Preserve authentication, authorization, ownership checks, rate limits and browser protections. Prefer a same-origin proxy for browser development. Use synthetic fixtures, isolated test accounts and dedicated rate-limit namespaces. Cleanup must target records and files created by the test run. Verify the destination before issuing database writes, and keep migration verification against existing databases read-only unless a migration is explicitly authorized.

Run applicable service, database, HTTP and live-provider regression checks before reporting completion. Diagnose failures, rerun affected checks and report actual counts, skips and blockers. Use local dependencies and keep test output free of sensitive data.

Backend batches 1–8 reached checkpoint `9d7979f`. Batch 9 covers backend integration, regression automation and the frontend API handoff. Subsequent work covers a responsive React, TypeScript, Vite, Tailwind CSS and Lucide interface, frontend-backend integration, final testing, documentation and deployment preparation.
