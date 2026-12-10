
import { sessionStore } from '../auth/session';
import { ApiError, isRecord } from '../../shared/api/client';
import { statuses } from './document-model';
import type {
  Attempt,
  DocumentIndex,
  DocumentItem,
  OcrLanguage,
} from './document-model';
import { uploadTransport } from './upload-file';

const base = '/api/v1/documents';
const pathFor = (id: string) => `${base}/${encodeURIComponent(id)}`;
const string = (value: unknown): value is string => typeof value === 'string';
const integer = (value: unknown): value is number =>
  typeof value === 'number' && Number.isSafeInteger(value) && value >= 0;
const date = (value: unknown) => string(value) && Number.isFinite(Date.parse(value));
const oneOf = (value: unknown, options: readonly string[]) =>
  string(value) && options.includes(value);
const invalid = () =>
  new ApiError('The server returned unexpected document data.', 0, 'invalid_response');

// Document review response.

export type DocumentReview = {
  document_id: string;
  requires_review: boolean;
  review_record_available: boolean;
  review_status: string | null;
  review_reasons: string[];
  block_automatic_registration: boolean | null;
};

export function decodeDocument(value: unknown): DocumentItem {
  if (
    !isRecord(value) ||
    !string(value.document_id) ||
    !string(value.original_filename) ||
    !string(value.mime_type) ||
    !integer(value.file_size_bytes) ||
    (value.page_count !== null && !integer(value.page_count)) ||
    !oneOf(value.status, statuses) ||
    !oneOf(value.document_type, ['unknown', 'invoice', 'receipt', 'other']) ||
    (value.extraction_method !== null &&
      !oneOf(value.extraction_method, ['digital_text', 'ocr', 'hybrid'])) ||
    typeof value.requires_review !== 'boolean' ||
    !date(value.created_at) ||
    !date(value.updated_at)
  )
    throw invalid();

  return value as DocumentItem;
}

export function decodeIndex(value: unknown): DocumentIndex {
  if (
    !isRecord(value) ||
    !oneOf(value.state, ['indexed', 'not_indexed', 'stale', 'text_unavailable']) ||
    !integer(value.chunk_count) ||
    (value.embedding_model !== null && !string(value.embedding_model)) ||
    !Array.isArray(value.indexed_pages) ||
    !value.indexed_pages.every(integer)
  )
    throw invalid();

  return value as DocumentIndex;
}

// Validate persisted document review information.

export function decodeReview(value: unknown): DocumentReview {
  if (
    !isRecord(value) ||
    !string(value.document_id) ||
    typeof value.requires_review !== 'boolean' ||
    typeof value.review_record_available !== 'boolean' ||
    (value.review_status !== null && !string(value.review_status)) ||
    !Array.isArray(value.review_reasons) ||
    !value.review_reasons.every(string) ||
    (value.block_automatic_registration !== null &&
      typeof value.block_automatic_registration !== 'boolean')
  )
    throw invalid();

  // A missing review record must not contain review metadata.

  if (!value.review_record_available) {
    if (
      value.review_status !== null ||
      value.review_reasons.length !== 0 ||
      value.block_automatic_registration !== null
    )
      throw invalid();
  } else {
    if (
      !string(value.review_status) ||
      !value.review_status.trim() ||
      typeof value.block_automatic_registration !== 'boolean'
    )
      throw invalid();
  }

  return {
    document_id: value.document_id,
    requires_review: value.requires_review,
    review_record_available: value.review_record_available,
    review_status: value.review_status,
    review_reasons: value.review_reasons as string[],
    block_automatic_registration: value.block_automatic_registration,
  };
}

export function downloadFilename(header: string | null, fallback: string) {
  const encoded = /(?:^|;)\s*filename\*=UTF-8''([^;]+)/i.exec(header ?? '')?.[1];
  let name = fallback;

  if (encoded) {
    try {
      name = decodeURIComponent(encoded);
    } catch {
      /* Use the validated metadata filename. */
    }
  }

  const safe = Array.from(name)
    .filter((character) => character >= ' ' && character !== '\x7f')
    .join('')
    .replace(/[\\/]/g, '_')
    .trim();

  return safe.toLowerCase().endsWith('.pdf') && safe.length > 4
    ? safe
    : 'document.pdf';
}

type Options = Parameters<typeof sessionStore.authenticatedRequest>[1];

async function json<T>(
  path: string,
  decode: (value: unknown) => T,
  options?: Options,
) {
  const response = await sessionStore.authenticatedRequest(path, options);

  const value: unknown = await response.json().catch(() => {
    options?.signal?.throwIfAborted();
    throw invalid();
  });

  return decode(value);
}

function itemArray(value: unknown) {
  if (
    !isRecord(value) ||
    !Array.isArray(value.items) ||
    value.returned_count !== value.items.length
  )
    throw invalid();

  return value.items;
}

export const documentApi = {
  async list(signal: AbortSignal) {
    const byId = new Map<string, DocumentItem>();

    for (let offset = 0; ; offset += 100) {
      const page = await json(
        `${base}?limit=100&offset=${offset}`,
        (value) => itemArray(value).map(decodeDocument),
        { signal },
      );

      for (const item of page) {
        byId.set(item.document_id, item);
      }

      if (page.length < 100) {
        return [...byId.values()];
      }
    }
  },

  profile: (signal: AbortSignal) =>
    json(
      '/api/v1/auth/me',
      (value) => {
        if (!isRecord(value) || !string(value.full_name))
          throw invalid();

        return value.full_name;
      },
      { signal },
    ),

  detail: (id: string, signal?: AbortSignal) =>
    json(pathFor(id), decodeDocument, { signal }),

  // Retrieve the persisted review reasons.

  review: (id: string, signal?: AbortSignal) =>
    json(
      pathFor(id) + '/review',
      (value) => {
        const review = decodeReview(value);

        if (review.document_id !== id)
          throw invalid();

        return review;
      },
      { signal },
    ),

  index: (id: string, signal?: AbortSignal) =>
    json(pathFor(id) + '/index', decodeIndex, { signal }),

  history: (id: string, signal?: AbortSignal) =>
    json(
      pathFor(id) + '/history?limit=5',
      (value) =>
        itemArray(value).map((attempt): Attempt => {
          if (
            !isRecord(attempt) ||
            !string(attempt.attempt_id) ||
            !oneOf(attempt.outcome, ['completed', 'skipped', 'failed']) ||
            !date(attempt.created_at) ||
            !integer(attempt.duration_ms) ||
            (attempt.error_code !== null && !string(attempt.error_code)) ||
            (attempt.route !== null && !string(attempt.route))
          )
            throw invalid();

          return attempt as Attempt;
        }),
      { signal },
    ),

  financial: (id: string, signal: AbortSignal) =>
    json(
      pathFor(id) + '/financial',
      (value) => {
        if (!isRecord(value) || !isRecord(value.financial_data))
          throw invalid();

        const data = value.financial_data;

        const fields =
          value.document_type === 'invoice'
            ? [
                ['Vendor', 'vendor_name'],
                ['Invoice number', 'invoice_number'],
                ['Invoice date', 'invoice_date'],
                ['Subtotal', 'subtotal'],
                ['Tax', 'tax'],
                ['Total', 'total'],
                ['Currency', 'currency'],
              ]
            : [
                ['Merchant', 'merchant_name'],
                ['Receipt number', 'receipt_number'],
                ['Receipt date', 'receipt_date'],
                ['Subtotal', 'subtotal'],
                ['Tax', 'tax'],
                ['Total paid', 'total_paid'],
                ['Currency', 'currency'],
              ];

        return fields.flatMap(([label, key]) => {
          if (!label || !key) return [];

          const field = data[key];

          return typeof field === 'string' || typeof field === 'number'
            ? [{ label, value: String(field) }]
            : [];
        });
      },
      { signal },
    ),

  upload: (
    file: File,
    signal: AbortSignal,
    progress: (percent: number) => void,
  ) => {
    const body = new FormData();

    body.append(
      'file',
      file.type
        ? file
        : new File([file], file.name, { type: 'application/pdf' }),
    );

    return json(
      base + '/upload',
      (value) => {
        if (
          !isRecord(value) ||
          !string(value.document_id) ||
          value.status !== 'uploaded'
        )
          throw invalid();

        return value.document_id;
      },
      {
        method: 'POST',
        body,
        signal,
        transport: uploadTransport(progress),
      },
    );
  },

  process: (id: string, language: OcrLanguage) =>
    json(
      pathFor(id) + '/process?' + new URLSearchParams({ language }),
      (value) => {
        if (
          !isRecord(value) ||
          !oneOf(value.status, ['processed', 'review_required', 'unsupported']) ||
          !Array.isArray(value.review_reasons) ||
          !value.review_reasons.every(string)
        )
          throw invalid();

        return { reasons: value.review_reasons as string[] };
      },
      { method: 'POST' },
    ),

  buildIndex: (id: string) =>
    json(pathFor(id) + '/index', decodeIndex, { method: 'POST' }),

  remove: (id: string) =>
    json(
      pathFor(id),
      (value) => {
        if (
          !isRecord(value) ||
          value.deleted !== true ||
          typeof value.cleanup_pending !== 'boolean'
        )
          throw invalid();

        return { cleanupPending: value.cleanup_pending };
      },
      { method: 'DELETE' },
    ),

  async download(item: DocumentItem, signal?: AbortSignal) {
    const response = await sessionStore.authenticatedRequest(
      pathFor(item.document_id) + '/download',
      { signal },
    );

    if (
      !/^application\/pdf(?:;|$)/i.test(
        response.headers.get('Content-Type') ?? '',
      )
    )
      throw invalid();

    return {
      file: await response.blob(),
      name: downloadFilename(
        response.headers.get('Content-Disposition'),
        item.original_filename,
      ),
    };
  },

  conversations: (id: string, signal: AbortSignal) =>
    json(
      pathFor(id) + '/conversations',
      (value) => {
        if (!Array.isArray(value))
          throw invalid();

        return value.map((row) => {
          if (
            !isRecord(row) ||
            !string(row.id) ||
            !string(row.title) ||
            !integer(row.turn_count) ||
            !date(row.updated_at)
          )
            throw invalid();

          return {
            id: row.id,
            title: row.title,
            turns: row.turn_count,
            updated: row.updated_at as string,
          };
        });
      },
      { signal },
    ),
};
