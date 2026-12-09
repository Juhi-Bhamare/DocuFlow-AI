import { ApiError, isRecord } from '../../shared/api/client';
import { sessionStore } from '../auth/session';

export type Source = {
  source_id: string;
  chunk_index: number;
  page_number: number;
  excerpt: string;
  similarity: number;
};
export type Turn = {
  turn_number: number;
  question: string;
  answer: string;
  status: 'answered' | 'insufficient';
  sources: Source[];
  created_at: string;
};

export type StreamEvent =
  | { event: 'phase'; data: { stage: 'retrieving' | 'generating' } }
  | { event: 'preview'; data: { answer: string; provisional: true } }
  | { event: 'final'; data: { turn: Turn } }
  | { event: 'error'; data: { message: string; status_code: number } };

function isSource(value: unknown): value is Source {
  return (
    isRecord(value) &&
    typeof value.source_id === 'string' &&
    typeof value.chunk_index === 'number' &&
    typeof value.page_number === 'number' &&
    Number.isSafeInteger(value.page_number) &&
    value.page_number >= 1 &&
    typeof value.excerpt === 'string' &&
    typeof value.similarity === 'number'
  );
}

export function isTurn(value: unknown): value is Turn {
  return (
    isRecord(value) &&
    typeof value.turn_number === 'number' &&
    typeof value.question === 'string' &&
    typeof value.answer === 'string' &&
    (value.status === 'answered' || value.status === 'insufficient') &&
    typeof value.created_at === 'string' &&
    Array.isArray(value.sources) &&
    value.sources.every(isSource)
  );
}

function invalidStream() {
  return new ApiError(
    'The chat stream returned an incomplete or invalid event.',
    200,
    'invalid_stream',
  );
}

function parseEvent(frame: string): StreamEvent | undefined {
  let name = '';
  const lines: string[] = [];
  for (const line of frame.split(/\r\n|\n|\r/)) {
    if (line.startsWith('event:')) name = line.slice(6).trim();
    if (line.startsWith('data:')) lines.push(line.slice(5).replace(/^ /, ''));
  }
  if (!name && !lines.length) return;
  let value: unknown;
  try {
    value = JSON.parse(lines.join('\n'));
  } catch {
    throw invalidStream();
  }
  if (!isRecord(value)) throw invalidStream();
  if (name === 'phase' && (value.stage === 'retrieving' || value.stage === 'generating')) {
    return { event: name, data: { stage: value.stage } };
  }
  if (name === 'preview' && typeof value.answer === 'string' && value.provisional === true) {
    return { event: name, data: { answer: value.answer, provisional: true } };
  }
  if (name === 'final' && isTurn(value.turn)) return { event: name, data: { turn: value.turn } };
  if (
    name === 'error' &&
    typeof value.message === 'string' &&
    typeof value.status_code === 'number'
  ) {
    return { event: name, data: { message: value.message, status_code: value.status_code } };
  }
  throw invalidStream();
}

export async function* readEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<StreamEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  const eventBoundary = /\r\n\r\n|\n\n|\r\r/;
  try {
    while (true) {
      const chunk = await reader.read();
      if (chunk.done) break;
      buffer += decoder.decode(chunk.value, { stream: true });
      let boundary = eventBoundary.exec(buffer);
      while (boundary) {
        if (boundary.index > 256_000) throw invalidStream();
        const event = parseEvent(buffer.slice(0, boundary.index));
        buffer = buffer.slice(boundary.index + boundary[0].length);
        if (event) {
          yield event;
          if (event.event === 'final' || event.event === 'error') return;
        }
        boundary = eventBoundary.exec(buffer);
      }
      if (buffer.length > 256_000) throw invalidStream();
    }
    throw invalidStream();
  } finally {
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}

export async function* streamConversation(
  documentId: string,
  conversationId: string,
  question: { question: string; expected_turn_count: number; limit?: number },
  signal: AbortSignal,
) {
  const path = `/api/v1/documents/${encodeURIComponent(documentId)}/conversations/${encodeURIComponent(conversationId)}/turns/stream`;
  const response = await sessionStore.authenticatedRequest(path, {
    method: 'POST',
    json: question,
    signal,
    headers: { Accept: 'text/event-stream' },
  });
  if (
    !response.body ||
    !/^text\/event-stream(?:;|$)/i.test(response.headers.get('content-type') ?? '')
  ) {
    throw invalidStream();
  }
  yield* readEvents(response.body);
}
