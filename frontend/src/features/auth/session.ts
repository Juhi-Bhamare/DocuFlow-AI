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

type PublicSession = { userId: string; expiresAt: string };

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
  const listeners = new Set<() => void>();

  function publish(next: SessionSnapshot) {
    snapshot = next;
    listeners.forEach((listener) => listener());
  }

  function refresh() {
    if (inFlight) return inFlight;
    const rotate = async () => {
      session = await apiJson('/api/v1/auth/refresh', decodeSession, {
        method: 'POST',
        signal: AbortSignal.timeout(10_000),
      });
      publish({
        status: 'authenticated',
        session: { userId: session.user_id, expiresAt: session.session_expires_at },
      });
    };
    // Coordinate cookie rotation across tabs when Web Locks is available.
    const request = async () => {
      const locks = globalThis.navigator?.locks;
      if (locks) await locks.request('docuflow-session-refresh', rotate);
      else await rotate();
    };
    inFlight = request()
      .catch((error: unknown) => {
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

  async function authenticatedRequest(path: string, options?: Parameters<typeof apiRequest>[1]) {
    const signal = options?.signal;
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
    if (!session) {
      const unavailable = snapshot.status === 'unavailable';
      throw new ApiError(
        unavailable ? 'The session could not be checked.' : 'Sign-in is required.',
        unavailable ? 0 : 401,
        unavailable ? 'session_unavailable' : 'session_required',
      );
    }
    // Callers decide whether to retry after a 401. A mutation may already have succeeded.
    return apiRequest(path, { ...options, accessToken: session.access_token });
  }

  return {
    refresh,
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
