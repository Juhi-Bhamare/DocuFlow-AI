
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
import {
  effectiveStatus,
  formatDate,
  formatSize,
  indexLabels,
} from './document-model';
import type { DocumentItem, OcrLanguage } from './document-model';
import { DocumentStatusBadge, LoadState } from './document-ui';
import { documentError, useDocumentResource } from './document-resource';

function formatDuration(
  milliseconds: number | null | undefined,
): string {
  if (milliseconds == null) {
    return 'Not available';
  }

  if (milliseconds < 1000) {
    return `${milliseconds} ms`;
  }

  return `${(milliseconds / 1000).toFixed(2)} s`;
}

function Financial({ id }: { id: string }) {
  const load = useCallback(
    async (signal: AbortSignal) => {
      try {
        return await documentApi.financial(id, signal);
      } catch (error) {
        if (
          error instanceof ApiError &&
          error.status === 404
        ) {
          return [];
        }

        throw error;
      }
    },
    [id],
  );

  const result = useDocumentResource(load);

  return (
    <Card className="document-section document-financial">
      <div className="document-section-head">
        <h2>Extracted financial data</h2>
      </div>

      <p className="document-panel-description">
        Review the extracted values against your original
        PDF before relying on them.
      </p>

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
        <div className="document-panel-note">
          <FileSearch size={18} aria-hidden="true" />
          <p>
            No financial fields are available for this
            document.
          </p>
        </div>
      )}
    </Card>
  );
}

function DocumentDetails({ id }: { id: string }) {
  const load = useCallback(
    (signal: AbortSignal) => documentApi.detail(id, signal),
    [id],
  );

  const loadIndex = useCallback(
    (signal: AbortSignal) => documentApi.index(id, signal),
    [id],
  );

  const loadHistory = useCallback(
    (signal: AbortSignal) => documentApi.history(id, signal),
    [id],
  );

  const loadReview = useCallback(
    (signal: AbortSignal) => documentApi.review(id, signal),
    [id],
  );

  const review = useDocumentResource(loadReview);
  const document = useDocumentResource(load);
  const index = useDocumentResource(loadIndex);
  const history = useDocumentResource(loadHistory);

  const [language, setLanguage] =
    useState<OcrLanguage>('eng');

  const [pending, setPending] = useState('');
  const [error, setError] = useState('');
  const [reasons, setReasons] = useState<string[]>([]);
  const visibleReasons = review.data?.review_reasons.length
    ? review.data.review_reasons
    : reasons;

  const [financialRevision, setFinancialRevision] =
    useState(0);

  const lock = useRef(false);
  const notify = useNotification();
  const navigate = useNavigate();

  const item = document.data;

  const status = item
    ? effectiveStatus(item, history.data?.[0])
    : undefined;

  function refresh() {
    document.reload();
    index.reload();
    history.reload();
    review.reload();

    setFinancialRevision(
      (revision) => revision + 1,
    );
  }

  async function perform(
    name: string,
    work: () => Promise<void>,
    refreshAfter = false,
  ) {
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
            if (!currentLock) {
              throw new ApiError(
                'An action is already running for this document.',
                409,
                'busy',
              );
            }

            await work();
          },
        );
      } else {
        await work();
      }
    } catch (failure) {
      setError(documentError(failure));
    } finally {
      if (refreshAfter) {
        refresh();
      }

      lock.current = false;
      setPending('');
    }
  }

  async function download(pdf: DocumentItem) {
    const { name, file } =
      await documentApi.download(pdf);

    const url = URL.createObjectURL(file);

    const anchor =
      window.document.createElement('a');

    anchor.href = url;
    anchor.download = name;

    window.document.body.append(anchor);

    anchor.click();
    anchor.remove();

    window.setTimeout(
      () => URL.revokeObjectURL(url),
      10_000,
    );
  }

  return (
    <div className="page document-detail">
      <Link
        className="text-link document-back-link"
        to="/documents"
      >
        Back to documents
      </Link>

      {!item || !status ? (
        <LoadState
          error={document.error}
          reload={refresh}
          label="Loading document details"
        />
      ) : (
        <>
          <div className="document-detail-banner">
            <div className="document-detail-heading">
              <div className="tile-icon">
                <FileText
                  size={22}
                  aria-hidden="true"
                />
              </div>

              <div>
                <h1>{item.original_filename}</h1>

                <p>
                  {formatSize(item.file_size_bytes)}
                  {' · Uploaded '}
                  {formatDate(item.created_at)}
                </p>
              </div>

              <DocumentStatusBadge status={status} />
            </div>

            <div className="document-actions document-toolbar">
              <Button
                disabled={!!pending}
                onClick={refresh}
              >
                <RefreshCw
                  size={16}
                  aria-hidden="true"
                />
                Refresh
              </Button>

              <Button
                disabled={!!pending}
                busy={pending === 'download'}
                onClick={() =>
                  void perform(
                    'download',
                    () => download(item),
                  )
                }
              >
                <Download
                  size={16}
                  aria-hidden="true"
                />
                Download PDF
              </Button>

              <Modal
                title="Delete this document?"
                description="Deleting this PDF also deletes all associated conversations and their history. This action cannot be undone."
                trigger={
                  <Button
                    disabled={!!pending}
                    className="danger-button"
                  >
                    <Trash2
                      size={16}
                      aria-hidden="true"
                    />
                    Delete document
                  </Button>
                }
              >
                <p className="document-delete-name">
                  {item.original_filename}
                </p>

                {error && (
                  <p
                    role="alert"
                    className="document-error"
                  >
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
                      const result =
                        await documentApi.remove(id);

                      notify(
                        result.cleanupPending
                          ? 'Document deleted. Local file cleanup is pending.'
                          : 'Document deleted.',
                      );

                      navigate('/documents', {
                        replace: true,
                      });
                    })
                  }
                >
                  Confirm deletion
                </Button>
              </Modal>
            </div>
          </div>

          {error && (
            <p
              role="alert"
              className="document-error"
            >
              {error}
            </p>
          )}

          <section
            className="document-workflow-guide"
            aria-labelledby="document-workflow-title"
          >
            <h2 id="document-workflow-title">
              Prepare your document for AI
            </h2>

            <p>
              Extract the text, build the search index,
              then open the document workspace.
            </p>
          </section>

          <div className="document-detail-grid">
            <Card className="document-section document-workflow-card">
              <div className="tile-icon">
                <FileSearch
                  size={20}
                  aria-hidden="true"
                />
              </div>

              <span className="document-step-label">
                STEP 01
              </span>

              <h2>Processing</h2>

              <p className="document-panel-description">
                Extract text and identify the information
                available in your PDF.
              </p>

              <dl className="detail-data">
                <div>
                  <dt>Document type</dt>

                  <dd>
                    {item.document_type === 'unknown'
                      ? 'Unclassified'
                      : item.document_type}
                  </dd>
                </div>

                <div>
                  <dt>Extraction method</dt>

                  <dd>
                    {item.extraction_method?.replaceAll(
                      '_',
                      ' ',
                    ) ?? 'Not available'}
                  </dd>
                </div>

                <div>
                  <dt>Pages</dt>

                  <dd>
                    {item.page_count ?? 'Not available'}
                  </dd>
                </div>

                <div>
                  <dt>Last updated</dt>

                  <dd>
                    {formatDate(item.updated_at)}
                  </dd>
                </div>
              </dl>

              {status === 'review_required' && (
                <div className="document-panel-note document-panel-note--warning">
                  <FileSearch
                    size={18}
                    aria-hidden="true"
                  />

                  <p>
                    Review extracted data before relying
                    on it.
                  </p>
                </div>
              )}

              {status === 'unsupported' && (
                <div className="document-panel-note">
                  <FileSearch
                    size={18}
                    aria-hidden="true"
                  />

                  <p>
                    Structured extraction is unavailable
                    for this document type. Extracted
                    text may still be indexed.
                  </p>
                </div>
              )}

              {status === 'failed' && (
                <div className="document-panel-note document-panel-note--error">
                  <FileSearch
                    size={18}
                    aria-hidden="true"
                  />

                  <p>
                    The last processing attempt failed.
                    Check the history for details.
                  </p>
                </div>
              )}

              {(item.requires_review || status === 'review_required') &&
                !review.data && (
                  <LoadState
                    error={review.error}
                    reload={review.reload}
                    label="Loading review reasons"
                  />
                )}

              {(item.requires_review || status === 'review_required') &&
                review.data && visibleReasons.length === 0 && (
                  <p className="document-control-help">
                    No specific review reasons are available.
                  </p>
                )}

              {visibleReasons.length > 0 && (
                <ul className="review-reasons">
                  {visibleReasons.map((reason) => (
                    <li key={reason}>
                      {reason.replaceAll('_', ' ')}
                    </li>
                  ))}
                </ul>
              )}

              {item.status === 'uploaded' && (
                <div className="document-actions">
                  <label>
                    OCR language

                    <select
                      value={language}
                      disabled={!!pending}
                      onChange={(event) =>
                        setLanguage(
                          event.target.value as OcrLanguage,
                        )
                      }
                    >
                      <option value="eng">
                        English
                      </option>

                      <option value="eng+hin+mar">
                        English + Hindi + Marathi
                      </option>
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
                          const current =
                            await documentApi.detail(id);

                          if (current.status !== 'uploaded') {
                            throw new ApiError(
                              'The processing status has changed.',
                              409,
                              'status_changed',
                            );
                          }

                          const result =
                            await documentApi.process(
                              id,
                              language,
                            );

                          setReasons(result.reasons);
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

              {language === 'eng+hin+mar' &&
                item.status === 'uploaded' && (
                  <p className="document-control-help">
                    Requires Hindi and Marathi Tesseract
                    language data on the backend.
                  </p>
                )}
            </Card>

            <Card className="document-section document-workflow-card">
              <div className="tile-icon">
                <Database
                  size={20}
                  aria-hidden="true"
                />
              </div>

              <span className="document-step-label">
                STEP 02
              </span>

              <h2>Conversation index</h2>

              <p className="document-panel-description">
                Build a searchable index so local AI can
                retrieve relevant document evidence.
              </p>

              {!index.data ? (
                <LoadState
                  error={index.error}
                  reload={index.reload}
                  label="Loading index status"
                />
              ) : (
                <>
                  <p className="document-index-state">
                    {pending === 'index'
                      ? 'Indexing document…'
                      : indexLabels[index.data.state]}
                  </p>

                  {index.data.state === 'indexed' && (
                    <>
                      <dl className="detail-data">
                        <div>
                          <dt>Indexed chunks</dt>

                          <dd>
                            {index.data.chunk_count}
                          </dd>
                        </div>

                        <div>
                          <dt>Indexed pages</dt>

                          <dd>
                            {index.data.indexed_pages.length}
                          </dd>
                        </div>

                        <div>
                          <dt>Embedding model</dt>

                          <dd>
                            {index.data.embedding_model ??
                              'Not available'}
                          </dd>
                        </div>
                      </dl>

                      <div className="document-ready-panel">
                        <span className="document-step-label">
                          STEP 03
                        </span>

                        <h3>Explore your document</h3>

                        <p>
                          Ask questions, request summaries
                          and check source citations.
                        </p>

                        <Link
                          className="button button--primary"
                          to={`/documents/${id}/workspace`}
                        >
                          <MessagesSquare
                            size={16}
                            aria-hidden="true"
                          />

                          Open document workspace
                        </Link>
                      </div>
                    </>
                  )}

                  {(index.data.state === 'not_indexed' ||
                    index.data.state === 'stale') && (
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
                      {index.data.state === 'stale'
                        ? 'Rebuild index'
                        : 'Build index'}
                    </Button>
                  )}

                  {index.data.state === 'text_unavailable' && (
                    <p>
                      Process the PDF to extract indexable
                      text.
                    </p>
                  )}
                </>
              )}
            </Card>
          </div>

          {(item.document_type === 'invoice' ||
            item.document_type === 'receipt') && (
            <Financial
              id={id}
              key={`${id}:${financialRevision}`}
            />
          )}

          <Card className="document-section document-history-card">
            <div className="document-section-head">
              <h2>Processing history</h2>
            </div>

            {!history.data ? (
              <LoadState
                error={history.error}
                reload={history.reload}
                label="Loading processing history"
              />
            ) : history.data.length === 0 ? (
              <p>
                There are no processing attempts yet.
              </p>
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
                      {formatDate(attempt.created_at)}
                      {' · '}

                      <span
                        title={
                          attempt.duration_ms == null
                            ? undefined
                            : `${attempt.duration_ms} ms`
                        }
                      >
                        {formatDuration(attempt.duration_ms)}
                      </span>
                    </span>

                    {attempt.error_code && (
                      <span className="document-error">
                        {attempt.error_code}
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <div className="document-privacy-note">
            <Database
              size={18}
              aria-hidden="true"
            />

            <p>
              Document processing and AI retrieval run in
              your local DocuFlow environment.
            </p>
          </div>
        </>
      )}
    </div>
  );
}

export function DocumentDetailRoute() {
  const { id = '' } = useParams();

  return (
    <DocumentDetails
      id={id}
      key={id}
    />
  );
}

export function ConversationsEntry() {
  const library = useDocumentResource(documentApi.list);

  return (
    <div className="page conversations-entry">
      <div className="page-heading">
        <h1>Conversations</h1>

        <p>
          Choose a document to check its index and open
          its workspace.
        </p>
      </div>

      <Card className="document-section conversation-entry-card">
        <div className="document-section-head">
          <h2>Choose a document</h2>

          <Link
            className="text-link"
            to="/documents"
          >
            View library
          </Link>
        </div>

        {!library.data ? (
          <LoadState
            error={library.error}
            reload={library.reload}
            label="Loading documents"
          />
        ) : library.data.length ? (
          <ul className="document-collection document-collection--list conversation-entry-list">
            {library.data.map((item) => (
              <li key={item.document_id}>
                <Link
                  className="document-tile conversation-entry-tile"
                  to={`/documents/${encodeURIComponent(
                    item.document_id,
                  )}`}
                >
                  <span className="tile-icon">
                    <FileText
                      size={20}
                      aria-hidden="true"
                    />
                  </span>

                  <span className="document-tile-title">
                    <strong>
                      {item.original_filename}
                    </strong>

                    <span>
                      {formatSize(item.file_size_bytes)}
                      {' · Uploaded '}
                      {formatDate(item.created_at)}
                    </span>
                  </span>

                  <DocumentStatusBadge
                    status={item.status}
                  />
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <State
            title="No documents to discuss"
            icon={<MessagesSquare size={21} />}
            action={
              <Link
                className="button button--secondary"
                to="/documents"
              >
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