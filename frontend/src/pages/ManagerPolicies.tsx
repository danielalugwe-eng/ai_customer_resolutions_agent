import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { ApiError, api, errorMessage } from '../api';
import { Attention, ErrorState, Notice } from '../components';
import { useShop } from '../shop';

type VersionState = 'draft' | 'scheduled' | 'in_force' | 'ended' | 'withdrawn';

interface PolicyVersion {
  id: string;
  version: string;
  state: VersionState;
  content: string;
  starts_at: string | null;
  ends_at: string | null;
  drafted_by: string | null;
  approved_by: string | null;
  can_approve: boolean;
  can_withdraw: boolean;
}

interface PolicyList {
  fixed_rules: string[];
  policies: { key: string; versions: PolicyVersion[] }[];
}

type Send = (path: string, body: unknown, done: string) => Promise<boolean>;

const TITLES: Record<string, string> = {
  returns: 'Returns',
  refunds: 'Refunds',
  exchange: 'Exchanges',
  cancellation: 'Cancellations',
  shipping: 'Shipping',
  damaged_items: 'Damaged items',
};
const STATES: Record<VersionState, string> = {
  draft: 'Draft, waiting for a different Manager',
  scheduled: 'Approved, starts later',
  in_force: 'In force now',
  ended: 'Ended',
  withdrawn: 'Withdrawn',
};

const at = (value: string) =>
  new Date(value).toLocaleString('en-US', {
    dateStyle: 'medium',
    timeStyle: 'short',
  });

function ApproveForm({
  title,
  version,
  pending,
  send,
}: {
  title: string;
  version: PolicyVersion;
  pending: boolean;
  send: Send;
}) {
  const [start, setStart] = useState('');

  function approve(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    send(
      `/${version.id}/approve`,
      { starts_at: start ? new Date(start).toISOString() : null },
      `The new rules for ${title.toLowerCase()} are approved.`,
    );
  }

  return (
    <form onSubmit={approve} aria-label={`Approve ${title} ${version.version}`}>
      <label>
        Start time on your clock (leave empty to start now){' '}
        <input
          type="datetime-local"
          value={start}
          onChange={(event) => setStart(event.target.value)}
        />
      </label>{' '}
      <button className="button" disabled={pending}>
        Approve {title} {version.version}
      </button>
    </form>
  );
}

function PolicyRules({
  policyKey,
  versions,
  pending,
  send,
}: {
  policyKey: string;
  versions: PolicyVersion[];
  pending: boolean;
  send: Send;
}) {
  const [text, setText] = useState('');
  const box = useRef<HTMLTextAreaElement>(null);
  const title = TITLES[policyKey] ?? policyKey;
  const current = versions.find((row) => row.state === 'in_force');
  // Only a draft from this desk waits here, and only such a draft blocks a new one.
  const drafting = versions.some((row) => row.can_withdraw);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const saved = await send(
      '',
      { policy_key: policyKey, content: text.trim() },
      'The draft is saved. A different Manager must approve it.',
    );
    if (saved) setText('');
  }

  return (
    <details>
      <summary>
        {title}: {current ? `${current.version} in force` : 'no rules in force'}
        {drafting && ', a draft is waiting'}
      </summary>
      <ul>
        {versions.map((row) => (
          <li key={row.id}>
            <p>
              <strong>{row.version}</strong> ·{' '}
              {row.state === 'draft' && !row.can_withdraw
                ? 'Draft, not from this desk'
                : STATES[row.state]}
              {row.starts_at && ` · from ${at(row.starts_at)}`}
              {row.ends_at && ` until ${at(row.ends_at)}`}
            </p>
            <p style={{ whiteSpace: 'pre-wrap' }}>{row.content}</p>
            <p className="small muted">
              {row.drafted_by
                ? `Written by ${row.drafted_by}.`
                : 'Not written at this desk.'}
              {row.approved_by && ` Approved by ${row.approved_by}.`}
            </p>
            {row.can_approve && (
              <ApproveForm
                title={title}
                version={row}
                pending={pending}
                send={send}
              />
            )}
            {row.can_withdraw && (
              <button
                className="button secondary"
                disabled={pending}
                onClick={() =>
                  send(`/${row.id}/withdraw`, {}, 'The draft is withdrawn.')
                }
              >
                Withdraw {title} {row.version}
              </button>
            )}
            {row.state !== 'draft' && (
              <button
                className="quiet-button"
                disabled={pending || drafting}
                onClick={() => {
                  setText(row.content);
                  box.current?.focus();
                }}
              >
                Use the text of {title} {row.version} again
              </button>
            )}
          </li>
        ))}
      </ul>
      {!drafting && (
        <form onSubmit={save} aria-label={`New rules for ${title}`}>
          <label>
            New text for {title} (20 to 2,000 characters)
            <textarea
              ref={box}
              value={text}
              onChange={(event) => setText(event.target.value)}
              minLength={20}
              maxLength={2000}
              rows={4}
              required
            />
          </label>
          <button className="button secondary" disabled={pending}>
            Save draft for {title}
          </button>
        </form>
      )}
    </details>
  );
}

export function ManagerPolicies({
  csrfToken,
  onSessionEnded,
}: {
  csrfToken: string;
  onSessionEnded: () => void;
}) {
  const { base } = useShop();
  const [list, setList] = useState<PolicyList | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [pending, setPending] = useState(false);
  const live = useRef(true);
  const path = `${base}/staff/manager/policies`;

  function failed(reason: unknown) {
    if (!live.current) return;
    if (reason instanceof ApiError && reason.status === 401) onSessionEnded();
    else setError(errorMessage(reason));
  }

  async function load() {
    const found = await api<PolicyList>(path);
    if (live.current) setList(found);
  }

  useEffect(() => {
    // An answer for a person who has signed out must not reach the next one.
    live.current = true;
    load().catch(failed);
    return () => {
      live.current = false;
    };
    // load() and failed() only use the path, refs and stable callbacks.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path]);

  const send: Send = async (end, body, done) => {
    setPending(true);
    setError('');
    setNotice('');
    try {
      const found = await api<PolicyList>(path + end, {
        method: 'POST',
        headers: { 'X-CSRF-Token': csrfToken },
        body: JSON.stringify(body),
      });
      if (live.current) {
        setList(found);
        setNotice(done);
      }
      return true;
    } catch (reason) {
      failed(reason);
      // Another Manager may have acted first, so the list may be out of date.
      if (reason instanceof ApiError && reason.status === 409)
        await load().catch(failed);
      return false;
    } finally {
      if (live.current) setPending(false);
    }
  };

  return (
    <>
      <h3>Shop rules</h3>
      <p className="small muted">
        The assistant quotes these texts to customers. One Manager writes a new
        text and a different Manager approves it. Old texts are kept.
      </p>
      {/* The button that was pressed is gone, so the keyboard position moves here. */}
      {notice && (
        <Attention>
          <Notice tone="success">{notice}</Notice>
        </Attention>
      )}
      {error && <ErrorState message={error} />}
      {!list ? (
        !error && <p>Loading shop rules…</p>
      ) : (
        <>
          <p>
            The program checks these itself. Changing a text does not change
            them, so a text must agree with them:
          </p>
          <ul>
            {list.fixed_rules.map((rule) => (
              <li key={rule}>{rule}</li>
            ))}
          </ul>
          {list.policies.map((policy) => (
            <PolicyRules
              key={policy.key}
              policyKey={policy.key}
              versions={policy.versions}
              pending={pending}
              send={send}
            />
          ))}
        </>
      )}
    </>
  );
}
