import { useEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { api, errorMessage } from '../api';
import {
  EmptyState,
  ErrorState,
  LoadingState,
  Notice,
  PageHeading,
} from '../components';
import { useShop } from '../shop';

interface Message {
  id: string;
  subject: string;
  body: string;
  order_id: string | null;
  created_at: string;
  read: boolean;
}

interface MessageList {
  has_more: boolean;
  messages: Message[];
}

export function MessagesPage() {
  const { base, slug, user, mutate, setUnread } = useShop();
  // Pressing the bell again opens this page at a new location key, which loads the list again.
  const { key } = useLocation();
  const customerId = user?.id ?? null;
  const customerRef = useRef(customerId);
  useEffect(() => {
    customerRef.current = customerId;
  }, [customerId]);
  const [list, setList] = useState<MessageList | null>(null);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    let active = true;
    const who = customerId;
    setError('');
    api<MessageList>(`${base}/messages`)
      .then(async (found) => {
        if (!active) return;
        setList(found);
        const ids = found.messages.filter((m) => !m.read).map((m) => m.id);
        // The page keeps saying "New" for this visit; only the bell changes.
        // The answer still counts after leaving the page, but not for another customer.
        const left =
          ids.length === 0
            ? await api<{ unread: number }>(`${base}/messages/unread`)
            : await mutate<{ unread: number }>('/messages/read', 'POST', {
                ids,
              });
        if (customerRef.current === who) setUnread(left.unread);
      })
      .catch((reason: unknown) => {
        if (active) setError(errorMessage(reason));
      });
    return () => {
      active = false;
    };
    // `mutate` changes with every session answer. That must not load the page again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [base, retry, key]);

  const tryAgain = () => setRetry((value) => value + 1);

  return (
    <section className="container section-space">
      <PageHeading eyebrow="From the shop to you" title="Your messages.">
        <p>
          News about your orders, refunds and questions. Messages disappear
          after 90 days.
        </p>
      </PageHeading>
      {error && <ErrorState message={error} retry={tryAgain} />}
      {!list ? (
        !error && <LoadingState label="Finding your messages…" />
      ) : list.messages.length === 0 ? (
        <EmptyState title="No messages yet." icon="bell">
          <p>
            You get one when an order moves, when a person answers your
            question, or when a refund is decided or paid.
          </p>
        </EmptyState>
      ) : (
        <>
          {list.has_more && (
            <Notice>
              Only the newest {list.messages.length} messages are shown.
            </Notice>
          )}
          <ul className="message-list">
            {list.messages.map((message) => (
              <li key={message.id}>
                <h2>
                  {message.subject}{' '}
                  {!message.read && (
                    <span className="case-badge mine">New</span>
                  )}
                </h2>
                <p>{message.body}</p>
                <p className="small muted">
                  {new Date(message.created_at).toLocaleString('en-US', {
                    dateStyle: 'medium',
                    timeStyle: 'short',
                  })}
                </p>
                <Link
                  className="text-link"
                  to={
                    message.order_id
                      ? `/${slug}/orders/${message.order_id}`
                      : `/${slug}/support`
                  }
                >
                  {message.order_id ? 'View the order →' : 'Open Support →'}
                </Link>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
