import { ApiError, isRecord } from '../../shared/api/client';
import { sessionStore } from '../auth/session';
import { isTurn } from './stream';
import type { Turn } from './stream';

export type Conversation = { id: string; title: string; turn_count: number; updated_at: string };
export type ConversationHistory = Conversation & { turns: Turn[] };

function invalid() {
  return new ApiError(
    'The server returned unexpected conversation data.',
    0,
    'invalid_conversation',
  );
}

function summary(value: unknown): Conversation {
  if (
    !isRecord(value) ||
    typeof value.id !== 'string' ||
    typeof value.title !== 'string' ||
    typeof value.updated_at !== 'string' ||
    typeof value.turn_count !== 'number' ||
    !Number.isInteger(value.turn_count) ||
    value.turn_count < 0 ||
    value.turn_count > 100
  )
    throw invalid();
  return {
    id: value.id,
    title: value.title,
    turn_count: value.turn_count,
    updated_at: value.updated_at,
  };
}

function path(documentId: string, conversationId?: string) {
  const root = `/api/v1/documents/${encodeURIComponent(documentId)}/conversations`;
  return conversationId ? `${root}/${encodeURIComponent(conversationId)}` : root;
}

async function request(
  url: string,
  signal: AbortSignal,
  method = 'GET',
  json?: unknown,
): Promise<unknown> {
  const response = await sessionStore.authenticatedRequest(url, { method, json, signal });
  return response.json().catch(() => {
    signal.throwIfAborted();
    throw invalid();
  });
}

export const conversationApi = {
  async list(documentId: string, signal: AbortSignal) {
    const result = await request(path(documentId), signal);
    if (!Array.isArray(result)) throw invalid();
    return result.map(summary);
  },
  async history(documentId: string, id: string, signal: AbortSignal): Promise<ConversationHistory> {
    const url = path(documentId, id);
    const turns: Turn[] = [];
    for (let offset = 0; offset < 100; offset += 50) {
      const result = await request(`${url}?limit=50&offset=${offset}`, signal);
      const chat = summary(result);
      if (
        !isRecord(result) ||
        result.offset !== offset ||
        !Array.isArray(result.turns) ||
        !result.turns.every(isTurn) ||
        result.turns.some((turn, index) => turn.turn_number !== offset + index + 1)
      )
        throw invalid();
      turns.push(...result.turns);
      if (turns.length === chat.turn_count) return { ...chat, turns };
      if (result.turns.length !== 50 || turns.length > chat.turn_count) break;
    }
    throw invalid();
  },
  async create(documentId: string, title: string, signal: AbortSignal) {
    return summary(await request(path(documentId), signal, 'POST', { title }));
  },
  async rename(documentId: string, id: string, title: string, signal: AbortSignal) {
    return summary(await request(path(documentId, id), signal, 'PATCH', { title }));
  },
  async remove(documentId: string, id: string, signal: AbortSignal) {
    const result = await request(path(documentId, id), signal, 'DELETE');
    if (!isRecord(result) || result.deleted !== true) throw invalid();
  },
};
