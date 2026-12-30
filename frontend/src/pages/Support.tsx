import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { ApiError, api, errorMessage } from '../api';
import {
  ChatAvatar,
  ChatLog,
  ChatMessage,
  isUnsaved,
  messageKey,
  newDay,
  useArrivals,
  withUnsaved,
} from '../chat';
import {
  CopyButton,
  EmptyState,
  ErrorState,
  humanize,
  Notice,
  PageHeading,
  Skeleton,
} from '../components';
import { Icon } from '../icons';
import type { IconName } from '../icons';
import { useShop } from '../shop';
import { ItemCancellation } from './ItemCancellation';
import { ItemReturn } from './ItemReturn';
import type {
  SupportConversation,
  SupportConversationList,
  SupportConversationSummary,
  SupportExecutionMode,
  SupportMessage,
} from '../types';

const SUGGESTIONS: { question: string; icon: IconName }[] = [
  { question: 'Where is my order?', icon: 'box' },
  { question: 'What is the returns policy?', icon: 'refund' },
  { question: 'I want to speak to a human', icon: 'staff' },
];

// What writes the automated answers. It never claims more than the server reports.
const WRITES: Record<SupportConversation['execution_mode'], string> = {
  deterministic_simulation: 'Follows fixed rules. No AI model writes here.',
  ollama_local:
    'A local AI model reads your question. The answer comes from shop records.',
  openai_disabled: 'Follows fixed rules. The online AI model is off.',
  openai_mock: 'Test only. The AI model is a stand-in.',
  unrecorded: 'Automated answers.',
};

// The server names the records it checked. These are the same names in plain words.
const CHECKED_FIELDS: Record<string, string> = {
  fulfilment_events: 'delivery progress',
  total_minor: 'order total',
  'payment.provider': 'payment provider',
  'payment.status': 'payment status',
  'payment.amount_minor': 'payment amount',
  'payment.currency': 'payment currency',
};
const SOURCES: Record<string, string> = {
  'owned runtime order and purchase snapshots':
    'your order and what you bought',
  'owned simulated payment record': 'your simulated payment',
  'shop rules checked for each item': 'the shop rules for each item',
};

function Message({
  message,
  dayLabel,
  arriving,
  sending,
  latest,
}: {
  message: SupportMessage;
  dayLabel: string | null;
  arriving: boolean;
  sending: boolean;
  latest: boolean;
}) {
  // Only the newest reply offers its form, so an old one cannot be used by mistake.
  const offer =
    latest && message.role === 'assistant'
      ? message.evidence.find((item) => item.kind === 'item_action')
      : undefined;
  return (
    <ChatMessage
      message={message}
      dayLabel={dayLabel}
      arriving={arriving}
      author={
        message.role === 'customer'
          ? 'You'
          : message.role === 'staff'
            ? message.verified_staff
              ? 'Support staff'
              : 'Message author not verified'
            : 'Automated assistant'
      }
    >
      {message.evidence.length > 0 && (
        <details className="support-evidence">
          <summary>
            <Icon name="shield" />
            Evidence for this reply
          </summary>
          <ul>
            {message.evidence.map((item, index) => (
              <li key={`${item.kind}-${item.reference}-${index}`}>
                <strong>{humanize(item.kind)}:</strong> {item.reference}
                {item.version && <> · Version {item.version}</>}
                {item.fields?.length ? (
                  <p>
                    Verified fields:{' '}
                    {item.fields
                      .map((field) => CHECKED_FIELDS[field] ?? field)
                      .join(', ')}
                  </p>
                ) : null}
                {item.source && (
                  <p>Source: {SOURCES[item.source] ?? item.source}</p>
                )}
              </li>
            ))}
          </ul>
        </details>
      )}
      {offer?.order_id &&
        offer.currency &&
        (offer.action === 'cancel' ? (
          <ItemCancellation
            orderId={offer.order_id}
            currency={offer.currency}
          />
        ) : (
          <ItemReturn orderId={offer.order_id} currency={offer.currency} />
        ))}
      {isUnsaved(message) && (
        <small>{sending ? 'Sending…' : 'Not confirmed yet'}</small>
      )}
    </ChatMessage>
  );
}

function ThreadSkeleton({ label }: { label?: string }) {
  return (
    <div className="surface support-panel">
      <Skeleton shape="messages" rows={4} label={label} />
    </div>
  );
}

function SupportThread({
  conversationId,
  onSaved,
  onLockChange,
}: {
  conversationId: string;
  onSaved: (conversation: SupportConversation) => void;
  onLockChange: (locked: boolean) => void;
}) {
  const { base, mutate, user } = useShop();
  const [conversation, setConversation] = useState<SupportConversation | null>(
    null,
  );
  const [draft, setDraft] = useState('');
  const [attempt, setAttempt] = useState<{
    request_id: string;
    content: string;
    created_at: string;
  } | null>(null);
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);
  const [sending, setSending] = useState(false);
  const [retry, setRetry] = useState(0);
  const hasVerifiedStaffReply = conversation?.messages.some(
    (message) => message.role === 'staff' && message.verified_staff === true,
  );
  const withPerson = (conversation?.handling ?? 'assistant') !== 'assistant';
  const arrived = useArrivals(conversation);
  const messages = withUnsaved(
    conversation?.messages ?? [],
    'customer',
    attempt,
  );
  const path = `/support/conversations/${encodeURIComponent(conversationId)}`;
  const activeContext = useRef({ active: true });
  const composer = useRef<HTMLTextAreaElement>(null);
  const focusRequest = useRef<{
    source: Element | null;
    moved: boolean;
    confirmed: boolean;
    context: { active: boolean };
  } | null>(null);

  useLayoutEffect(() => {
    const context = { active: true };
    activeContext.current = context;
    return () => {
      context.active = false;
      focusRequest.current = null;
    };
  }, [base, conversationId, user?.id]);

  useEffect(() => {
    function movedFocus(event: Event) {
      const request = focusRequest.current;
      if (!request) return;
      // Disabling the submit button can blur it to the body without navigation.
      if (event.type === 'focusin' && event.target === document.body) return;
      if (event.target !== request.source && event.target !== composer.current)
        request.moved = true;
    }
    document.addEventListener('focusin', movedFocus);
    document.addEventListener('pointerdown', movedFocus);
    window.addEventListener('blur', movedFocus);
    return () => {
      document.removeEventListener('focusin', movedFocus);
      document.removeEventListener('pointerdown', movedFocus);
      window.removeEventListener('blur', movedFocus);
    };
  }, []);

  useLayoutEffect(() => {
    if (pending) return;
    const request = focusRequest.current;
    focusRequest.current = null;
    if (!request?.confirmed || request.moved || !request.context.active) return;
    const input = composer.current;
    if (
      input?.isConnected &&
      !input.disabled &&
      !input.readOnly &&
      (document.activeElement === request.source ||
        document.activeElement === document.body ||
        document.activeElement === input)
    )
      input.focus();
  }, [pending]);

  useEffect(() => {
    let active = true;
    const context = activeContext.current;
    setError('');
    api<SupportConversation>(`${base}${path}`)
      .then((result) => {
        if (active && context.active) setConversation(result);
      })
      .catch((reason: unknown) => {
        if (active && context.active) setError(errorMessage(reason));
      });
    return () => {
      active = false;
    };
  }, [base, path, retry, user?.id]);

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const request = attempt ?? {
      request_id: crypto.randomUUID(),
      content: draft.trim(),
      created_at: new Date().toISOString(),
    };
    if (!request.content || pending) return;
    const context = activeContext.current;
    const focus = {
      source: document.activeElement,
      moved: false,
      confirmed: false,
      context,
    };
    focusRequest.current = focus;
    setAttempt(request);
    setPending(true);
    setSending(true);
    onLockChange(true);
    setError('');
    try {
      const result = await mutate<SupportConversation>(
        `${path}/messages`,
        'POST',
        { request_id: request.request_id, content: request.content },
      );
      if (!context.active) return;
      setConversation(result);
      onSaved(result);
      setDraft('');
      setAttempt(null);
      onLockChange(false);
      focus.confirmed = true;
    } catch (reason) {
      if (!context.active) return;
      setError(errorMessage(reason));
      if (reason instanceof ApiError && reason.status < 500) {
        setAttempt(null);
        onLockChange(false);
      }
    } finally {
      if (context.active) {
        setPending(false);
        setSending(false);
      }
    }
  }

  async function refresh() {
    const context = activeContext.current;
    setPending(true);
    onLockChange(true);
    setError('');
    let unresolved = attempt !== null;
    try {
      const result = await api<SupportConversation>(`${base}${path}`);
      if (!context.active) return;
      setConversation(result);
      onSaved(result);
      if (
        attempt &&
        result.messages.some(
          (message) =>
            message.request_id === attempt.request_id &&
            // A question and its automatic answer are saved together. While a
            // person handles the chat there is no automatic answer.
            message.role === 'customer',
        )
      ) {
        setDraft('');
        setAttempt(null);
        unresolved = false;
      }
    } catch (reason) {
      if (!context.active) return;
      setError(errorMessage(reason));
    } finally {
      if (context.active) {
        setPending(false);
        onLockChange(unresolved);
      }
    }
  }

  async function reopen() {
    const context = activeContext.current;
    setPending(true);
    onLockChange(true);
    setError('');
    try {
      const result = await mutate<SupportConversation>(
        `${path}/reopen`,
        'POST',
      );
      if (!context.active) return;
      setConversation(result);
      onSaved(result);
    } catch (reason) {
      if (!context.active) return;
      setError(errorMessage(reason));
    } finally {
      if (context.active) {
        setPending(false);
        onLockChange(false);
      }
    }
  }

  async function loadEarlier() {
    if (!conversation || conversation.older_before_sequence === null) return;
    const context = activeContext.current;
    setPending(true);
    onLockChange(true);
    setError('');
    try {
      const earlier = await api<SupportConversation>(
        `${base}${path}?before_sequence=${conversation.older_before_sequence}`,
      );
      if (!context.active) return;
      setConversation((current) => {
        if (!context.active) return current;
        if (!current) return earlier;
        const seen = new Set(earlier.messages.map((message) => message.id));
        return {
          ...current,
          messages: [
            ...earlier.messages,
            ...current.messages.filter((message) => !seen.has(message.id)),
          ],
          has_older_messages: earlier.has_older_messages,
          older_before_sequence: earlier.older_before_sequence,
        };
      });
    } catch (reason) {
      if (!context.active) return;
      setError(errorMessage(reason));
    } finally {
      if (context.active) {
        setPending(false);
        onLockChange(attempt !== null);
      }
    }
  }

  if (!conversation)
    return error ? (
      <ErrorState
        message={error}
        retry={() => setRetry((value) => value + 1)}
      />
    ) : (
      <ThreadSkeleton label="Opening your conversation…" />
    );

  return (
    <section
      className="surface support-panel"
      aria-label="Current conversation"
    >
      <div className="section-heading chat-heading">
        <ChatAvatar role={withPerson ? 'staff' : 'assistant'} />
        <div>
          <p className="chat-identity">
            <strong>{withPerson ? 'Shop team' : 'Shop assistant'}</strong>
            <span className="case-badge">
              {withPerson ? 'Person' : 'Automated'}
            </span>
          </p>
          <p className="small muted">
            {withPerson
              ? 'A colleague of the shop reads and answers here.'
              : WRITES[conversation.execution_mode]}
          </p>
          <h2 className="sr-only">{conversation.reference}</h2>
        </div>
        <span className={`case-badge ${conversation.status}`}>
          {humanize(conversation.status)}
        </span>
        <CopyButton text={conversation.reference} label="Copy chat reference" />
        <button
          className="chat-icon-button"
          title="Refresh conversation"
          onClick={refresh}
          disabled={pending}
        >
          <Icon name="refund" />
          <span className="sr-only">Refresh conversation</span>
        </button>
      </div>
      {conversation.has_older_messages && (
        <button
          className="quiet-button"
          onClick={loadEarlier}
          disabled={pending}
        >
          Load earlier messages
        </button>
      )}
      <div className="support-conversation">
        {conversation.handling === 'person' && (
          <Notice>
            A person from the shop team is handling this chat, so the automated
            assistant does not answer here. Your messages are saved for them. To
            ask the assistant something else, start another conversation.
          </Notice>
        )}
        {conversation.handling === 'waiting_for_customer' && (
          <Notice>
            The shop team asked you a question. Answer it here to continue.
          </Notice>
        )}
        {!withPerson && conversation.status === 'escalated' && (
          <Notice>
            {hasVerifiedStaffReply
              ? 'A verified support staff member has replied. The automated assistant answers new messages here.'
              : 'Saved for human review. This demonstration does not notify a live support team. Until a person takes over, the automated assistant answers here.'}{' '}
            A review does not change an order or a refund by itself.
          </Notice>
        )}
        <ChatLog
          label="Conversation messages"
          latest={messages.at(-1)?.id}
          own={isUnsaved(messages.at(-1))}
        >
          {messages.length ? (
            <ol className="support-messages">
              {messages.map((message, index) => (
                <Message
                  message={message}
                  dayLabel={newDay(messages, index)}
                  arriving={arrived(message)}
                  sending={sending}
                  latest={index === messages.length - 1}
                  key={messageKey(message)}
                />
              ))}
              {sending && !withPerson && (
                <li className="chat-row assistant arriving" aria-hidden="true">
                  <div className="chat-bubble-line">
                    <ChatAvatar role="assistant" />
                    <div className="support-message assistant chat-typing">
                      <span />
                      <span />
                      <span />
                    </div>
                  </div>
                </li>
              )}
            </ol>
          ) : (
            <div className="chat-welcome">
              <ChatAvatar role="assistant" />
              <p className="chat-greeting">
                Hi
                {user?.display_name
                  ? ` ${user.display_name.split(' ')[0]}`
                  : ''}
                , good to see you.
              </p>
              <p className="muted">What can we help you investigate today?</p>
              <div
                className="chat-suggestions"
                role="group"
                aria-label="Example questions"
              >
                {SUGGESTIONS.map(({ question, icon }) => (
                  <button
                    type="button"
                    key={question}
                    disabled={pending || attempt !== null}
                    onClick={() => {
                      setDraft(question);
                      composer.current?.focus();
                    }}
                  >
                    <Icon name={icon} />
                    {question}
                  </button>
                ))}
              </div>
            </div>
          )}
        </ChatLog>
      </div>
      {error && <ErrorState message={error} />}
      <p className="sr-only" role="status">
        {pending ? 'Checking your request…' : ''}
      </p>
      {conversation.status === 'closed' ? (
        <div className="support-closed">
          <p>This conversation is closed. Reopen it to continue.</p>
          <button className="button" onClick={reopen} disabled={pending}>
            {pending ? 'Reopening…' : 'Reopen conversation'}
          </button>
        </div>
      ) : (
        <form
          className="support-composer"
          aria-label="Support message"
          aria-busy={pending}
          onSubmit={send}
        >
          <label className="sr-only" htmlFor="support-message">
            Your message
          </label>
          <div className="chat-box">
            <textarea
              id="support-message"
              ref={composer}
              value={sending ? '' : draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && (event.ctrlKey || event.metaKey))
                  event.currentTarget.form?.requestSubmit();
              }}
              rows={1}
              placeholder="Ask about an order or a policy"
              maxLength={2000}
              required
              readOnly={attempt !== null}
              disabled={pending}
              aria-describedby="support-message-help"
            />
            <button
              className="button chat-send"
              type="submit"
              disabled={pending || !draft.trim()}
            >
              <Icon name="up" />
              <span className={attempt && !pending ? '' : 'sr-only'}>
                {pending
                  ? 'Checking your request…'
                  : attempt
                    ? 'Retry same message'
                    : 'Send message'}
              </span>
            </button>
          </div>
          <p id="support-message-help" className="small muted">
            Use fictional details, up to 2,000 characters. Do not send passwords
            or card numbers. Ctrl and Enter together send the message.
          </p>
          {attempt && !pending && (
            <p className="small" role="status">
              The reply may already be saved. Retry this exact message or
              refresh the conversation to check its saved history. Your draft
              stays locked until the outcome is known.
            </p>
          )}
        </form>
      )}
    </section>
  );
}

function SupportWorkspace() {
  const { base, merchant, mutate, user } = useShop();
  const [conversations, setConversations] = useState<
    SupportConversationSummary[] | null
  >(null);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [actionError, setActionError] = useState('');
  const [starting, setStarting] = useState(false);
  const [locked, setLocked] = useState(false);
  const [retry, setRetry] = useState(0);
  const [olderOffset, setOlderOffset] = useState<number | null>(null);
  const [loadingOlder, setLoadingOlder] = useState(false);
  const [executionMode, setExecutionMode] =
    useState<SupportExecutionMode | null>(null);
  const activeContext = useRef({ active: true });

  useLayoutEffect(() => {
    const context = { active: true };
    activeContext.current = context;
    return () => {
      context.active = false;
    };
  }, [base, user?.id]);

  useEffect(() => {
    let active = true;
    const context = activeContext.current;
    setError('');
    api<SupportConversationList>(`${base}/support/conversations`)
      .then((result) => {
        if (!active || !context.active) return;
        setConversations(result.conversations);
        setExecutionMode(result.execution_mode);
        setOlderOffset(result.has_more ? result.offset + result.limit : null);
        setConversationId(
          (current) => current ?? result.conversations[0]?.id ?? null,
        );
      })
      .catch((reason: unknown) => {
        if (active && context.active) setError(errorMessage(reason));
      });
    return () => {
      active = false;
    };
  }, [base, retry, user?.id]);

  function saved(conversation: SupportConversation) {
    setConversations((current) => [
      conversation,
      ...(current ?? []).filter((item) => item.id !== conversation.id),
    ]);
  }

  async function start() {
    const context = activeContext.current;
    setStarting(true);
    setActionError('');
    try {
      const result = await mutate<SupportConversation>(
        '/support/conversations',
        'POST',
        {},
      );
      if (!context.active) return;
      saved(result);
      setConversationId(result.id);
    } catch (reason) {
      if (!context.active) return;
      setActionError(errorMessage(reason));
    } finally {
      if (context.active) setStarting(false);
    }
  }

  async function olderConversations() {
    if (olderOffset === null) return;
    const context = activeContext.current;
    setLoadingOlder(true);
    setActionError('');
    try {
      const result = await api<SupportConversationList>(
        `${base}/support/conversations?offset=${olderOffset}`,
      );
      if (!context.active) return;
      setConversations((current) => {
        if (!context.active) return current;
        const previous = current ?? [];
        const seen = new Set(previous.map((item) => item.id));
        return [
          ...previous,
          ...result.conversations.filter((item) => !seen.has(item.id)),
        ];
      });
      setOlderOffset(result.has_more ? result.offset + result.limit : null);
    } catch (reason) {
      if (!context.active) return;
      setActionError(errorMessage(reason));
    } finally {
      if (context.active) setLoadingOlder(false);
    }
  }

  return (
    <section className="container section-space support-page">
      <PageHeading
        eyebrow="A little help, kept in one place"
        title="Customer support."
      >
        <p>Questions and conversation history for {merchant.name}.</p>
      </PageHeading>
      {actionError && <ErrorState message={actionError} />}
      <div className="support-layout">
        <aside
          className="surface support-sidebar"
          aria-label="Conversation history"
        >
          <h2>Your conversations</h2>
          <button
            className="button"
            onClick={start}
            disabled={
              starting || locked || loadingOlder || conversations === null
            }
          >
            <Icon name="plus" />
            {starting ? 'Starting…' : 'Start a conversation'}
          </button>
          {error ? (
            <ErrorState
              message={error}
              retry={() => setRetry((value) => value + 1)}
            />
          ) : !conversations ? (
            <Skeleton
              shape="conversations"
              rows={3}
              label="Finding your conversations…"
            />
          ) : conversations.length ? (
            <ul className="support-history">
              {conversations.map((item) => (
                <li key={item.id}>
                  <button
                    className={item.id === conversationId ? 'selected' : ''}
                    aria-current={
                      item.id === conversationId ? 'true' : undefined
                    }
                    onClick={() => setConversationId(item.id)}
                    disabled={starting || locked}
                  >
                    <span className="sr-only">{item.reference}</span>
                    <span className={`case-badge ${item.status}`}>
                      {humanize(item.status)}
                    </span>
                    <time dateTime={item.updated_at}>
                      {new Date(item.updated_at).toLocaleString(undefined, {
                        dateStyle: 'medium',
                        timeStyle: 'short',
                      })}
                    </time>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="small muted">
              Your saved conversations will appear here.
            </p>
          )}
          {olderOffset !== null && (
            <button
              className="quiet-button"
              onClick={olderConversations}
              disabled={starting || locked || loadingOlder}
            >
              {loadingOlder
                ? 'Finding older conversations…'
                : 'Older conversations'}
            </button>
          )}
        </aside>
        {conversationId ? (
          <SupportThread
            key={`${base}:${user?.id}:${conversationId}`}
            conversationId={conversationId}
            onSaved={saved}
            onLockChange={setLocked}
          />
        ) : !conversations && !error ? (
          <ThreadSkeleton />
        ) : (
          <EmptyState title="Let's work through it together." icon="chat">
            <p>Start a conversation to ask about an order or a store policy.</p>
          </EmptyState>
        )}
      </div>
      <div className="support-mode">
        <Notice>
          {executionMode === 'deterministic_simulation'
            ? 'Simulated support: replies follow a deterministic workflow. No live AI model is connected. '
            : executionMode === 'ollama_local'
              ? 'Local Ollama is configured to interpret questions. Verified backend records determine the reply; a model may be unavailable. '
              : executionMode === 'openai_disabled'
                ? 'Online model inference is disabled. No paid model is connected. '
                : executionMode === 'openai_mock'
                  ? 'Test-only model responses are mocked. No live cloud model is connected. '
                  : 'Finding the configured support mode. '}
          This chat can investigate orders and approved policies. It can offer
          to cancel or return one item, and nothing changes until you confirm
          it. It cannot take payments or send refunds.
        </Notice>
      </div>
    </section>
  );
}

export function SupportPage() {
  const { base, user } = useShop();
  // Reset state before effects can request a thread under another shop or account.
  return <SupportWorkspace key={`${base}:${user?.id}`} />;
}
