import { afterEach, expect, it, vi } from 'vitest';
import { sessionStore } from '../auth/session';
import { decodePreferences, decodeProfile, settingsApi } from './settings-api';

afterEach(() => vi.restoreAllMocks());

it('validates answer language separately from theme', () => {
  expect(decodePreferences({ theme: 'dark', answer_language: 'mr' })).toEqual({
    theme: 'dark',
    answer_language: 'mr',
  });
  expect(() => decodePreferences({ theme: 'hi', answer_language: 'system' })).toThrow();
});

it('requires explicit profile verification flags', () => {
  const profile = {
    full_name: 'Example',
    email: 'sample@example.com',
    phone_number: null,
    email_verified: true,
    phone_verified: false,
    created_at: '2026-01-01T00:00:00Z',
  };
  expect(decodeProfile(profile)).toEqual(profile);
  expect(() => decodeProfile({ ...profile, phone_verified: undefined })).toThrow();
});

it('reads all session pages and sorts the current session first', async () => {
  const shared = {
    created_at: '2026-01-01T00:00:00Z',
    expires_at: '2026-01-02T00:00:00Z',
    remember_me: false,
  };
  const request = vi
    .spyOn(sessionStore, 'authenticatedRequest')
    .mockResolvedValueOnce(
      Response.json({
        items: [{ ...shared, session_id: 'other', is_current: false }],
        offset: 0,
        limit: 50,
        has_more: true,
      }),
    )
    .mockResolvedValueOnce(
      Response.json({
        items: [{ ...shared, session_id: 'current', is_current: true }],
        offset: 50,
        limit: 50,
        has_more: false,
      }),
    );
  expect(
    (await settingsApi.sessions(new AbortController().signal)).map((session) => session.session_id),
  ).toEqual(['current', 'other']);
  expect(request.mock.calls.map(([path]) => path)).toEqual([
    '/api/v1/auth/sessions?limit=50&offset=0',
    '/api/v1/auth/sessions?limit=50&offset=50',
  ]);
});

it('uses matching recipient channels and submits the explicit password and OTP', async () => {
  const request = vi
    .spyOn(sessionStore, 'authenticatedRequest')
    .mockResolvedValueOnce(
      Response.json({
        channel: 'email',
        challenge_id: 'challenge',
        expires_at: '2026-01-01T00:00:00Z',
      }),
    )
    .mockResolvedValueOnce(Response.json({ message: 'Contact updated.' }));
  const contact = {
    kind: 'email' as const,
    destination: 'sample@example.com',
    current_password: 'synthetic-password',
  };
  const challenge = await settingsApi.requestContact(contact);
  await settingsApi.verifyContact(contact, challenge.id, '012345');
  expect(request.mock.calls[1]).toEqual([
    '/api/v1/auth/contact/verify',
    expect.objectContaining({
      method: 'POST',
      json: { ...contact, challenge_id: 'challenge', code: '012345' },
    }),
  ]);
});
