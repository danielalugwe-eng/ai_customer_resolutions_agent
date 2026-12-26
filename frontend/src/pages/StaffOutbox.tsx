import { useEffect, useRef, useState } from 'react';
import { ApiError, api, errorMessage } from '../api';
import { ErrorState, Notice, Skeleton } from '../components';
import { useShop } from '../shop';

interface Outbox {
  has_more: boolean;
  emails: {
    id: string;
    to_name: string;
    to_address: string;
    from_name: string;
    subject: string;
    body: string;
    created_at: string;
  }[];
}

export function StaffOutbox({
  sameAccount,
  onSessionEnded,
}: {
  sameAccount: () => Promise<boolean>;
  onSessionEnded: () => void;
}) {
  const { base } = useShop();
  const [open, setOpen] = useState(false);
  const [outbox, setOutbox] = useState<Outbox | null>(null);
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);
  const live = useRef(true);

  // An answer for a person who has signed out must not reach the next one.
  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
    };
  }, []);

  async function load() {
    setOpen(true);
    setPending(true);
    setError('');
    try {
      const found = await api<Outbox>(`${base}/staff/outbox`);
      const same = await sameAccount();
      if (!live.current) return;
      if (same) setOutbox(found);
      else setError('We could not check who is signed in. Try again.');
    } catch (reason) {
      if (!live.current) return;
      if (reason instanceof ApiError && reason.status === 401) onSessionEnded();
      else setError(errorMessage(reason));
    } finally {
      if (live.current) setPending(false);
    }
  }

  return (
    <section className="staff-refunds" aria-labelledby="staff-outbox-heading">
      <h2 id="staff-outbox-heading">Pretend emails</h2>
      <p className="muted">
        What this shop would have emailed to its customers. No email is really
        sent. Part of each address is hidden.
      </p>
      <button className="button secondary" disabled={pending} onClick={load}>
        {open ? 'Refresh emails' : 'Open emails'}
      </button>
      {open &&
        (error ? (
          <ErrorState message={error} />
        ) : !outbox ? (
          <Skeleton shape="cases" rows={3} label="Finding emails…" />
        ) : outbox.emails.length === 0 ? (
          <p>This shop has no pretend emails yet.</p>
        ) : (
          <>
            {outbox.has_more && (
              <Notice>
                Only the newest {outbox.emails.length} emails are shown.
              </Notice>
            )}
            <ul className="message-list">
              {outbox.emails.map((email) => (
                <li key={email.id}>
                  <h3>{email.subject}</h3>
                  <p className="small muted">
                    From {email.from_name} to {email.to_name} (
                    {email.to_address}) ·{' '}
                    {new Date(email.created_at).toLocaleString('en-US', {
                      dateStyle: 'medium',
                      timeStyle: 'short',
                    })}
                  </p>
                  <p>{email.body}</p>
                </li>
              ))}
            </ul>
          </>
        ))}
    </section>
  );
}
