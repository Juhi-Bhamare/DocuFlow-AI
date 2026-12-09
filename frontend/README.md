# DocuFlow AI frontend

Use Node.js 24 LTS and npm. Run the FastAPI backend and its local PostgreSQL
service, then start Vite from this directory.

```powershell
npm.cmd ci
npm.cmd run dev
```

Open `http://127.0.0.1:5173`. Vite forwards relative `/api/v1` calls to
`http://127.0.0.1:8000`. See the [backend integration contract](../docs/frontend-integration.md).

If you use the verified project-local portable Node.js runtime on Windows,
prepend its directory to the current terminal's PATH before running npm:

```powershell
$env:Path = "$PWD\.tooling\node-v24.24.0-win-x64;$env:Path"
```

## Checks

```powershell
npm.cmd run typecheck
npm.cmd run lint
npm.cmd run format:check
npm.cmd test
npm.cmd run build
```

Start the backend, including PostgreSQL, on port 8000 and leave Vite running
on port 5173 for the browser suite. With Microsoft Edge installed, run:

```powershell
$env:DOCUFLOW_BROWSER_CHANNEL = 'msedge'
npm.cmd run test:browser
```

Alternatively, install Playwright Chromium with
`npx.cmd playwright install chromium` and use the default browser channel.
The browser suite checks the Vite proxy, session guard, theme selection,
responsive layouts, keyboard interactions and automated axe accessibility rules.

## Structure

- `src/app` owns the router, shell and theme tokens.
- `src/features` contains the overview, component library, session store,
  backend readiness check and conversation transport.
- `src/shared` contains reusable UI controls, theme preference and the typed
  API client.

The access token lives only in the in-memory session store. The backend owns
the HttpOnly refresh cookie. The store shares an in-flight refresh within a
tab and uses Web Locks where available to serialize cookie rotation across
tabs. Only theme preference is persisted.

The public routes include the overview, component library, sign-in,
registration and password recovery. The protected dashboard at `/workspace`
shows account-specific statistics and recent documents. Use `/documents`
to upload, search, process, index, download or delete your PDFs. The document
workspace renders authenticated PDFs with a local PDF.js worker, streams
answers with validated citations, and manages saved document conversations.
The PDF, conversation history and assistant appear side by side on wide
screens and switch views on smaller screens. Markdown answers omit raw HTML,
active links and remote media.

## Live authentication regression

From the repository root, run the command below with PostgreSQL and Mailpit
running and ports 8000 and 5173 free.

```powershell
.\.venv\Scripts\python.exe -B -m scripts.run_frontend_auth_tests
```

The harness starts FastAPI and Vite, uses the existing Mailpit and simulated
SMS delivery services, and removes its synthetic account and rate-limit
buckets when finished. Local Mailpit retains the synthetic delivery messages.
Use the installed Microsoft Edge or set `DOCUFLOW_BROWSER_CHANNEL` to an
empty value to use an installed Playwright Chromium.

For the full browser regression including document management, run:

```powershell
.\.venv\Scripts\python.exe -B -m scripts.run_frontend_auth_tests --documents
```

The document tests also need local Ollama with Qwen3 and BGE-M3 and
Tesseract with English language data. They cover English OCR, account isolation,
parallel uploads, PDF rendering and live streaming with saved citations. Pass
`--match "authenticated PDF"` to run the workspace scenario on its own.

Account settings are available at `/settings`. Theme and AI answer language
preferences are saved to the account. The interface remains in English.
Changes to email, mobile number, or password end existing sessions.

Run account settings browser tests with local PostgreSQL and Mailpit running:

```powershell
.\.venv\Scripts\python.exe -B -m scripts.run_frontend_auth_tests --settings --match "live settings"
```
