
import { Copy, MessageCircle, Send, Square } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from '../../shared/api/client';
import { useNotification } from '../../shared/ui/notifications';
import { Button, State } from '../../shared/ui/primitives';
import { useDocumentResource } from '../documents/document-resource';
import { LoadState } from '../documents/document-ui';
import type { DocumentItem } from '../documents/document-model';
import { AnswerMarkdown } from './answer-markdown';
import { chatError, retryStatus } from './chat-state';
import type { PendingQuestion } from './chat-state';
import { conversationApi } from './conversation-api';
import type { Conversation, ConversationHistory } from './conversation-api';
import { streamConversation } from './stream';
import type { Source, Turn } from './stream';

export function ChatPanel({
  item,
  conversation,
  canAsk,
  onCitation,
  onChanged,
}: {
  item: DocumentItem;
  conversation: Conversation;
  canAsk: boolean;
  onCitation: (page: number) => void;
  onChanged: (summary: Conversation) => void;
}) {
  const load = useCallback(
    (signal: AbortSignal) => conversationApi.history(item.document_id, conversation.id, signal),
    [item.document_id, conversation.id],
  );

  const resource = useDocumentResource(load);
  const [saved, setSaved] = useState<ConversationHistory>();
  const history = saved ?? resource.data;
  const [question, setQuestion] = useState('');
  const [pending, setPending] = useState<PendingQuestion>();
  const [retry, setRetry] = useState<PendingQuestion>();
  const [preview, setPreview] = useState('');
  const [phase, setPhase] = useState('');
  const [error, setError] = useState('');
  const controller = useRef<AbortController | null>(null);
  const transcript = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  const mounted = useRef(true);
  const composer = useRef<HTMLTextAreaElement>(null);
  const notify = useNotification();

  useEffect(() => {
    mounted.current = true;

    return () => {
      mounted.current = false;
      controller.current?.abort();
    };
  }, []);

  useEffect(() => {
    const view = transcript.current;

    if (view && follow.current) {
      view.scrollTop = view.scrollHeight;
    }
  }, [history, pending, preview, error, phase]);

  async function send(text: string, previous?: PendingQuestion) {
    const value = text.trim();

    if (
      !value ||
      value.length > 2000 ||
      !canAsk ||
      controller.current ||
      !history ||
      history.turn_count >= 100
    )
      return;

    const abort = new AbortController();
    controller.current = abort;
    const signal = abort.signal;

    const attempt = previous ?? {
      question: value,
      expected: history.turn_count,
    };

    setPending(attempt);
    setRetry(undefined);
    setQuestion('');
    setError('');
    setPreview('');
    setPhase('Checking conversation…');

    follow.current = true;

    async function sync(attemptSignal: AbortSignal) {
      const latest = await load(attemptSignal);

      if (mounted.current) {
        setSaved(latest);
        onChanged(latest);
      }

      return latest;
    }

    try {
      const generate = async () => {
        if (previous) {
          const latest = await sync(signal);
          const result = retryStatus(latest.turns, attempt);

          if (result === 'saved') return;

          if (result === 'changed')
            throw new ApiError(
              'Stale conversation.',
              409,
              'stale_conversation',
            );
        }

        let final: Turn | undefined;

        for await (const event of streamConversation(
          item.document_id,
          conversation.id,
          {
            question: value,
            expected_turn_count: attempt.expected,
          },
          signal,
        )) {
          if (signal.aborted || !mounted.current) break;

          if (event.event === 'phase')
            setPhase(
              event.data.stage === 'retrieving'
                ? 'Finding relevant pages…'
                : 'Generating with local AI…',
            );

          if (event.event === 'preview') {
            setPreview(event.data.answer);
          }

          if (event.event === 'error')
            throw new ApiError(
              event.data.message,
              event.data.status_code,
              'stream_error',
            );

          if (event.event === 'final') {
            final = event.data.turn;
          }
        }

        signal.throwIfAborted();

        if (
          !final ||
          final.turn_number !== attempt.expected + 1 ||
          final.question !== value
        )
          throw new Error('Incomplete final turn.');

        const next: ConversationHistory = {
          ...history,
          turns: [...history.turns.slice(0, attempt.expected), final],
          turn_count: final.turn_number,
          updated_at: final.created_at,
        };

        if (mounted.current) {
          setSaved(next);
          onChanged(next);
        }
      };

      if (navigator.locks) {
        await navigator.locks.request(
          `docuflow-turn-${conversation.id}`,
          { ifAvailable: true },
          async (lock) => {
            if (!lock)
              throw new ApiError(
                'Conversation is busy.',
                409,
                'conversation_busy',
              );

            await generate();
          },
        );
      } else {
        await generate();
      }
    } catch (problem) {
      if (!mounted.current) return;

      setPreview('');
      setPhase('Checking saved messages…');

      // Stop the stream immediately, then reconcile
      // with a separate abortable read.
      const reconciliation = new AbortController();

      controller.current = reconciliation;

      let outcome: 'saved' | 'changed' | 'retry' | undefined;

      try {
        outcome = retryStatus(
          (await sync(reconciliation.signal)).turns,
          attempt,
        );
      } catch {
        /* A retry will first try to read the authoritative history again. */
      }

      if (!mounted.current) return;

      if (outcome !== 'saved') {
        if (outcome !== 'changed') {
          setRetry(attempt);
        }

        setError(
          signal.aborted
            ? 'Generation stopped.'
            : chatError(problem),
        );
      }
    } finally {
      controller.current = null;

      if (mounted.current) {
        setPending(undefined);
        setPreview('');
        setPhase('');
      }
    }
  }

  function citations(sources: Source[]) {
    if (!sources.length) return null;

    return (
      <div className="chat-citations" aria-label="Sources">
        <p className="chat-sources-heading">
          {sources.length} {sources.length === 1 ? 'source' : 'sources'}
        </p>

        {sources.map((source) => (
          <div className="source-card" key={source.source_id}>
            <Button
              className="source-button"
              onClick={() => onCitation(source.page_number)}
            >
              {source.source_id} · Page {source.page_number}
            </Button>

            <details className="source-excerpt">
              <summary>View excerpt</summary>

              <small>{item.original_filename}</small>

              <p>{source.excerpt}</p>
            </details>
          </div>
        ))}
      </div>
    );
  }

  const prompts = history?.turns.length
    ? [
        'What details support that answer?',
        'What else should I know about this document?',
      ]
    : item.document_type === 'invoice'
      ? [
          'What is the total and who issued this invoice?',
          'Summarize the main invoice details.',
        ]
      : item.document_type === 'receipt'
        ? [
            'What was purchased and what was the total?',
            'Summarize the receipt.',
          ]
        : [
            'Summarize this document.',
            'What are the most important details?',
          ];

  const available =
    !!history &&
    history.turn_count < 100 &&
    !pending &&
    canAsk;

  const canStop =
    !!pending &&
    phase !== 'Checking saved messages…';

  return (
    <section
      className="workspace-panel chat-panel"
      aria-label="AI assistant"
      onKeyDown={(event) => {
        if (event.key === 'Escape' && canStop) {
          controller.current?.abort();
        }
      }}
    >
      <header className="workspace-panel-header">
        <h2>{conversation.title}</h2>

        <span className="chat-local-label">Local AI</span>
      </header>

      <div
        className="chat-transcript"
        ref={transcript}
        onScroll={(event) => {
          const view = event.currentTarget;

          follow.current =
            view.scrollHeight - view.scrollTop - view.clientHeight < 80;
        }}
        aria-label="Conversation messages"
        tabIndex={0}
      >
        {!history ? (
          <LoadState
            error={resource.error}
            reload={resource.reload}
            label="Loading conversation"
          />
        ) : !history.turns.length && !pending && !error ? (
          <State
            icon={<MessageCircle size={22} />}
            title="Ask about this document"
          >
            Answers use the indexed text and include page references when there is supporting
            evidence.
          </State>
        ) : (
          history.turns.map((turn) => (
            <article
              className="chat-turn"
              key={turn.turn_number}
            >
              <div className="chat-user">
                <strong>You</strong>
                <p>{turn.question}</p>
              </div>

              <div className="chat-answer">
                <div className="chat-answer-heading">
                  <strong>DocuFlow AI</strong>

                  <Button
                    variant="ghost"
                    className="icon-button"
                    aria-label={`Copy answer ${turn.turn_number}`}
                    onClick={() => {
                      void navigator.clipboard?.writeText(turn.answer).then(
                        () => notify('Answer copied.'),
                        () => notify('Could not copy the answer.'),
                      );
                    }}
                  >
                    <Copy size={16} />
                  </Button>
                </div>

                {turn.status === 'insufficient' && (
                  <p className="workspace-note">
                    Insufficient document evidence
                  </p>
                )}

                <AnswerMarkdown text={turn.answer} />

                {citations(turn.sources)}
              </div>
            </article>
          ))
        )}

        {pending && (
          <article
            className="chat-turn"
            aria-label="In-progress turn"
          >
            <div className="chat-user">
              <strong>You</strong>
              <p>{pending.question}</p>
            </div>

            <div className="chat-answer">
              <strong role="status">{phase}</strong>

              {preview && (
                <>
                  <small className="workspace-note">
                    Provisional answer
                  </small>

                  <p className="chat-preview">{preview}</p>
                </>
              )}
            </div>
          </article>
        )}

        {error && (
          <div className="workspace-feedback">
            <p role="alert">{error}</p>

            {retry && (
              <Button
                disabled={!available}
                onClick={() => void send(retry.question, retry)}
              >
                Retry question
              </Button>
            )}
          </div>
        )}
      </div>

      <div className="chat-controls">
        {available && !error && (
          <div className="chat-prompt-section">
            <p className="chat-prompt-heading">
              Suggested questions
            </p>

            <div
              className="chat-prompts"
              aria-label="Suggested questions"
            >
              {prompts.map((prompt) => (
                <Button
                  key={prompt}
                  type="button"
                  onClick={() => {
                    setQuestion(prompt);
                    composer.current?.focus();
                  }}
                >
                  {prompt}
                </Button>
              ))}
            </div>
          </div>
        )}

        {!canAsk && (
          <p className="workspace-note">
            Build or update the document index to ask questions.
          </p>
        )}

        {history?.turn_count === 100 && (
          <p className="workspace-note">
            This conversation is full. Start a new conversation to continue.
          </p>
        )}

        <form
          onSubmit={(event) => {
            event.preventDefault();
            void send(question);
          }}
        >
          <label
            className="sr-only"
            htmlFor="workspace-question"
          >
            Ask a question
          </label>

          <textarea
            id="workspace-question"
            ref={composer}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            maxLength={2000}
            rows={2}
            placeholder="Ask about this document"
            disabled={!available}
            onKeyDown={(event) => {
              if (
                event.key === 'Enter' &&
                !event.shiftKey &&
                !event.nativeEvent.isComposing
              ) {
                event.preventDefault();
                void send(question);
              }
            }}
          />

          {pending ? (
            <Button
              type="button"
              disabled={!canStop}
              onClick={() => controller.current?.abort()}
            >
              <Square size={15} />
              Stop
            </Button>
          ) : (
            <Button
              variant="primary"
              type="submit"
              disabled={!available || !question.trim()}
            >
              <Send size={16} />
              Send
            </Button>
          )}
        </form>

        <div className="chat-composer-meta">
          <small className="workspace-note">
            Enter to send · Shift+Enter for a new line
          </small>

          <small className="workspace-note">
            {question.length}/2000
          </small>
        </div>
      </div>
    </section>
  );
}
