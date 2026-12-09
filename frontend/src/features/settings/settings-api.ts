import { ApiError, isRecord } from '../../shared/api/client';
import type { Theme } from '../../shared/theme/preference';
import { sessionStore } from '../auth/session';

export const answerLanguages = {
  auto: 'Automatic',
  en: 'English',
  hi: 'Hindi',
  mr: 'Marathi',
} as const;
export type AnswerLanguage = keyof typeof answerLanguages;
export type Preferences = { theme: Theme; answer_language: AnswerLanguage };
export type ContactKind = 'email' | 'phone';
type Contact = { kind: ContactKind; destination: string; current_password: string };
export type Profile = {
  full_name: string;
  email: string;
  phone_number: string | null;
  email_verified: boolean;
  phone_verified: boolean;
  created_at: string;
};
export type ActiveSession = {
  session_id: string;
  created_at: string;
  expires_at: string;
  remember_me: boolean;
  is_current: boolean;
};

function invalid() {
  return new ApiError(
    'The account service returned an unexpected response.',
    0,
    'invalid_account_response',
  );
}

export function decodePreferences(value: unknown): Preferences {
  if (
    !isRecord(value) ||
    (value.theme !== 'system' && value.theme !== 'light' && value.theme !== 'dark') ||
    (value.answer_language !== 'auto' &&
      value.answer_language !== 'en' &&
      value.answer_language !== 'hi' &&
      value.answer_language !== 'mr')
  )
    throw invalid();
  return { theme: value.theme, answer_language: value.answer_language };
}

export function decodeProfile(value: unknown): Profile {
  if (
    !isRecord(value) ||
    typeof value.full_name !== 'string' ||
    typeof value.email !== 'string' ||
    (value.phone_number !== null && typeof value.phone_number !== 'string') ||
    typeof value.email_verified !== 'boolean' ||
    typeof value.phone_verified !== 'boolean' ||
    typeof value.created_at !== 'string' ||
    !Number.isFinite(Date.parse(value.created_at))
  )
    throw invalid();
  return {
    full_name: value.full_name,
    email: value.email,
    phone_number: value.phone_number,
    email_verified: value.email_verified,
    phone_verified: value.phone_verified,
    created_at: value.created_at,
  };
}

function decodeSession(value: unknown): ActiveSession {
  if (
    !isRecord(value) ||
    typeof value.session_id !== 'string' ||
    typeof value.created_at !== 'string' ||
    typeof value.expires_at !== 'string' ||
    !Number.isFinite(Date.parse(value.created_at)) ||
    !Number.isFinite(Date.parse(value.expires_at)) ||
    typeof value.remember_me !== 'boolean' ||
    typeof value.is_current !== 'boolean'
  )
    throw invalid();
  return {
    session_id: value.session_id,
    created_at: value.created_at,
    expires_at: value.expires_at,
    remember_me: value.remember_me,
    is_current: value.is_current,
  };
}

async function account<T>(
  path: string,
  decode: (value: unknown) => T,
  method = 'GET',
  json?: unknown,
  signal?: AbortSignal,
) {
  const response = await sessionStore.authenticatedRequest('/api/v1/auth' + path, {
    method,
    json,
    signal: signal ?? AbortSignal.timeout(15000),
  });
  return decode(
    await response.json().catch((error: unknown) => {
      signal?.throwIfAborted();
      if (error instanceof DOMException && error.name === 'AbortError') throw error;
      throw invalid();
    }),
  );
}

function message(value: unknown) {
  if (!isRecord(value) || typeof value.message !== 'string') throw invalid();
  return value.message;
}

export const settingsApi = {
  profile: (signal: AbortSignal) => account('/me', decodeProfile, 'GET', undefined, signal),
  rename: (full_name: string) => account('/me', decodeProfile, 'PATCH', { full_name }),
  requestContact: (contact: Contact) =>
    account(
      '/contact/request',
      (value) => {
        if (
          !isRecord(value) ||
          typeof value.challenge_id !== 'string' ||
          typeof value.expires_at !== 'string' ||
          !Number.isFinite(Date.parse(value.expires_at)) ||
          value.channel !== (contact.kind === 'email' ? 'email' : 'sms')
        )
          throw invalid();
        return { id: value.challenge_id, expiresAt: Date.parse(value.expires_at) };
      },
      'POST',
      contact,
    ),
  verifyContact: (contact: Contact, challenge_id: string, code: string) =>
    account('/contact/verify', message, 'POST', { ...contact, challenge_id, code }),
  changePassword: (current_password: string, new_password: string) =>
    account('/password/change', message, 'POST', { current_password, new_password }),
  async sessions(signal: AbortSignal) {
    const items = new Map<string, ActiveSession>();
    const limit = 50;
    for (let offset = 0; ; offset += limit) {
      const result = await account(
        `/sessions?limit=${limit}&offset=${offset}`,
        (value) => {
          if (
            !isRecord(value) ||
            !Array.isArray(value.items) ||
            typeof value.has_more !== 'boolean' ||
            value.offset !== offset ||
            value.limit !== limit ||
            (value.has_more && !value.items.length)
          )
            throw invalid();
          return { items: value.items.map(decodeSession), more: value.has_more };
        },
        'GET',
        undefined,
        signal,
      );
      for (const item of result.items) items.set(item.session_id, item);
      if (!result.more)
        return [...items.values()].sort((a, b) => Number(b.is_current) - Number(a.is_current));
    }
  },
  revoke: (id: string) => account(`/sessions/${encodeURIComponent(id)}`, message, 'DELETE'),
  revokeOthers: () => account('/sessions/revoke-others', message, 'POST'),
  preferences: (signal: AbortSignal) =>
    account('/preferences', decodePreferences, 'GET', undefined, signal),
  savePreferences: (preferences: Preferences) =>
    account('/preferences', decodePreferences, 'PUT', preferences),
  remove: (current_password: string, confirmation: string) =>
    account('/me', message, 'DELETE', { current_password, confirmation }),
};
