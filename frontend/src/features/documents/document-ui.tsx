import { CircleAlert, FileText } from 'lucide-react';
import { Link } from 'react-router';
import { Button, Skeleton, State } from '../../shared/ui/primitives';
import { formatDate, formatSize, statusLabels } from './document-model';
import type { DocumentItem, DocumentStatus } from './document-model';

export function LoadState({
  error,
  reload,
  label,
}: {
  error?: string;
  reload: () => void;
  label: string;
}) {
  return error ? (
    <State
      tone="error"
      title="Could not load"
      icon={<CircleAlert size={20} />}
      action={<Button onClick={reload}>Try again</Button>}
    >
      {error}
    </State>
  ) : (
    <Skeleton label={label} />
  );
}

export function DocumentStatusBadge({ status }: { status: DocumentStatus }) {
  return <span className={`badge doc-status doc-status--${status}`}>{statusLabels[status]}</span>;
}

export function DocumentCollection({
  items,
  view = 'list',
}: {
  items: DocumentItem[];
  view?: 'grid' | 'list';
}) {
  return (
    <ul className={`document-collection document-collection--${view}`}>
      {items.map((item) => (
        <li key={item.document_id}>
          <Link className="document-tile" to={`/documents/${encodeURIComponent(item.document_id)}`}>
            <span className="tile-icon">
              <FileText size={19} aria-hidden="true" />
            </span>
            <span className="document-tile-title">
              <strong>{item.original_filename}</strong>
              <span>
                {formatSize(item.file_size_bytes)} ·{' '}
                <time dateTime={item.created_at}>{formatDate(item.created_at)}</time>
              </span>
            </span>
            <DocumentStatusBadge status={item.status} />
          </Link>
        </li>
      ))}
    </ul>
  );
}
