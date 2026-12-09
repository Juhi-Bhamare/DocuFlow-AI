import { afterEach, describe, expect, it, vi } from 'vitest';
import { apiJson, apiRequest } from './client';

afterEach(() => vi.unstubAllGlobals());

describe('API client', () => {
  it('uses a same-origin URL and cookie policy and carries cancellation', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response('{}'));
    vi.stubGlobal('fetch', fetch);
    const signal = new AbortController().signal;
    await apiRequest('/api/v1/documents', {
      method: 'POST',
      json: { example: true },
      accessToken: 'fixture',
      signal,
    });
    expect(fetch).toHaveBeenCalledWith(
      '/api/v1/documents',
      expect.objectContaining({
        credentials: 'same-origin',
        redirect: 'error',
        cache: 'no-store',
        signal,
        body: '{"example":true}',
      }),
    );
    const options = fetch.mock.calls[0]?.[1] as RequestInit;
    expect(new Headers(options.headers).get('Authorization')).toBe('Bearer fixture');
  });

  it('blocks credential-bearing requests outside the API namespace', async () => {
    const fetch = vi.fn();
    vi.stubGlobal('fetch', fetch);
    await expect(
      apiRequest('https://example.com/api/v1/documents', { accessToken: 'fixture' }),
    ).rejects.toThrow(TypeError);
    await expect(apiRequest('/api/v1/../../outside')).rejects.toThrow(TypeError);
    expect(fetch).not.toHaveBeenCalled();
  });

  it('converts backend errors and retains the retry header', async () => {
    vi.stubGlobal(
      'fetch',
      vi
        .fn()
        .mockResolvedValue(
          new Response(
            JSON.stringify({ error: { code: 'rate_limited', message: 'Try again later.' } }),
            { status: 429, headers: { 'Retry-After': '30' } },
          ),
        ),
    );
    await expect(apiRequest('/api/v1/health/ready')).rejects.toMatchObject({
      code: 'rate_limited',
      status: 429,
      retryAfter: '30',
    });
  });

  it('rejects successful responses that violate their contract', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{"unexpected":true}')));
    await expect(
      apiJson('/api/v1/health/ready', () => {
        throw new Error('Invalid shape');
      }),
    ).rejects.toMatchObject({ code: 'invalid_response' });
  });

  it('preserves caller cancellation', async () => {
    const controller = new AbortController();
    controller.abort();
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(controller.signal.reason));
    await expect(
      apiRequest('/api/v1/health/ready', { signal: controller.signal }),
    ).rejects.toMatchObject({ name: 'AbortError' });
  });
});
