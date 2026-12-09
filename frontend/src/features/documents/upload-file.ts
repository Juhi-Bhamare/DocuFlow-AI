export const maxPdfBytes = 10 * 1024 * 1024;

export async function validatePdf(file: File) {
  if (
    !file.name ||
    file.name !== file.name.trim() ||
    Array.from(file.name).length > 255 ||
    /[\\/]/.test(file.name) ||
    Array.from(file.name).some((character) => {
      const point = character.charCodeAt(0);
      return point < 32 || point === 127;
    })
  )
    return 'Choose a file with a valid filename.';
  if (!file.name.toLowerCase().endsWith('.pdf') || (file.type && file.type !== 'application/pdf')) {
    return 'Only PDF files are supported.';
  }
  if (file.size === 0) return 'This PDF is empty.';
  if (file.size > maxPdfBytes) return 'This PDF exceeds the 10 MiB limit.';
  if ((await file.slice(0, 5).text()) !== '%PDF-')
    return 'This file does not have a valid PDF signature.';
  return null;
}

export function uploadTransport(onProgress: (percent: number) => void) {
  return (path: string, options: RequestInit) =>
    new Promise<Response>((resolve, reject) => {
      if (
        path !== '/api/v1/documents/upload' ||
        options.method !== 'POST' ||
        !(options.body instanceof FormData)
      ) {
        reject(new TypeError('Unexpected upload request.'));
        return;
      }
      const xhr = new XMLHttpRequest();
      const signal = options.signal;
      const abort = () => xhr.abort();
      if (signal?.aborted) {
        reject(signal.reason);
        return;
      }
      xhr.open('POST', path);
      xhr.timeout = 120_000;
      new Headers(options.headers).forEach((value, name) => xhr.setRequestHeader(name, value));
      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable)
          onProgress(Math.min(100, Math.round((event.loaded / event.total) * 100)));
      };
      xhr.onabort = () =>
        reject(signal?.reason ?? new DOMException('Upload cancelled.', 'AbortError'));
      xhr.onerror = xhr.ontimeout = () => reject(new TypeError('Upload connection failed.'));
      xhr.onloadend = () => signal?.removeEventListener('abort', abort);
      xhr.onload = () => {
        if (xhr.responseURL !== new URL(path, location.origin).href || xhr.status === 0) {
          reject(new TypeError('Unexpected upload response.'));
          return;
        }
        resolve(
          new Response(xhr.responseText, {
            status: xhr.status,
            headers: {
              'Content-Type': xhr.getResponseHeader('Content-Type') ?? 'application/json',
              ...(xhr.getResponseHeader('Retry-After')
                ? { 'Retry-After': xhr.getResponseHeader('Retry-After')! }
                : {}),
            },
          }),
        );
      };
      signal?.addEventListener('abort', abort, { once: true });
      xhr.send(options.body);
    });
}
