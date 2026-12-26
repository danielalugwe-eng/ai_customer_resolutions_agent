// Shared chat building blocks for the customer and staff support pages.
// Patterns adapted (not copied) from MIT-licensed references; see THIRD_PARTY_NOTICES.md:
// - assistant-ui: viewport that follows the newest message, "jump to latest" button,
//   starter suggestions and a typing indicator. Its Enter-to-send composer was not
//   adopted: the WP1 acceptance tests require Enter to add a new line.
// - shadcn-admin (features/chats): two-pane inbox, day separators and initials avatars.
import { useLayoutEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { Icon } from './icons';
import type { IconName } from './icons';
import type { SupportMessage } from './types';

export function ChatLog({
  label,
  latest,
  own = false,
  children,
}: {
  label: string;
  latest: string | undefined;
  /** The newest message was written by the person looking at this page. */
  own?: boolean;
  children: ReactNode;
}) {
  const viewport = useRef<HTMLDivElement>(null);
  const following = useRef(true);
  const [away, setAway] = useState(false);

  // Someone reading older messages is not pulled away, except by their own message.
  useLayoutEffect(() => {
    const element = viewport.current;
    if (!element || !(own || following.current)) return;
    following.current = true;
    element.scrollTop = element.scrollHeight;
  }, [latest, own]);

  function jump() {
    const element = viewport.current;
    if (!element) return;
    const still = window.matchMedia?.(
      '(prefers-reduced-motion: reduce)',
    ).matches;
    element.scrollTo({
      top: element.scrollHeight,
      behavior: still ? 'auto' : 'smooth',
    });
  }

  return (
    <div className="chat-log-frame">
      <div
        ref={viewport}
        className="chat-log"
        role="log"
        aria-label={label}
        aria-live="polite"
        tabIndex={0}
        onScroll={(event) => {
          const element = event.currentTarget;
          const distance =
            element.scrollHeight - element.scrollTop - element.clientHeight;
          following.current = distance <= 80;
          setAway(distance > 80);
        }}
      >
        {children}
      </div>
      {away && (
        <button type="button" className="chat-jump" onClick={jump}>
          Jump to latest message <Icon name="down" />
        </button>
      )}
    </div>
  );
}

function day(value: string | undefined) {
  const date = new Date(value ?? '');
  if (Number.isNaN(date.getTime())) return null;
  const today = new Date();
  const yesterday = new Date(today);
  yesterday.setDate(today.getDate() - 1);
  if (date.toDateString() === today.toDateString()) return 'Today';
  if (date.toDateString() === yesterday.toDateString()) return 'Yesterday';
  return date.toLocaleDateString(undefined, {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  });
}

/** The day label to show above a message, when it starts a new day. */
export function newDay(messages: SupportMessage[], index: number) {
  const current = day(messages[index].created_at);
  return index > 0 && day(messages[index - 1].created_at) === current
    ? null
    : current;
}

/** Tells messages that arrived while the conversation was open from its history. */
export function useArrivals(
  conversation: { id: string; messages: SupportMessage[] } | null,
) {
  const [opened, setOpened] = useState({ id: '', sequence: -1 });
  if (conversation && conversation.id !== opened.id)
    setOpened({
      id: conversation.id,
      sequence: conversation.messages.at(-1)?.sequence ?? -1,
    });
  return (message: SupportMessage) => message.sequence > opened.sequence;
}

/**
 * Adds a message that was just sent, so it shows at once. It leaves again when the
 * saved copy of the same request is in the list.
 */
export function withUnsaved(
  messages: SupportMessage[],
  role: SupportMessage['role'],
  sent: Pick<SupportMessage, 'request_id' | 'content' | 'created_at'> | null,
): SupportMessage[] {
  if (
    !sent ||
    messages.some(
      (message) =>
        message.role === role && message.request_id === sent.request_id,
    )
  )
    return messages;
  return [
    ...messages,
    {
      id: sent.request_id,
      request_id: sent.request_id,
      content: sent.content,
      created_at: sent.created_at,
      role,
      sequence: Infinity,
      reference: '',
      evidence: [],
    },
  ];
}

export const isUnsaved = (message: SupportMessage | undefined) =>
  message?.sequence === Infinity;

/** The same key before and after saving, so a sent message appears only once. */
export function messageKey(message: SupportMessage) {
  return `${message.role}-${message.request_id}`;
}

const FACES: Record<SupportMessage['role'], IconName> = {
  customer: 'person',
  assistant: 'assistant',
  staff: 'staff',
};

/** One picture for each kind of writer, the same for customers and staff. */
export function ChatAvatar({ role }: { role: SupportMessage['role'] }) {
  return (
    <span className={`chat-avatar ${role}`} aria-hidden="true">
      <Icon name={FACES[role]} />
    </span>
  );
}

export function ChatMessage({
  message,
  author,
  dayLabel,
  arriving = false,
  children,
}: {
  message: SupportMessage;
  author: string;
  dayLabel: string | null;
  arriving?: boolean;
  children?: ReactNode;
}) {
  // Taken away afterwards: a page that is hidden and shown again would replay it.
  const [entering, setEntering] = useState(arriving);
  return (
    <li
      className={`chat-row ${message.role}${entering ? ' arriving' : ''}`}
      onAnimationEnd={() => setEntering(false)}
    >
      {dayLabel && (
        <p className="chat-day">
          <span>{dayLabel}</span>
        </p>
      )}
      <div className="chat-bubble-line">
        <ChatAvatar role={message.role} />
        <div className={`support-message ${message.role}`}>
          <div className="support-message-meta">
            <strong>{author}</strong>
            <time dateTime={message.created_at}>
              {message.created_at
                ? new Date(message.created_at).toLocaleTimeString(undefined, {
                    hour: 'numeric',
                    minute: '2-digit',
                  })
                : ''}
            </time>
          </div>
          <p className="support-message-content">{message.content}</p>
          {children}
        </div>
      </div>
    </li>
  );
}
