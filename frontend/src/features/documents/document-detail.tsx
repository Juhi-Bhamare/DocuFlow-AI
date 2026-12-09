import {
  Database,
  Download,
  FileSearch,
  FileText,
  MessagesSquare,
  RefreshCw,
  Trash2,
} from 'lucide-react';
import { useCallback, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router';
import { ApiError } from '../../shared/api/client';
import { Button, Card, State } from '../../shared/ui/primitives';
import { Modal } from '../../shared/ui/overlays';
import { useNotification } from '../../shared/ui/notifications';
import { documentApi } from './document-api';
import { effectiveStatus, formatDate, formatSize, indexLabels } from './document-model';
import type { DocumentItem, OcrLanguage } from './document-model';
import { DocumentStatusBadge, LoadState } from './document-ui';
import { documentError, useDocumentResource } from './document-resource';

function Financial({ id }: { id: string }) {
  const load = useCallback(
    async (signal: AbortSignal) => {
      try {
        return await documentApi.financial(id, signal);
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) return [];
        throw error;
      }
    },
    [id],
  );
  const result = useDocumentResource(load);
  return (
    <Card className="document-section">
      <h2>Extracted financial data</h2>
      {!result.data ? (
        <LoadState
          error={result.error}
          reload={result.reload}
          label="Loading financial extraction"
        />
      ) : result.data.length ? (
        <dl className="detail-data">
          {result.data.map(({ label, value }) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <p>No financial fields are available for this document.</p>
      )}
    </Card>
  );
}

function DocumentDetails({ id }: { id: string }) {
  const load = useCallback((signal: AbortSignal) => documentApi.detail(id, signal), [id]);
  const loadIndex = useCallback((signal: AbortSignal) => documentApi.index(id, signal), [id]);
  const loadHistory = useCallback((signal: AbortSignal) => documentApi.history(id, signal), [id]);
  const document = useDocumentResource(load);
  const index = useDocumentResource(loadIndex);
  const history = useDocumentResource(loadHistory);
  const [language, setLanguage] = useState<OcrLanguage>('eng');
  const [pending, setPending] = useState('');
  const [error, setError] = useState('');
  const [reasons, setReasons] = useState<string[]>([]);
  const lock = useRef(false);
  const notify = useNotification();
  const navigate = useNavigate();
  const item = document.data;
  const status = item ? effectiveStatus(item, history.data?.[0]) : undefined;

  function refresh() {
    document.reload();
    index.reload();
    history.reload();
  }

  async function perform(name: string, work: () => Promise<void>, refreshAfter = false) {
    if (lock.current) return;
    lock.current = true;
    setPending(name);
    setError('');
    try {
      const locks = navigator.locks;
      if (locks && name !== 'download') {
        await locks.request(
          `docuflow-document-${id}`,
          { ifAvailable: true },
          async (currentLock) => {
            if (!currentLock)
              throw new ApiError('An action is already running for this document.', 409, 'busy');
            await work();
          },
        );
      } else await work();
    } catch (failure) {
      setError(documentError(failure));
    } finally {
      if (refreshAfter) refresh();
      lock.current = false;
      setPending('');
    }
  }

  async function download(pdf: DocumentItem) {
    const { name, file } = await documentApi.download(pdf);
    const url = URL.createObjectURL(file);
    const anchor = window.document.createElement('a');
    anchor.href = url;
    anchor.download = name;
    window.document.body.append(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
  }

  return (
    <div className="page document-detail">
      <Link className="text-link" to="/documents">
        Back to documents
      </Link>
      {!item || !status ? (
        <LoadState error={document.error} reload={refresh} label="Loading document details" />
      ) : (
        <>
          <div className="document-detail-heading">
            <div className="tile-icon">
              <FileText size={22} aria-hidden="true" />
            </div>
            <div>
              <h1>{item.original_filename}</h1>
              <p>
                {formatSize(item.file_size_bytes)} · Uploaded {formatDate(item.created_at)}
              </p>
            </div>
            <DocumentStatusBadge status={status} />
          </div>
          <div className="document-actions">
            <Button disabled={!!pending} onClick={refresh}>
              <RefreshCw size={16} aria-hidden="true" />
              Refresh
            </Button>
            <Button
              disabled={!!pending}
              busy={pending === 'download'}
              onClick={() => void perform('download', () => download(item))}
            >
              <Download size={16} aria-hidden="true" />
              Download PDF
            </Button>
            <Modal
              title="Delete this document?"
              description="Deleting this PDF also deletes all associated conversations and their history. This action cannot be undone."
              trigger={
                <Button disabled={!!pending} className="danger-button">
                  <Trash2 size={16} aria-hidden="true" />
                  Delete document
                </Button>
              }
            >
              <p className="document-delete-name">{item.original_filename}</p>
              {error && (
                <p role="alert" className="document-error">
                  {error}
                </p>
              )}
              <Button
                className="danger-button"
                type="button"
                disabled={!!pending}
                busy={pending === 'delete'}
                onClick={() =>
                  void perform('delete', async () => {
                    const result = await documentApi.remove(id);
                    notify(
                      result.cleanupPending
                        ? 'Document deleted. Local file cleanup is pending.'
                        : 'Document deleted.',
                    );
                    navigate('/documents', { replace: true });
                  })
                }
              >
                Confirm deletion
              </Button>
            </Modal>
          </div>
          {error && (
            <p role="alert" className="document-error">
              {error}
            </p>
          )}
          <div className="document-detail-grid">
            <Card className="document-section">
              <div className="tile-icon">
                <FileSearch size={20} aria-hidden="true" />
              </div>
              <h2>Processing</h2>
              <dl className="detail-data">
                <div>
                  <dt>Document type</dt>
                  <dd>{item.document_type === 'unknown' ? 'Unclassified' : item.document_type}</dd>
                </div>
                <div>
                  <dt>Extraction method</dt>
                  <dd>{item.extraction_method?.replaceAll('_', ' ') ?? 'Not available'}</dd>
                </div>
                <div>
                  <dt>Pages</dt>
                  <dd>{item.page_count ?? 'Not available'}</dd>
                </div>
                <div>
                  <dt>Last updated</dt>
                  <dd>{formatDate(item.updated_at)}</dd>
                </div>
              </dl>
              {status === 'review_required' && <p>Review extracted data before relying on it.</p>}
              {status === 'unsupported' && (
                <p>
                  Structured extraction is unavailable for this document type. Extracted text may
                  still be indexed.
                </p>
              )}
              {status === 'failed' && (
                <p>The last processing attempt failed. Check the history for details.</p>
              )}
              {reasons.length > 0 && (
                <ul className="review-reasons">
                  {reasons.map((reason) => (
                    <li key={reason}>{reason.replaceAll('_', ' ')}</li>
                  ))}
                </ul>
              )}
              {item.status === 'uploaded' && (
                <div className="document-actions">
                  <label>
                    OCR language{' '}
                    <select
                      value={language}
                      disabled={!!pending}
                      onChange={(event) => setLanguage(event.target.value as OcrLanguage)}
                    >
                      <option value="eng">English</option>
                      <option value="eng+hin+mar">English + Hindi + Marathi</option>
                    </select>
                  </label>
                  <Button
                    variant="primary"
                    disabled={!!pending}
                    busy={pending === 'process'}
                    onClick={() =>
                      void perform(
                        'process',
                        async () => {
                          const current = await documentApi.detail(id);
                          if (current.status !== 'uploaded')
                            throw new ApiError(
                              'The processing status has changed.',
                              409,
                              'status_changed',
                            );
                          setReasons((await documentApi.process(id, language)).reasons);
                          notify('Processing complete.');
                        },
                        true,
                      )
                    }
                  >
                    {pending === 'process'
                      ? 'Processing PDF'
                      : status === 'failed'
                        ? 'Retry processing'
                        : 'Process PDF'}
                  </Button>
                </div>
              )}
              {language === 'eng+hin+mar' && item.status === 'uploaded' && (
                <p>Requires Hindi and Marathi Tesseract language data on the backend.</p>
              )}
            </Card>
            <Card className="document-section">
              <div className="tile-icon">
                <Database size={20} aria-hidden="true" />
              </div>
              <h2>Conversation index</h2>
              {!index.data ? (
                <LoadState error={index.error} reload={index.reload} label="Loading index status" />
              ) : (
                <>
                  <p>
                    {pending === 'index' ? 'Indexing document…' : indexLabels[index.data.state]}
                  </p>
                  {index.data.state === 'indexed' && (
                    <>
                      <dl className="detail-data">
                        <div>
                          <dt>Indexed chunks</dt>
                          <dd>{index.data.chunk_count}</dd>
                        </div>
                        <div>
                          <dt>Indexed pages</dt>
                          <dd>{index.data.indexed_pages.length}</dd>
                        </div>
                        <div>
                          <dt>Embedding model</dt>
                          <dd>{index.data.embedding_model ?? 'Not available'}</dd>
                        </div>
                      </dl>
                      <Link className="button button--primary" to={`/documents/${id}/workspace`}>
                        <MessagesSquare size={16} aria-hidden="true" />
                        Open document workspace
                      </Link>
                    </>
                  )}
                  {(index.data.state === 'not_indexed' || index.data.state === 'stale') && (
                    <Button
                      variant="primary"
                      disabled={!!pending}
                      busy={pending === 'index'}
                      onClick={() =>
                        void perform(
                          'index',
                          async () => {
                            await documentApi.buildIndex(id);
                            notify('Document indexed.');
                          },
                          true,
                        )
                      }
                    >
                      {index.data.state === 'stale' ? 'Rebuild index' : 'Build index'}
                    </Button>
                  )}
                  {index.data.state === 'text_unavailable' && (
                    <p>Process the PDF to extract indexable text.</p>
                  )}
                </>
              )}
            </Card>
          </div>
          {(item.document_type === 'invoice' || item.document_type === 'receipt') && (
            <Financial id={id} />
          )}
          <Card className="document-section">
            <h2>Processing history</h2>
            {!history.data ? (
              <LoadState
                error={history.error}
                reload={history.reload}
                label="Loading processing history"
              />
            ) : history.data.length === 0 ? (
              <p>There are no processing attempts yet.</p>
            ) : (
              <ul className="processing-history">
                {history.data.map((attempt) => (
                  <li key={attempt.attempt_id}>
                    <strong>
                      {attempt.outcome === 'failed'
                        ? 'Failed'
                        : attempt.outcome === 'skipped'
                          ? 'Skipped'
                          : 'Completed'}
                    </strong>
                    <span>
                      {formatDate(attempt.created_at)} · {attempt.duration_ms} ms
                    </span>
                    {attempt.error_code && (
                      <span className="document-error">{attempt.error_code}</span>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </>
      )}
    </div>
  );
}

export function DocumentDetailRoute() {
  const { id = '' } = useParams();
  return <DocumentDetails id={id} key={id} />;
}

export function DocumentWorkspace() {
  const { id = '' } = useParams();
  const load = useCallback(
    async (signal: AbortSignal) => {
      const [item, index] = await Promise.all([
        documentApi.detail(id, signal),
        documentApi.index(id, signal),
      ]);
      const conversations =
        index.state === 'indexed' ? await documentApi.conversations(id, signal) : [];
      return { item, index, conversations };
    },
    [id],
  );
  const resource = useDocumentResource(load);
  return (
    <div className="page">
      <Link className="text-link" to={`/documents/${encodeURIComponent(id)}`}>
        Back to document details
      </Link>
      {!resource.data ? (
        <LoadState
          error={resource.error}
          reload={resource.reload}
          label="Loading the document workspace"
        />
      ) : (
        <>
          <div className="page-heading">
            <h1>{resource.data.item.original_filename}</h1>
            <p>Document workspace</p>
          </div>
          <Card className="document-section">
            <h2>Conversations</h2>
            {resource.data.index.state !== 'indexed' ? (
              <State title="Index required" icon={<Database size={21} />}>
                Build the document index from the details page first.
              </State>
            ) : resource.data.conversations.length ? (
              <ul className="processing-history">
                {resource.data.conversations.map((entry) => (
                  <li key={entry.id}>
                    <strong>{entry.title}</strong>
                    <span>
                      {entry.turns} {entry.turns === 1 ? 'turn' : 'turns'} ·{' '}
                      {formatDate(entry.updated)}
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <State title="No conversations yet" icon={<MessagesSquare size={21} />}>
                This document is indexed. Conversation controls will be added in a later batch.
              </State>
            )}
          </Card>
        </>
      )}
    </div>
  );
}

export function ConversationsEntry() {
  const library = useDocumentResource(documentApi.list);
  return (
    <div className="page">
      <div className="page-heading">
        <h1>Conversations</h1>
        <p>Choose a document to check its index and open its workspace.</p>
      </div>
      <Card className="document-section">
        {!library.data ? (
          <LoadState error={library.error} reload={library.reload} label="Loading documents" />
        ) : library.data.length ? (
          <ul className="processing-history">
            {library.data.map((item) => (
              <li key={item.document_id}>
                <Link
                  className="text-link"
                  to={`/documents/${encodeURIComponent(item.document_id)}`}
                >
                  {item.original_filename}
                </Link>
                <DocumentStatusBadge status={item.status} />
              </li>
            ))}
          </ul>
        ) : (
          <State
            title="No documents to discuss"
            icon={<MessagesSquare size={21} />}
            action={
              <Link className="button button--secondary" to="/documents">
                Go to documents
              </Link>
            }
          >
            Upload a PDF to get started.
          </State>
        )}
      </Card>
    </div>
  );
}
