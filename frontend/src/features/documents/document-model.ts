export const statuses = [
  'uploaded',
  'processing',
  'processed',
  'review_required',
  'unsupported',
  'failed',
] as const;
export type DocumentStatus = (typeof statuses)[number];
export type DocumentItem = {
  document_id: string;
  original_filename: string;
  mime_type: string;
  file_size_bytes: number;
  page_count: number | null;
  document_type: 'unknown' | 'invoice' | 'receipt' | 'other';
  status: DocumentStatus;
  extraction_method: 'digital_text' | 'ocr' | 'hybrid' | null;
  requires_review: boolean;
  created_at: string;
  updated_at: string;
};
export type IndexState = 'indexed' | 'not_indexed' | 'stale' | 'text_unavailable';
export type DocumentIndex = {
  state: IndexState;
  chunk_count: number;
  embedding_model: string | null;
  indexed_pages: number[];
};
export type Attempt = {
  attempt_id: string;
  outcome: 'completed' | 'skipped' | 'failed';
  route: string | null;
  error_code: string | null;
  duration_ms: number;
  created_at: string;
};
export type DocumentSort = 'newest' | 'oldest' | 'name' | 'size';
export type OcrLanguage = 'eng' | 'eng+hin+mar';

export const statusLabels: Record<DocumentStatus, string> = {
  uploaded: 'Uploaded',
  processing: 'Processing',
  processed: 'Processed',
  review_required: 'Review required',
  unsupported: 'Unsupported for structured extraction',
  failed: 'Processing failed',
};
export const indexLabels: Record<IndexState, string> = {
  indexed: 'Indexed',
  not_indexed: 'Not indexed',
  stale: 'Index needs updating',
  text_unavailable: 'Text unavailable',
};

export function filterDocuments(
  items: DocumentItem[],
  query: string,
  filter: DocumentStatus | 'all',
  sort: DocumentSort,
) {
  const search = query.trim().toLocaleLowerCase();
  return items
    .filter(
      (item) =>
        (filter === 'all' || item.status === filter) &&
        item.original_filename.toLocaleLowerCase().includes(search),
    )
    .sort((a, b) => {
      if (sort === 'name') return a.original_filename.localeCompare(b.original_filename);
      if (sort === 'size') return b.file_size_bytes - a.file_size_bytes;
      const difference = Date.parse(b.created_at) - Date.parse(a.created_at);
      return sort === 'oldest' ? -difference : difference;
    });
}

export function effectiveStatus(item: DocumentItem, latest?: Attempt): DocumentStatus {
  return item.status === 'uploaded' && latest?.outcome === 'failed' ? 'failed' : item.status;
}

export function formatSize(bytes: number) {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MiB`;
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KiB`;
  return `${bytes} B`;
}

export function formatDate(date: string) {
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(new Date(date));
}
