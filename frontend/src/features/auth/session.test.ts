import { afterEach, expect, it, vi } from 'vitest';
import { createSessionStore } from './session';

it('does not send an account mutation after refresh switches the signed-in user', async () => {
  const current = new Date(Date.now() + 300_000).toISOString();
  function credential(user_id: string, access_expires_at: string) {
    return Response.json({
      user_id,
      session_id: 'synthetic-session',
      access_token: 'a'.repeat(64),
      token_type: 'bearer',
      access_expires_at,
      session_expires_at: current,
      remember_me: false,
    });
  }
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(credential('first', new Date(Date.now() - 1000).toISOString()))
    .mockResolvedValueOnce(credential('second', current));
  vi.stubGlobal('fetch', fetch);
  const store = createSessionStore();
  await store.login('fixture@example.com', 'synthetic-password', false);
  await expect(
    store.authenticatedRequest('/api/v1/auth/preferences', { method: 'PUT' }),
  ).rejects.toMatchObject({ code: 'session_changed' });
  expect(fetch.mock.calls.map(([path]) => path)).toEqual([
    '/api/v1/auth/login',
    '/api/v1/auth/refresh',
  ]);
});

afterEach(() => vi.unstubAllGlobals());

it('deduplicates refreshes and keeps the access token out of subscribed state', async () => {
  const token = 'a'.repeat(64);
  const future = new Date(Date.now() + 300_000).toISOString();
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(
      Response.json({
        user_id: 'synthetic-user',
        session_id: 'synthetic-session',
        access_token: token,
        token_type: 'bearer',
        access_expires_at: future,
        session_expires_at: future,
        remember_me: false,
      }),
    )
    .mockResolvedValueOnce(Response.json({}));
  vi.stubGlobal('fetch', fetch);
  const store = createSessionStore();
  await Promise.all([store.refresh(), store.refresh()]);
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(store.getSnapshot()).toEqual({
    status: 'authenticated',
    session: {
      userId: 'synthetic-user',
      expiresAt: future,
      accessExpiresAt: future,
      rememberMe: false,
    },
  });
  await store.authenticatedRequest('/api/v1/auth/me');
  expect(new Headers(fetch.mock.calls[1]?.[1]?.headers).get('Authorization')).toBe(
    `Bearer ${token}`,
  );
});

it('makes a rejected refresh anonymous', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(null, { status: 401 })));
  const store = createSessionStore();
  await store.refresh();
  expect(store.getSnapshot()).toEqual({ status: 'anonymous' });
});

it('refreshes an expired credential before attempting to fetch a private document', async () => {
  const expired = new Date(Date.now() - 1000).toISOString();
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(
      Response.json({
        user_id: 'synthetic-user',
        session_id: 'synthetic-session',
        access_token: 'a'.repeat(64),
        token_type: 'bearer',
        access_expires_at: expired,
        session_expires_at: expired,
        remember_me: false,
      }),
    )
    .mockResolvedValueOnce(new Response(null, { status: 401 }));
  vi.stubGlobal('fetch', fetch);
  const store = createSessionStore();
  await store.login('fixture@example.com', 'synthetic-password', false);
  await expect(store.authenticatedRequest('/api/v1/documents')).rejects.toMatchObject({
    status: 401,
  });
  expect(fetch.mock.calls.map(([path]) => path)).toEqual([
    '/api/v1/auth/login',
    '/api/v1/auth/refresh',
  ]);
  expect(store.getSnapshot()).toEqual({ status: 'anonymous' });
});

it('keeps an unavailable service distinct from an anonymous session', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('offline')));
  const store = createSessionStore();
  await store.refresh();
  expect(store.getSnapshot()).toEqual({ status: 'unavailable' });
});

it('cancels a waiting caller without cancelling the shared refresh', async () => {
  let respond!: (response: Response) => void;
  const network = new Promise<Response>((resolve) => {
    respond = resolve;
  });
  const fetch = vi.fn().mockReturnValue(network);
  vi.stubGlobal('fetch', fetch);
  const store = createSessionStore();
  const controller = new AbortController();
  const request = store.authenticatedRequest('/api/v1/auth/me', { signal: controller.signal });
  const pending = store.refresh();
  controller.abort();
  await expect(request).rejects.toMatchObject({ name: 'AbortError' });
  expect(store.getSnapshot()).toEqual({ status: 'checking' });
  respond(new Response(null, { status: 401 }));
  await pending;
  expect(store.getSnapshot()).toEqual({ status: 'anonymous' });
  expect(fetch).toHaveBeenCalledTimes(1);
});

it.each(['GET', 'POST'])(
  'refreshes an expired access token and only retries safe %s requests',
  async (method) => {
    const future = new Date(Date.now() + 300_000).toISOString();
    function credential(token: string) {
      return Response.json({
        user_id: 'synthetic-user',
        session_id: 'synthetic-session',
        access_token: token,
        token_type: 'bearer',
        access_expires_at: future,
        session_expires_at: future,
        remember_me: true,
      });
    }
    const fetch = vi
      .fn()
      .mockResolvedValueOnce(credential('a'.repeat(64)))
      .mockResolvedValueOnce(new Response(null, { status: 401 }))
      .mockResolvedValueOnce(credential('b'.repeat(64)))
      .mockResolvedValueOnce(Response.json({}));
    vi.stubGlobal('fetch', fetch);
    const store = createSessionStore();
    await store.login('fixture@example.com', 'synthetic-password', true);
    const request = store.authenticatedRequest('/api/v1/auth/me', { method });
    if (method === 'POST') {
      await expect(request).rejects.toMatchObject({ status: 401 });
      expect(fetch).toHaveBeenCalledTimes(3);
    } else {
      await expect(request).resolves.toMatchObject({ status: 200 });
      expect(new Headers(fetch.mock.calls[3]?.[1]?.headers).get('Authorization')).toBe(
        'Bearer ' + 'b'.repeat(64),
      );
    }
    expect(fetch.mock.calls[2]?.[0]).toBe('/api/v1/auth/refresh');
  },
);

it('uses the cookie to revoke a session and only clears state after a successful logout', async () => {
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(new Response(null, { status: 503 }))
    .mockResolvedValueOnce(Response.json({ message: 'Logged out successfully.' }));
  vi.stubGlobal('fetch', fetch);
  const store = createSessionStore();
  await expect(store.logout()).rejects.toMatchObject({ status: 503 });
  expect(store.getSnapshot()).toEqual({ status: 'checking' });
  await store.logout();
  expect(fetch).toHaveBeenLastCalledWith(
    '/api/v1/auth/logout',
    expect.objectContaining({
      method: 'POST',
      credentials: 'same-origin',
    }),
  );
  expect(store.getSnapshot()).toEqual({ status: 'anonymous' });
});
