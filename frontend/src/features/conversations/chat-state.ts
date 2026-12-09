import { ApiError } from '../../shared/api/client';
import type { Turn } from './stream';

export type PendingQuestion = { question: string; expected: number };

export function retryStatus(turns: readonly Turn[], attempt: PendingQuestion) {
  const persisted = turns[attempt.expected];
  if (persisted?.question === attempt.question) return 'saved';
  if (turns.length !== attempt.expected) return 'changed';
  return 'retry';
}

export function chatError(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 503) return 'Local AI is unavailable or busy. Check Ollama and try again.';
    if (error.status === 409)
      return 'The conversation or document changed. The latest saved messages have been reloaded when available.';
    if (error.status === 401) return 'Your session changed. Sign in again if prompted.';
    if (error.status === 404) return 'This conversation is no longer available.';
    if (error.status === 429) return 'Too many requests. Wait before trying again.';
  }
  return 'The answer was interrupted. Check the saved conversation before retrying.';
}
