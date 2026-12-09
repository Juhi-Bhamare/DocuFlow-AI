"""Ollama NDJSON -> provisional answer snapshots -> validated, persisted SSE result."""
import json
import time
from urllib import request

import anyio
from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder

from .embedding_client import BASE_URL, EmbeddingClient, EmbeddingError
from .access_token_service import InvalidAccessToken
from .document_rag import _SLOT, _snapshot
from .document_conversations import prepare_chat, commit_chat
from .rag_core import (GENERATION_MODEL, rank_chunks, evidence, retrieval_question,
                       prompt, parse_answer, insufficient)

MAX_JSON = 16000
MAX_WIRE = 2_000_000
MAX_LINE = 65536
_DECODER = json.JSONDecoder()
_BEFORE_COMMIT = object()


def answer_preview(raw):
    """Read only the top-level answer string, never the model's thinking or sources.

    Return the longest safely decoded prefix. The final answer still requires
    the normal strict schema/citation validation; previews are NOT evidence.
    """
    n = len(raw)
    def whitespace(i):
        while i < n and raw[i] in ' \t\r\n':
            i += 1
        return i
    i = whitespace(0)
    if i >= n or raw[i] != '{':
        return ''
    i = whitespace(i + 1)
    while i < n:
        try:
            key, i = _DECODER.raw_decode(raw, i)
        except ValueError:
            return ''
        i = whitespace(i)
        if not isinstance(key, str) or i >= n or raw[i] != ':':
            return ''
        i = whitespace(i + 1)
        if key == 'answer':
            if i >= n or raw[i] != '"':
                return ''
            start = i
            i += 1
            while i < n:
                ch = raw[i]
                if ch == '"':
                    break
                if ch == '\\':
                    if i + 1 >= n:
                        break
                    if raw[i+1] == 'u':
                        if i + 6 > n:
                            break
                        i += 6
                    else:
                        i += 2
                else:
                    i += 1
            try:
                value = json.loads(raw[start:i] + '"')
                # A streamed surrogate pair may be split between two frames.
                if value and 0xD800 <= ord(value[-1]) <= 0xDBFF:
                    value = value[:-1]
                value.encode('utf-8', errors='strict')
            except (ValueError, UnicodeError):
                return ''
            return value[:6000]
        try:
            _, i = _DECODER.raw_decode(raw, i)
        except ValueError:
            return ''
        i = whitespace(i)
        if i >= n or raw[i] != ',':
            return ''
        i = whitespace(i + 1)
    return ''


def model_stream(client, messages):
    """Yield bounded cumulative JSON content; return a normal parse_answer payload."""
    payload = {'model': GENERATION_MODEL, 'messages': messages, 'stream': True,
               'think': False, 'format': 'json', 'keep_alive': 0,
               'options': {'temperature': 0, 'num_ctx': 8192, 'num_predict': 768}}
    req = request.Request(BASE_URL + '/api/chat',
        data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
        headers={'Content-Type': 'application/json'}, method='POST')
    raw = ''
    total = 0
    started = time.monotonic()
    try:
        with client.opener.open(req, timeout=120) as response:
            if response.geturl() != BASE_URL + '/api/chat':
                raise EmbeddingError('Unexpected generation URL.')
            while True:
                line = response.readline(MAX_LINE + 1)
                total += len(line)
                if not line or total > MAX_WIRE or len(line) > MAX_LINE or time.monotonic() - started > 180:
                    raise EmbeddingError('Incomplete or oversized local generation stream.')
                if not line.strip():
                    continue
                frame = json.loads(line)
                if (not isinstance(frame, dict) or 'error' in frame or
                    frame.get('model') != GENERATION_MODEL or type(frame.get('done')) is not bool or
                    not isinstance(frame.get('message'), dict)):
                    raise EmbeddingError('Invalid generation stream frame.')
                message = frame['message']
                content = message.get('content', '')
                if not isinstance(content, str):
                    raise EmbeddingError('Invalid generation stream content.')
                raw += content
                if len(raw) > MAX_JSON:
                    raise EmbeddingError('Local answer too large.')
                if frame['done']:
                    if frame.get('done_reason', 'stop') != 'stop':
                        raise EmbeddingError('Generation ended before completion.')
                    return {'model': GENERATION_MODEL, 'done': True, 'message': {'content': raw}}
                if content:
                    yield raw
    except (OSError, ValueError, TypeError) as exc:
        raise EmbeddingError('Local generation stream unavailable or invalid.') from exc


def stream_events(database, services, token, docid, chatid, question, expected, limit, prepared):
    history, original = prepared
    if not _SLOT.acquire(blocking=False):
        yield ('error', {'status_code': 503, 'message': 'Local AI is busy. Retry shortly.'})
        return
    try:
        yield ('phase', {'stage': 'retrieving'})
        if _snapshot(database, services, token, docid) != original:
            raise HTTPException(409, 'Document index or preferences changed. Retry.')
        _, model_digest, language, chunks = original
        client = EmbeddingClient()
        if client.model_digest() != model_digest:
            raise HTTPException(409, 'Embedding model changed. Reindex first.')
        query = client.embed([retrieval_question(question, history)], expected_digest=model_digest)[0]
        sources = evidence(rank_chunks(query, chunks, limit))
        if _snapshot(database, services, token, docid) != original:
            raise HTTPException(409, 'Document index or preferences changed. Retry.')
        if sources:
            yield ('phase', {'stage': 'generating'})
            last = ''
            last_sent = 0.0
            # Close the upstream HTTP response on cancellation or validation failure.
            upstream = model_stream(client, prompt(question, sources, language, history=history))
            try:
                while True:
                    try:
                        raw = next(upstream)
                    except StopIteration as completed:
                        response = completed.value
                        break
                    preview = answer_preview(raw)
                    if preview and preview != last and time.monotonic() - last_sent >= 0.10:
                        # Recheck ownership, session, index and preferences before exposing
                        # any new private output. No DB transaction spans a network read.
                        if _snapshot(database, services, token, docid) != original:
                            raise HTTPException(409, 'Document index or preferences changed. Retry.')
                        last = preview
                        last_sent = time.monotonic()
                        yield ('preview', {'answer': preview, 'provisional': True})
            finally:
                upstream.close()
            result = parse_answer(response, sources, language)
        else:
            result = insufficient(language)
        # Return control to the ASGI task before the independent database write.
        # A disconnect can arrive while the worker is reading the last Ollama frame.
        yield _BEFORE_COMMIT
        saved = commit_chat(database, services, token, docid, chatid, question, expected, original, result)
        yield ('final', {'turn': saved})
    except InvalidAccessToken:
        yield ('error', {'status_code': 401, 'message': 'Authentication is required.'})
    except HTTPException as exc:
        yield ('error', {'status_code': exc.status_code, 'message': 'Request could not be completed. Reload or retry.'})
    except EmbeddingError:
        yield ('error', {'status_code': 503, 'message': 'Local AI returned an unavailable or invalid response. Retry.'})
    except Exception:
        # Never send private exception details to a client after headers were sent.
        yield ('error', {'status_code': 500, 'message': 'Unable to complete the conversation turn.'})
    finally:
        _SLOT.release()


def _advance(iterator):
    try:
        return next(iterator)
    except StopIteration:
        return None


async def sse_body(iterator):
    """One worker operation per event; close the generator on cancellation."""
    try:
        while True:
            event = await anyio.to_thread.run_sync(_advance, iterator)
            if event is None:
                return
            if event is _BEFORE_COMMIT:
                await anyio.lowlevel.checkpoint()
                continue
            name, payload = event
            yield 'event: ' + name + '\ndata: ' + json.dumps(jsonable_encoder(payload), ensure_ascii=True, separators=(',', ':')) + '\n\n'
    finally:
        with anyio.CancelScope(shield=True):
            await anyio.to_thread.run_sync(iterator.close)
