# Frontend integration

Start the backend with `.\.venv\Scripts\python.exe -B -m scripts.run_api`.
The local OpenAPI schema is at `http://127.0.0.1:8000/openapi.json`. Use
relative `/api/v1` URLs from the frontend and keep UI and API on the same
browser origin.

## Development proxy

The frontend uses this Vite server configuration with the backend listening
on loopback. Preserve the incoming Host and Origin so the
backend can validate same-origin requests. Browser authentication currently
accepts loopback hosts only. Production deployment needs a separate review
of trusted hosts and HTTPS proxy handling. The eventual edge should serve the
UI and forward `/api/v1` under one HTTPS origin with buffering disabled for
`text/event-stream`.

```ts
server: {
  host: '127.0.0.1',
  port: 5173,
  strictPort: true,
  proxy: {
    '/api/v1': {
      target: 'http://127.0.0.1:8000',
      changeOrigin: false,
    },
  },
}
```

Open the UI at `http://127.0.0.1:5173`. Let the browser send its Origin,
Fetch Metadata headers, and cookies. The backend rejects untrusted Origin
values and cross-site Fetch Metadata on protected browser requests.

## Authentication and account state

| Workflow | Path below `/api/v1/auth` |
| --- | --- |
| Register and verify | `POST /register/start`, `/register/otp/request`, `/register/otp/verify`, `/register/complete` |
| Sign in and renew | `POST /login`, `POST /refresh` |
| End sessions | `POST /logout`, `POST /logout-all`, `GET /sessions`, `DELETE /sessions/{session_id}`, `POST /sessions/revoke-others` |
| Profile and account deletion | `GET`, `PATCH`, or `DELETE /me` |
| Contact changes | `POST /contact/request`, `POST /contact/verify` |
| Passwords | `POST /password/recovery/request`, `/password/recovery/verify`, `/password/reset`, `/password/change` |
| Preferences | `GET` or `PUT /preferences` |

Settings reload account preferences after login and refresh. The saved
appearance applies only while the account is active. Answer language controls
the requested AI response language and leaves interface text in English.
Contact changes and password changes revoke account sessions. Account
deletion requires the current password and the exact confirmation
`DELETE MY ACCOUNT`. Owned documents and dependent review records can block
deletion.

Keep the opaque access token in memory and send it as
`Authorization: Bearer <access_token>` for protected calls. Login and refresh
return expiration timestamps and set an HttpOnly, SameSite=Strict cookie
scoped to `/api/v1/auth`. HTTPS responses use a Secure cookie. Send auth
requests with `credentials: 'same-origin'`. At startup, try one refresh to
restore a session. Share a single in-flight refresh across concurrent requests
because refresh rotates the cookie. If refresh fails with `401`, clear in-memory
auth state and return to sign-in. Reload server state before retrying an
operation whose outcome may already have been committed.

## Documents and conversations

| Action | Path below `/api/v1/documents` |
| --- | --- |
| List and upload | `GET /api/v1/documents`, `POST /upload` with multipart field `file` |
| Detail, download and delete | `GET /{id}`, `GET /{id}/download`, `DELETE /{id}` |
| Process and inspect | `POST /{id}/process`, `GET /{id}/financial`, `GET /{id}/history` |
| Index status and creation | `GET /{id}/index`, `POST /{id}/index` |
| Search or one-off question | `POST /{id}/search`, `POST /{id}/ask` |
| Conversations | `GET` or `POST /{id}/conversations`, `GET`, `PATCH`, or `DELETE /{id}/conversations/{chatId}` |
| Conversation turn | `POST /{id}/conversations/{chatId}/turns`, or append `/stream` |

Use `FormData` for uploads so the browser sets the multipart boundary. For
downloads, fetch with the Bearer header, check the status, then create a
temporary object URL from the PDF blob and revoke it after use. The response
supplies a filename in `Content-Disposition`. Avoid putting the access token
in a download URL. Keep document content and auth material out of telemetry
and persistent browser storage.

The upload endpoint accepts one PDF up to 10 MiB. The library sends one
request per selected file in sequence and tracks transfer progress separately. Cancel
stops the browser transfer. Refresh the library if the server may already
have accepted a cancelled upload. Library search and filters apply to the
full set of paginated document metadata visible to the current account.

Processing accepts `language=eng` (default) or `language=eng%2Bhin%2Bmar`.
The combined option requires the corresponding local Tesseract data.
A failed attempt can leave the document uploaded and retryable, with the
failure recorded in processing history. Indexing is a separate action.
Documents marked unsupported for structured extraction can still be indexed
when extracted text exists. Deleting a document also deletes its conversations.

## Streaming chat

Use `fetch` for the authenticated `POST`, check HTTP status and
`Content-Type`, and consume `response.body` incrementally. The request has
`question`, `expected_turn_count` from the latest conversation response, and an
optional `limit` from 1 to 6. Use an `AbortController` for Stop and navigation.
Decode UTF-8 across byte boundaries and buffer until a complete SSE event
arrives. Network chunks may split or combine events.

| Event | Client behavior |
| --- | --- |
| `phase` | Read `stage` as `retrieving` or `generating`. |
| `preview` | Replace the provisional answer with the `answer` snapshot. It is cumulative and carries `provisional: true`. |
| `final` | Replace the preview with the persisted `turn`. Use its validated `sources` for page references. |
| `error` | Discard the preview and handle the event's `status_code` and `message`. The HTTP status can already be `200`. |

The workspace uses a local PDF.js worker and renders the authenticated PDF
bytes into a canvas. Citation cards jump to the validated page and show the
server excerpt. The API supplies page numbers and excerpts, so the viewer
does not highlight text coordinates. Markdown answers render without raw
HTML, active links, or remote images.

Reload the conversation after an abort, a connection loss, a stale-turn
`409`, or EOF before `final`. A completed turn may already have committed
when the network disconnects. Use the refreshed turn count for any new
submission. Render retrieved source excerpts as untrusted text. Ordinary
non-streaming failures use an `error` object with `code` and `message`.

## Integration coverage

The backend suite exercises cookies, Origin rejection and authenticated PDF downloads.
The frontend browser suite runs registration, email and SMS verification, sign-in,
Remember Me, session restoration, logout and password recovery through the actual
Vite proxy. The test harness uses Mailpit, simulated SMS and isolated synthetic
accounts. See the [frontend test instructions](../frontend/README.md).

Registration codes and reset credentials include server-provided expiration
timestamps. Recovery code requests return the same message for eligible and
unknown accounts. That response supplies no expiry timestamp, so the UI shows
a resend timer and handles expiry when verification fails.
