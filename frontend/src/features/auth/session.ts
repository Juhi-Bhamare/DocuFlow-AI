import { ApiError, apiJson, apiRequest, isRecord } from '../../shared/api/client';

type SessionResponse = {
  user_id: string;
  session_id: string;
  access_token: string;
  token_type: 'bearer';
  access_expires_at: string;
  session_expires_at: string;
  remember_me: boolean;
};

type PublicSession = {
  userId: string;
  expiresAt: string;
  accessExpiresAt: string;
  rememberMe: boolean;
};

export type SessionSnapshot =
  | { status: 'checking' | 'anonymous' | 'unavailable' }
  | { status: 'authenticated'; session: PublicSession };

function decodeSession(value: unknown): SessionResponse {
  if (
    !isRecord(value) ||
    typeof value.user_id !== 'string' ||
    typeof value.session_id !== 'string' ||
    typeof value.access_token !== 'string' ||
    !/^[a-f0-9]{64}$/i.test(value.access_token) ||
    value.token_type !== 'bearer' ||
    typeof value.access_expires_at !== 'string' ||
    !Number.isFinite(Date.parse(value.access_expires_at)) ||
    typeof value.session_expires_at !== 'string' ||
    !Number.isFinite(Date.parse(value.session_expires_at)) ||
    typeof value.remember_me !== 'boolean'
  )
    throw new TypeError('Invalid session response.');
  return {
    user_id: value.user_id,
    session_id: value.session_id,
    access_token: value.access_token,
    token_type: value.token_type,
    access_expires_at: value.access_expires_at,
    session_expires_at: value.session_expires_at,
    remember_me: value.remember_me,
  };
}

export function createSessionStore() {
  let snapshot: SessionSnapshot = { status: 'checking' };
  let session: SessionResponse | null = null;
  let inFlight: Promise<void> | undefined;
  let cookieQueue: Promise<unknown> = Promise.resolve();
  let revision = 0;
  const listeners = new Set<() => void>();

  function publish(next: SessionSnapshot) {
    snapshot = next;
    listeners.forEach((listener) => listener());
  }

  function setSession(next: SessionResponse) {
    session = next;
    publish({
      status: 'authenticated',
      session: {
        userId: next.user_id,
        expiresAt: next.session_expires_at,
        accessExpiresAt: next.access_expires_at,
        rememberMe: next.remember_me,
      },
    });
  }

  function clear() {
    revision++;
    session = null;
    publish({ status: 'anonymous' });
  }

  function withCookie<T>(operation: () => Promise<T>) {
    const request = cookieQueue.then(async () => {
      const locks = globalThis.navigator?.locks;
      return locks ? await locks.request('docuflow-session-refresh', operation) : await operation();
    });
    cookieQueue = request.catch(() => undefined);
    return request;
  }

  function refresh() {
    if (inFlight) return inFlight;
    const started = revision;
    inFlight = withCookie(async () => {
      if (started !== revision) return;
      const next = await apiJson('/api/v1/auth/refresh', decodeSession, {
        method: 'POST',
        signal: AbortSignal.timeout(10_000),
      });
      if (started === revision) setSession(next);
    })
      .catch((error: unknown) => {
        if (started !== revision) return;
        session = null;
        publish({
          status: error instanceof ApiError && error.status === 401 ? 'anonymous' : 'unavailable',
        });
      })
      .finally(() => {
        inFlight = undefined;
      });
    return inFlight;
  }

  function login(email: string, password: string, rememberMe: boolean) {
    return withCookie(async () => {
      const next = await apiJson('/api/v1/auth/login', decodeSession, {
        method: 'POST',
        signal: AbortSignal.timeout(15000),
        json: { email, password, remember_me: rememberMe },
      });
      revision++;
      setSession(next);
    });
  }

  function logout() {
    return withCookie(async () => {
      await apiRequest('/api/v1/auth/logout', {
        method: 'POST',
        signal: AbortSignal.timeout(10000),
      });
      clear();
    });
  }

  async function authenticatedRequest(path: string, options?: Parameters<typeof apiRequest>[1]) {
    const signal = options?.signal;
    const owner = session?.user_id;
    const rejectAccountChange = () => {
      if (owner && session && owner !== session.user_id) {
        throw new ApiError(
          'The active account changed. Open the page again to continue.',
          401,
          'session_changed',
        );
      }
    };
    signal?.throwIfAborted();
    if (!session || Date.parse(session.access_expires_at) <= Date.now() + 5_000) {
      const pending = refresh();
      if (!signal) {
        await pending;
      } else {
        // Cancelling one caller must leave the shared cookie rotation running.
        let onAbort: () => void = () => undefined;
        const cancelled = new Promise<never>((_, reject) => {
          onAbort = () => reject(signal.reason);
          signal.addEventListener('abort', onAbort, { once: true });
          if (signal.aborted) onAbort();
        });
        try {
          await Promise.race([pending, cancelled]);
        } finally {
          signal.removeEventListener('abort', onAbort);
        }
      }
    }
    signal?.throwIfAborted();
    rejectAccountChange();
    if (!session) {
      const unavailable = snapshot.status === 'unavailable';
      throw new ApiError(
        unavailable ? 'The session could not be checked.' : 'Sign-in is required.',
        unavailable ? 0 : 401,
        unavailable ? 'session_unavailable' : 'session_required',
      );
    }
    const token = session.access_token;
    try {
      return await apiRequest(path, { ...options, accessToken: token });
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 401) throw error;
      // Restore the session, but only replay safe requests.
      if (session?.access_token === token) await refresh();
      signal?.throwIfAborted();
      rejectAccountChange();
      if (!session || !['GET', 'HEAD'].includes(options?.method?.toUpperCase() ?? 'GET'))
        throw error;
      return apiRequest(path, { ...options, accessToken: session.access_token });
    }
  }

  return {
    refresh,
    login,
    logout,
    clear,
    authenticatedRequest,
    getSnapshot: () => snapshot,
    subscribe(listener: () => void) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
  };
}

export const sessionStore = createSessionStore();
