
import {
  BookOpen,
  FileText,
  MessagesSquare,
  PanelLeft,
  PanelRight,
  Plus,
  Trash2,
} from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router';
import { Button, Field, State } from '../../shared/ui/primitives';
import { Modal } from '../../shared/ui/overlays';
import { useNotification } from '../../shared/ui/notifications';
import { documentApi } from '../documents/document-api';
import { formatDate, formatSize } from '../documents/document-model';
import type { DocumentItem } from '../documents/document-model';
import { documentError, useDocumentResource } from '../documents/document-resource';
import { LoadState } from '../documents/document-ui';
import { conversationApi } from './conversation-api';
import type { Conversation } from './conversation-api';
import { ChatPanel } from './chat-panel';
import { PdfViewer } from './pdf-viewer';

function Insights({ item }: { item: DocumentItem }) {
  const load = useCallback(
    async (signal: AbortSignal) => {
      const id = item.document_id;
      const requests = await Promise.allSettled([
        documentApi.history(id, signal),
        item.document_type === 'invoice' || item.document_type === 'receipt'
          ? documentApi.financial(id, signal)
          : Promise.resolve([]),
      ]);
      return {
        attempts: requests[0].status === 'fulfilled' ? requests[0].value : null,
        fields: requests[1].status === 'fulfilled' ? requests[1].value : null,
      };
    },
    [item.document_id, item.document_type],
  );

  const insights = useDocumentResource(load);

  return (
    <div className="insights-block">
      <dl className="detail-data">
        <div>
          <dt>Type</dt>
          <dd>{item.document_type === 'unknown' ? 'Unclassified' : item.document_type}</dd>
        </div>
        <div>
          <dt>Extraction</dt>
          <dd>{item.extraction_method?.replaceAll('_', ' ') ?? 'Unavailable'}</dd>
        </div>
        <div>
          <dt>Size</dt>
          <dd>{formatSize(item.file_size_bytes)}</dd>
        </div>
        <div>
          <dt>Uploaded</dt>
          <dd>{formatDate(item.created_at)}</dd>
        </div>
      </dl>

      {item.requires_review && (
        <p className="workspace-note">Review the extracted values before relying on them.</p>
      )}

      {!insights.data ? (
        <LoadState
          error={insights.error}
          reload={insights.reload}
          label="Loading document insights"
        />
      ) : (
        <>
          <p>Last processing attempt: {insights.data.attempts?.[0]?.outcome ?? 'Unavailable'}</p>

          {insights.data.attempts?.[0]?.error_code && (
            <p className="workspace-note">{insights.data.attempts[0].error_code}</p>
          )}

          {insights.data.fields?.length ? (
            <dl className="detail-data">
              {insights.data.fields.map((field) => (
                <div key={field.label}>
                  <dt>{field.label}</dt>
                  <dd>{field.value}</dd>
                </div>
              ))}
            </dl>
          ) : (
            <p className="workspace-note">No financial fields are available.</p>
          )}
        </>
      )}
    </div>
  );
}

type Tab = 'navigation' | 'pdf' | 'assistant';

function DocumentWorkspaceContent({ id }: { id: string }) {
  const [search, setSearch] = useSearchParams();
  const [tab, setTab] = useState<Tab>('pdf');
  const [navigation, setNavigation] = useState(true);
  const [assistant, setAssistant] = useState(true);
  const [selectedPage, setSelectedPage] = useState(1);
  const [insights, setInsights] = useState(false);
  const [local, setLocal] = useState<Conversation[]>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [rename, setRename] = useState(false);

  const action = useRef<AbortController | null>(null);
  const notify = useNotification();

  const load = useCallback(
    async (signal: AbortSignal) => {
      const [item, index] = await Promise.all([
        documentApi.detail(id, signal),
        documentApi.index(id, signal),
      ]);

      return { item, index };
    },
    [id],
  );

  const loadChats = useCallback(
    (signal: AbortSignal) => conversationApi.list(id, signal),
    [id],
  );

  const doc = useDocumentResource(load);
  const chats = useDocumentResource(loadChats);

  const summaries = local ?? chats.data;

  const active =
    summaries?.find((entry) => entry.id === search.get('chat')) ??
    summaries?.[0];

  useEffect(() => () => action.current?.abort(), []);

  useEffect(() => () => action.current?.abort(), [active?.id]);

  function select(conversationId?: string) {
    const next = new URLSearchParams(
      conversationId ? [['chat', conversationId]] : [],
    );

    setSearch(next, { replace: true });
    setRename(false);
    setTab('assistant');
    setAssistant(true);
    setError('');
  }

  function changed(chat: Conversation) {
    const { id: chatId, title, turn_count, updated_at } = chat;

    const entry = {
      id: chatId,
      title,
      turn_count,
      updated_at,
    };

    setLocal((current) => [
      entry,
      ...(current ?? summaries ?? []).filter(
        (existing) => existing.id !== chatId,
      ),
    ]);
  }

  async function mutate(
    operation: (signal: AbortSignal) => Promise<void>,
  ) {
    if (action.current) return;

    const controller = new AbortController();

    action.current = controller;
    setBusy(true);
    setError('');

    try {
      await operation(controller.signal);
    } catch (failure) {
      if (!controller.signal.aborted) {
        setError(documentError(failure));
      }
    } finally {
      action.current = null;
      setBusy(false);
    }
  }

  function createConversation() {
    if (busy || !summaries || summaries.length >= 100) return;

    void mutate(async (signal) => {
      const created = await conversationApi.create(id, 'New conversation', signal);
      signal.throwIfAborted();
      changed(created);
      select(created.id);
    });
  }

  function openSource(page: number) {
    if (!Number.isSafeInteger(page) || page < 1) return;

    setSelectedPage(page);
    setTab('pdf');
  }

  if (!doc.data) {
    return (
      <div className="page">
        <LoadState
          error={doc.error}
          reload={doc.reload}
          label="Loading the document workspace"
        />
      </div>
    );
  }

  const { item, index } = doc.data;

  return (
    <div
      className="workspace"
      data-tab={tab}
      data-navigation={navigation}
      data-assistant={assistant}
    >
      <div className="workspace-heading">
        <div>
          <Link
            className="text-link"
            to={`/documents/${encodeURIComponent(id)}`}
          >
            Back to document details
          </Link>

          <h1>{item.original_filename}</h1>

          <p className="workspace-document-meta">
            {formatSize(item.file_size_bytes)} · {index.state === 'indexed' ? 'Ready for AI' : 'Index not ready'}
          </p>
        </div>

        <div
          className="workspace-toggle"
          role="group"
          aria-label="Workspace panels"
        >
          <Button
            aria-label="Show navigation panel"
            aria-pressed={navigation}
            onClick={() => setNavigation(!navigation)}
          >
            <PanelLeft size={17} />
          </Button>

          <Button
            aria-label="Show assistant panel"
            aria-pressed={assistant}
            onClick={() => setAssistant(!assistant)}
          >
            <PanelRight size={17} />
          </Button>
        </div>
      </div>

      <div
        className="workspace-tabs"
        role="group"
        aria-label="Choose workspace view"
      >
        <Button
          aria-pressed={tab === 'navigation'}
          onClick={() => setTab('navigation')}
        >
          <BookOpen size={16} />
          History
        </Button>

        <Button
          aria-pressed={tab === 'pdf'}
          onClick={() => setTab('pdf')}
        >
          <FileText size={16} />
          PDF
        </Button>

        <Button
          aria-pressed={tab === 'assistant'}
          onClick={() => setTab('assistant')}
        >
          <MessagesSquare size={16} />
          Assistant
        </Button>
      </div>

      <div className="workspace-grid">
        <aside
          className="workspace-panel workspace-navigation"
          aria-label="Document navigation and conversation history"
        >
          <header className="workspace-panel-header">
            <h2>Conversations</h2>

            <Button
              className="workspace-new-chat"
              variant="primary"
              aria-label="New conversation"
              busy={busy}
              disabled={busy || !summaries || summaries.length >= 100}
              onClick={createConversation}
            >
              <Plus size={17} aria-hidden="true" />
              New chat
            </Button>
          </header>

          <div className="workspace-history">
            {summaries && (
              <p className="workspace-note workspace-history-count">
                {summaries.length} {summaries.length === 1 ? 'conversation' : 'conversations'}
              </p>
            )}

            {!summaries ? (
              <LoadState
                error={chats.error}
                reload={chats.reload}
                label="Loading conversations"
              />
            ) : summaries.length ? (
              <ul>
                {summaries.map((entry) => (
                  <li key={entry.id}>
                    <Button
                      variant={active?.id === entry.id ? 'secondary' : 'ghost'}
                      aria-current={active?.id === entry.id ? 'true' : undefined}
                      disabled={busy}
                      onClick={() => select(entry.id)}
                    >
                      <span className="workspace-chat-title">{entry.title}</span>
                    </Button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="workspace-note">
                Select New chat to ask your first question about this PDF.
              </p>
            )}

            {active && (
              <div className="workspace-history-actions">
                <Button
                  variant="ghost"
                  disabled={busy}
                  onClick={() => {
                    setRename(!rename);
                    setError('');
                  }}
                >
                  Rename
                </Button>

                <Modal
                  key={active.id}
                  title="Delete conversation?"
                  description="This permanently removes the conversation and its saved answers."
                  trigger={
                    <Button
                      variant="ghost"
                      disabled={busy}
                      aria-label="Delete conversation"
                    >
                      <Trash2 size={17} />
                    </Button>
                  }
                >
                  {error && <p role="alert">{error}</p>}

                  <Button
                    busy={busy}
                    onClick={() =>
                      void mutate(async (signal) => {
                        await conversationApi.remove(id, active.id, signal);

                        signal.throwIfAborted();

                        const left = (summaries ?? []).filter(
                          (entry) => entry.id !== active.id,
                        );

                        setLocal(left);
                        select(left[0]?.id);
                        notify('Conversation deleted.');
                      })
                    }
                  >
                    Confirm conversation deletion
                  </Button>
                </Modal>
              </div>
            )}

            {rename && active && (
              <form
                className="workspace-rename"
                key={active.id}
                onSubmit={(event) => {
                  event.preventDefault();

                  const title = String(
                    new FormData(event.currentTarget).get('title') ?? '',
                  ).trim();

                  if (!title) {
                    setError('Enter a conversation title.');
                    return;
                  }

                  void mutate(async (signal) => {
                    const updated = await conversationApi.rename(
                      id,
                      active.id,
                      title,
                      signal,
                    );

                    signal.throwIfAborted();

                    changed(updated);
                    setRename(false);
                  });
                }}
              >
                <Field
                  label="Conversation title"
                  name="title"
                  defaultValue={active.title}
                  maxLength={120}
                  required
                />

                <Button type="submit" busy={busy}>
                  Save title
                </Button>
              </form>
            )}

            {error && (
              <p role="alert" className="workspace-feedback">
                {error}
              </p>
            )}

            <Button
              variant="ghost"
              aria-expanded={insights}
              onClick={() => setInsights(!insights)}
            >
              Document insights
            </Button>

            {insights && <Insights item={item} />}
          </div>
        </aside>

        <PdfViewer
          item={item}
          page={selectedPage}
          onPage={setSelectedPage}
        />

        {active ? (
          <ChatPanel
            key={active.id}
            item={item}
            conversation={active}
            canAsk={index.state === 'indexed'}
            onCitation={openSource}
            onChanged={changed}
          />
        ) : (
          <section
            className="workspace-panel chat-panel"
            aria-label="AI assistant"
          >
            <header className="workspace-panel-header">
              <h2>AI assistant</h2>
            </header>

            <State
              icon={<MessagesSquare size={22} />}
              title="Start a conversation"
              action={
                <Button
                  variant="primary"
                  busy={busy}
                  onClick={() => {
                    setTab('navigation');
                    setNavigation(true);

                    if (summaries?.length === 0) {
                      createConversation();
                    }
                  }}
                >
                  {summaries?.length === 0
                    ? 'Start new chat'
                    : 'Open conversation history'}
                </Button>
              }
            >
              Ask questions about this document once its index is ready.
            </State>
          </section>
        )}
      </div>
    </div>
  );
}

export function DocumentWorkspace() {
  const { id = '' } = useParams();

  return <DocumentWorkspaceContent key={id} id={id} />;
}
