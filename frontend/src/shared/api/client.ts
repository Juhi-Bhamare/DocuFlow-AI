export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
    public readonly code: string,
    public readonly retryAfter: string | null = null,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

type RequestOptions = Omit<RequestInit, 'credentials' | 'redirect' | 'body'> & {
  body?: BodyInit;
  json?: unknown;
  accessToken?: string;
  transport?: (path: string, init: RequestInit) => Promise<Response>;
};

export async function apiRequest(path: string, options: RequestOptions = {}): Promise<Response> {
  // Resolve against a fixed origin to validate the normalized path before attaching credentials.
  const base = 'http://127.0.0.1';
  const url = new URL(path, base);
  if (
    !path.startsWith('/api/v1/') ||
    url.origin !== base ||
    !url.pathname.startsWith('/api/v1/') ||
    url.hash
  ) {
    throw new TypeError('Expected a relative DocuFlow API path.');
  }
  const { json, accessToken, body, transport = fetch, ...init } = options;
  const headers = new Headers(init.headers);
  headers.delete('Authorization');
  if (accessToken) headers.set('Authorization', `Bearer ${accessToken}`);
  if (json !== undefined) headers.set('Content-Type', 'application/json');

  let response: Response;
  try {
    response = await transport(url.pathname + url.search, {
      ...init,
      headers,
      body: json === undefined ? body : JSON.stringify(json),
      credentials: 'same-origin',
      redirect: 'error',
      cache: 'no-store',
    });
  } catch (error) {
    if (init.signal?.aborted) throw error;
    throw new ApiError('The local API could not be reached.', 0, 'network_error');
  }
  if (response.ok) return response;

  const payload: unknown = await response.json().catch(() => null);
  init.signal?.throwIfAborted();
  const detail = isRecord(payload) && isRecord(payload.error) ? payload.error : null;
  throw new ApiError(
    typeof detail?.message === 'string'
      ? detail.message
      : `Request failed (HTTP ${response.status}).`,
    response.status,
    typeof detail?.code === 'string' ? detail.code : 'http_error',
    response.headers.get('Retry-After'),
  );
}

export async function apiJson<T>(
  path: string,
  decode: (value: unknown) => T,
  options?: RequestOptions,
): Promise<T> {
  const response = await apiRequest(path, options);
  try {
    return decode(await response.json());
  } catch (error) {
    if (options?.signal?.aborted) throw error;
    throw new ApiError(
      'The local API returned an unexpected response.',
      response.status,
      'invalid_response',
    );
  }
}
