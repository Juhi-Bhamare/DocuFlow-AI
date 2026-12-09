import { expect, it, vi } from 'vitest';
import { decodeDocument, decodeIndex, downloadFilename } from './document-api';
import { effectiveStatus, filterDocuments } from './document-model';
import { maxPdfBytes, uploadTransport, validatePdf } from './upload-file';

const uploaded = {
  document_id: 'example',
  original_filename: 'Report.pdf',
  mime_type: 'application/pdf',
  file_size_bytes: 15,
  page_count: null,
  document_type: 'unknown',
  status: 'uploaded',
  extraction_method: null,
  requires_review: false,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

it('accepts document and index responses matching the API contract', () => {
  expect(decodeDocument(uploaded).status).toBe('uploaded');
  expect(() => decodeDocument({ ...uploaded, status: 'ready' })).toThrow();
  expect(
    decodeIndex({ state: 'indexed', chunk_count: 2, embedding_model: 'bge-m3', indexed_pages: [1] })
      .state,
  ).toBe('indexed');
  expect(() =>
    decodeIndex({ state: 'indexed', chunk_count: -1, embedding_model: null, indexed_pages: [] }),
  ).toThrow();
});

it('filters the full collection by normalized names and status without mutating the source', () => {
  const report = decodeDocument(uploaded);
  const another = decodeDocument({
    ...uploaded,
    document_id: 'another',
    original_filename: 'Final report.pdf',
    status: 'processed',
    file_size_bytes: 33,
  });
  const items = [report, another];
  expect(filterDocuments(items, ' REPORT ', 'all', 'size')).toEqual([another, report]);
  expect(filterDocuments(items, 'final', 'uploaded', 'newest')).toEqual([]);
  expect(items).toEqual([report, another]);
});

it('shows a failed attempt while keeping the backend uploaded state retriable', () => {
  const item = decodeDocument(uploaded);
  expect(
    effectiveStatus(item, {
      attempt_id: 'example',
      outcome: 'failed',
      route: null,
      duration_ms: 20,
      error_code: 'INVALID_PDF',
      created_at: uploaded.created_at,
    }),
  ).toBe('failed');
  expect(effectiveStatus(item)).toBe('uploaded');
});

it('validates PDF filename, media type, signature and size', async () => {
  expect(await validatePdf(new File(['%PDF-1.7'], 'scan.PDF'))).toBeNull();
  expect(await validatePdf(new File(['%PDF-1.7'], 'scan.txt'))).toMatch(/Only PDF/);
  expect(await validatePdf(new File(['invalid'], 'scan.pdf', { type: 'application/pdf' }))).toMatch(
    /signature/,
  );
  expect(await validatePdf(new File([''], 'scan.pdf'))).toMatch(/empty/);
  expect(await validatePdf(new File([new Uint8Array(maxPdfBytes + 1)], 'scan.pdf'))).toMatch(
    /10 MiB/,
  );
});

it('decodes UTF-8 download names while neutralizing path separators', () => {
  expect(downloadFilename("attachment; filename*=UTF-8''caf%C3%A9.pdf", 'fallback.pdf')).toBe(
    'café.pdf',
  );
  expect(downloadFilename("attachment; filename*=UTF-8''a%2Fb.pdf", 'fallback.pdf')).toBe(
    'a_b.pdf',
  );
  expect(downloadFilename("attachment; filename*=UTF-8''%zz", 'fallback.pdf')).toBe('fallback.pdf');
});

it('reports upload progress and aborts the browser transfer on cancellation', async () => {
  const upload: { onprogress?: (event: ProgressEvent) => void } = {};
  class FakeUpload {
    upload = upload;
    onabort?: () => void;
    onloadend?: () => void;
    open() {}
    setRequestHeader() {}
    send() {}
    abort() {
      this.onabort?.();
      this.onloadend?.();
    }
  }
  vi.stubGlobal('XMLHttpRequest', FakeUpload);
  try {
    const controller = new AbortController();
    const onProgress = vi.fn();
    const request = uploadTransport(onProgress)('/api/v1/documents/upload', {
      method: 'POST',
      body: new FormData(),
      signal: controller.signal,
    });
    const progress = { lengthComputable: true, loaded: 25, total: 100 } as ProgressEvent;
    upload.onprogress?.(progress);
    expect(onProgress).toHaveBeenCalledWith(25);
    controller.abort();
    await expect(request).rejects.toMatchObject({ name: 'AbortError' });
  } finally {
    vi.unstubAllGlobals();
  }
});
