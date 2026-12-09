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

The public routes are the overview and component library. Session access
exercises the route guard, with an informational screen when a browser lacks
a valid session. Sign-in forms, document actions and chat UI are reserved
for later frontend batches. The SSE transport can be exercised independently
without a document workspace UI.
