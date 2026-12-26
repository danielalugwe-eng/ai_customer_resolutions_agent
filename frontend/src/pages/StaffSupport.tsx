import { useCallback, useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { ApiError, api, errorMessage } from '../api';
import {
  ChatLog,
  ChatMessage,
  isUnsaved,
  messageKey,
  newDay,
  useArrivals,
  withUnsaved,
} from '../chat';
import {
  Attention,
  ErrorState,
  humanize,
  LoadingState,
  Notice,
  PageHeading,
  Skeleton,
} from '../components';
import { Avatar, Icon } from '../icons';
import type { IconName } from '../icons';
import { useShop } from '../shop';
import type { SupportHandling, SupportMessage } from '../types';
import { StaffOutbox } from './StaffOutbox';
import { StaffManager } from './StaffManager';
import { StaffRefunds } from './StaffRefunds';

interface StaffSession {
  user: { id: string; display_name: string } | null;
  csrf_token: string;
}

interface StaffCaseSummary {
  conversation_id: string;
  reference: string;
  subject: string;
  status: string;
  created_at: string;
  assigned_to_me: boolean;
  needs_takeover: boolean;
  // Only a Manager is sent the cases of colleagues who still work here.
  with_colleague?: boolean;
  waiting_since?: string | null;
  reason: string;
  handling?: SupportHandling;
}

interface StaffCase extends Omit<
  StaffCaseSummary,
  | 'assigned_to_me'
  | 'needs_takeover'
  | 'with_colleague'
  | 'waiting_since'
  | 'reason'
> {
  id: string;
  updated_at: string;
  messages: SupportMessage[];
  private_notes: Array<{ id: string; content: string; created_at: string }>;
  history_limit: number;
  has_older_messages: boolean;
  older_before_sequence: number | null;
  execution_mode: string;
  case_reference: string;
}

type CaseMessageKind = 'notes' | 'replies' | 'questions';
// A reply and a question share one box, so they share one attempt: after a lost answer, the other
// button cannot send the same words to the customer twice.
type CaseMessageAttempts = Record<
  'notes' | 'customer',
  { content: string; id: string } | null
>;

// Why the system asked for a person, in words for staff.
const REASONS: Record<string, string> = {
  customer_requested_human: 'Asked for a person',
  sensitive_or_unsafe_request: 'Refused request',
  refund_review_required: 'Refund question',
  return_review_required: 'Return question',
  payment_review_required: 'Payment question',
  wrong_size_review: 'Wrong size',
  model_unavailable: 'Message not understood',
  policy_conflict: 'Policy problem',
  policy_integrity: 'Policy problem',
  policy_unavailable: 'Policy problem',
  unsafe_policy_source: 'Policy problem',
};
const reasonLabel = (reason: string) => REASONS[reason] ?? 'Other reason';

const SESSION_ENDED =
  'Your staff session has ended. Sign in again to continue.';
const CASE_GONE =
  'This case is no longer available to you. Anything you were writing for it was not sent.';

const HANDLING: Record<SupportHandling, string> = {
  assistant: 'The assistant answers new messages in this chat.',
  person: 'You answer this chat. The assistant stays quiet.',
  waiting_for_customer:
    'Waiting for the customer to answer. The assistant stays quiet.',
};

const SENT_NOT_SHOWN: Record<CaseMessageKind, string> = {
  questions:
    'Your question was sent, but this page could not be refreshed. Do not send it again. Open the case again to see it.',
  replies:
    'Your reply was sent, but this page could not be refreshed. Do not send it again. Open the case again to see it.',
  notes:
    'Your note was saved, but this page could not be refreshed. Do not save it again. Open the case again to see it.',
};

// The parts of the desk, by the id of their headings.
const SECTIONS: { heading: string; icon: IconName; label: string }[] = [
  { heading: 'staff-cases-heading', icon: 'chat', label: 'Go to cases' },
  { heading: 'staff-refunds-heading', icon: 'refund', label: 'Go to refunds' },
  { heading: 'staff-outbox-heading', icon: 'mail', label: 'Go to emails' },
  {
    heading: 'staff-manager-heading',
    icon: 'settings',
    label: 'Go to control room',
  },
];

// How often a desk on screen confirms who is signed in, and how soon it tries
// again after a failed check. Checking does not extend the staff session.
const CHECK_MS = 60_000;
const RETRY_MS = 5_000;
const ANSWER_MS = 10_000;
// Owner decision, 2026-12-15: an open case stays visible for at most two minutes
// after the last successful check. The age is looked at every second.
const COVER_MS = 119_000;

// Two clocks, because each can miss time: someone can set the computer's clock
// back, and the browser's own clock may stop while the computer sleeps.
const readClocks = () => ({ wall: Date.now(), steady: performance.now() });

function ageOf(then: ReturnType<typeof readClocks>) {
  const now = readClocks();
  return Math.max(now.wall - then.wall, now.steady - then.steady);
}

function holder(item: StaffCaseSummary) {
  if (item.assigned_to_me) return 'mine';
  return item.with_colleague ? 'colleague' : 'waiting';
}

function sessionEnded(reason: unknown) {
  return reason instanceof ApiError && reason.status === 401;
}

function caseGone(reason: unknown) {
  return (
    reason instanceof ApiError &&
    (reason.status === 404 || reason.code === 'STAFF_ACCESS_DENIED')
  );
}

// The server sends the oldest cases first, a page at a time. Every page is read, so
// the newest request for a person is never missing from the list or the search.
async function fetchCases(base: string) {
  const found = new Map<string, StaffCaseSummary>();
  let offset = 0;
  let more = true;
  while (more) {
    const page = await api<{ cases: StaffCaseSummary[]; has_more: boolean }>(
      `${base}/staff/cases?offset=${offset}`,
    );
    // A case may move between pages while they are read, so it can arrive twice.
    for (const item of page.cases) found.set(item.conversation_id, item);
    offset += page.cases.length;
    more = page.has_more && page.cases.length > 0;
  }
  return [...found.values()];
}

// `from` names the form whose message failed, so the problem appears beside it.
interface DeskProblem {
  message: string;
  from?: CaseMessageKind;
}

function StaffCaseForms({
  notes,
  pending,
  sendingReply,
  problem,
  onSend,
}: {
  notes: StaffCase['private_notes'];
  pending: boolean;
  sendingReply: boolean;
  problem: DeskProblem | null;
  onSend: (
    kind: CaseMessageKind,
    content: string,
    attempts: CaseMessageAttempts,
    onSent: () => void,
  ) => void;
}) {
  const [note, setNote] = useState('');
  const [reply, setReply] = useState('');
  const pendingActions = useRef<CaseMessageAttempts>({
    notes: null,
    customer: null,
  });
  const sentFrom = useRef<HTMLFormElement | null>(null);

  // Switching the button off while sending drops the keyboard position.
  useEffect(() => {
    const form = sentFrom.current;
    if (pending || !form) return;
    sentFrom.current = null;
    // Someone who has moved on to another box stays there.
    if (
      document.activeElement === document.body ||
      (document.activeElement instanceof HTMLButtonElement &&
        form.contains(document.activeElement))
    )
      form.querySelector('textarea')?.focus();
  }, [pending]);

  function submitCaseMessage(
    event: FormEvent<HTMLFormElement>,
    kind: CaseMessageKind,
    content: string,
  ) {
    event.preventDefault();
    sentFrom.current = event.currentTarget;
    onSend(kind, content, pendingActions.current, () => {
      if (kind === 'notes') setNote('');
      else setReply('');
    });
  }

  return (
    <>
      <form
        className="staff-composer reply"
        onSubmit={(event) => {
          const button = (event.nativeEvent as SubmitEvent)
            .submitter as HTMLButtonElement | null;
          submitCaseMessage(
            event,
            button?.value === 'questions' ? 'questions' : 'replies',
            reply,
          );
        }}
      >
        <p className="staff-composer-tag">The customer will see this</p>
        <label>
          Reply to customer
          <textarea
            value={sendingReply ? '' : reply}
            onChange={(event) => setReply(event.target.value)}
            maxLength={2000}
            readOnly={pending}
            required
          />
        </label>
        {(problem?.from === 'replies' || problem?.from === 'questions') && (
          <Attention>
            <ErrorState message={problem.message} />
          </Attention>
        )}
        <div className="button-row">
          <button className="button" value="replies" disabled={pending}>
            Send verified staff reply
          </button>
          <button
            className="button secondary"
            value="questions"
            disabled={pending}
          >
            Send and wait for an answer
          </button>
        </div>
      </form>
      <section className="staff-notes" aria-label="Private staff notes">
        <h3>Private notes</h3>
        <p className="small muted">
          Only staff assigned to this case can read these. The customer never
          sees them.
        </p>
        {notes.length > 0 && (
          <ul className="staff-note-list">
            {notes.map((item) => (
              <li key={item.id}>
                <p>{item.content}</p>
                {item.created_at && (
                  <time dateTime={item.created_at} className="small muted">
                    {new Date(item.created_at).toLocaleString()}
                  </time>
                )}
              </li>
            ))}
          </ul>
        )}
        <form
          className="staff-composer note"
          onSubmit={(event) => submitCaseMessage(event, 'notes', note)}
        >
          <label>
            Note visible only to assigned staff
            <textarea
              value={note}
              onChange={(event) => setNote(event.target.value)}
              maxLength={2000}
              readOnly={pending}
              required
            />
          </label>
          {problem?.from === 'notes' && (
            <Attention>
              <ErrorState message={problem.message} />
            </Attention>
          )}
          <button className="button secondary" disabled={pending}>
            Save private note
          </button>
        </form>
      </section>
    </>
  );
}

function StaffDesk({
  csrfToken,
  sameAccount,
  onSignedOut,
  onSessionEnded,
}: {
  csrfToken: string;
  sameAccount: () => Promise<boolean>;
  onSignedOut: () => void;
  onSessionEnded: () => void;
}) {
  const { base } = useShop();
  const [cases, setCases] = useState<StaffCaseSummary[] | null>(null);
  const [active, setActive] = useState<StaffCase | null>(null);
  const [sendingReply, setSendingReply] = useState<{
    case_id: string;
    request_id: string;
    content: string;
    created_at: string;
  } | null>(null);
  const [opening, setOpening] = useState(false);
  const [problem, setProblem] = useState<DeskProblem | null>(null);
  const [listError, setListError] = useState('');
  const [pending, setPending] = useState(false);
  const [filter, setFilter] = useState('');
  const [who, setWho] = useState('');
  const [why, setWhy] = useState('');
  const [newestFirst, setNewestFirst] = useState(false);
  const latestLoad = useRef(0);
  const latestList = useRef(0);
  const live = useRef(true);
  const caseHeading = useRef<HTMLHeadingElement>(null);

  // Requests started by a desk that has been removed (sign-out, another
  // account, another shop) must not act on whoever is signed in now.
  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
    };
  }, []);

  useEffect(() => {
    caseHeading.current?.focus();
  }, [active?.id]);

  function fail(
    reason: unknown,
    caseId?: string,
    from?: CaseMessageKind,
    message = errorMessage(reason),
  ) {
    if (!live.current) return;
    if (sessionEnded(reason)) {
      onSessionEnded();
      return;
    }
    if (caseId && caseGone(reason)) {
      latestLoad.current += 1;
      setOpening(false);
      setActive((current) => (current?.id === caseId ? null : current));
      setProblem({ message: CASE_GONE });
      loadCases().catch((next: unknown) => fail(next));
      return;
    }
    setProblem({ message, from });
  }

  function failList(reason: unknown) {
    if (!live.current || sessionEnded(reason)) fail(reason);
    else setListError(errorMessage(reason));
  }

  async function request<T>(path: string, method: string, body?: unknown) {
    return api<T>(`${base}/staff${path}`, {
      method,
      headers: { 'X-CSRF-Token': csrfToken },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  }

  async function loadCases() {
    const load = ++latestList.current;
    const found = await fetchCases(base);
    if ((await sameAccount()) && live.current && load === latestList.current)
      setCases(found);
  }

  async function loadCase(
    identifier: string,
    failed = (reason: unknown) => fail(reason, identifier),
  ) {
    // Responses can arrive out of order. Only the newest load may change the screen.
    const load = ++latestLoad.current;
    setOpening(true);
    try {
      const result = await api<StaffCase>(`${base}/staff/cases/${identifier}`);
      // While the account is in doubt, this answer may belong to someone else.
      if ((await sameAccount()) && load === latestLoad.current) {
        setActive(result);
        return true;
      }
    } catch (reason) {
      if (load === latestLoad.current || sessionEnded(reason)) failed(reason);
    } finally {
      if (load === latestLoad.current) setOpening(false);
    }
    return false;
  }

  async function openCase(identifier: string) {
    setProblem(null);
    setActive((current) => (current?.id === identifier ? current : null));
    return loadCase(identifier);
  }

  async function openAssigned(identifier: string) {
    // The list may be older than the case that is now shown.
    if (await openCase(identifier))
      loadCases().catch((reason: unknown) => fail(reason));
  }

  useEffect(() => {
    const load = ++latestList.current;
    fetchCases(base)
      .then((found) => {
        if (live.current && load === latestList.current) setCases(found);
      })
      .catch(failList);
    // failList() only reads refs and stable callbacks; this runs once per desk.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [base]);

  async function claim(identifier: string) {
    setPending(true);
    setProblem(null);
    try {
      await request(`/cases/${identifier}/claim`, 'POST');
      await Promise.all([openCase(identifier), loadCases()]);
    } catch (reason) {
      fail(reason);
      // A colleague may have claimed or closed it first, so the list is out of date.
      if (reason instanceof ApiError && reason.status === 409)
        loadCases().catch((next: unknown) => fail(next));
    } finally {
      setPending(false);
    }
  }

  async function sendCaseMessage(
    caseId: string,
    kind: CaseMessageKind,
    content: string,
    attempts: CaseMessageAttempts,
    onSent: () => void,
  ) {
    setPending(true);
    setProblem(null);
    try {
      const box = kind === 'notes' ? 'notes' : 'customer';
      const previous = attempts[box];
      const requestId =
        previous?.content === content ? previous.id : crypto.randomUUID();
      attempts[box] = { content, id: requestId };
      if (kind !== 'notes')
        setSendingReply({
          case_id: caseId,
          request_id: requestId,
          content,
          created_at: new Date().toISOString(),
        });
      await request(`/cases/${caseId}/${kind}`, 'POST', {
        content,
        request_id: requestId,
      });
      attempts[box] = null;
      onSent();
    } catch (reason) {
      fail(reason, caseId, kind);
      setSendingReply(null);
      setPending(false);
      return;
    }
    const refreshFailed = (reason: unknown) =>
      fail(reason, caseId, kind, SENT_NOT_SHOWN[kind]);
    try {
      await Promise.all([loadCase(caseId, refreshFailed), loadCases()]);
    } catch (reason) {
      refreshFailed(reason);
    } finally {
      setSendingReply(null);
      setPending(false);
    }
  }

  async function handBack(caseId: string) {
    setPending(true);
    setProblem(null);
    try {
      await request(`/cases/${caseId}/hand-back`, 'POST');
      await Promise.all([loadCase(caseId), loadCases()]);
      // The button is gone, so the keyboard position moves to the case.
      caseHeading.current?.focus();
    } catch (reason) {
      fail(reason, caseId);
      // The customer may have written since this page was loaded.
      if (reason instanceof ApiError && reason.status === 409)
        await loadCase(caseId);
    } finally {
      setPending(false);
    }
  }

  async function signOut() {
    setPending(true);
    setProblem(null);
    try {
      await request('/auth/logout', 'POST');
      onSignedOut();
    } catch (reason) {
      fail(reason);
    } finally {
      setPending(false);
    }
  }

  const arrived = useArrivals(active);
  const messages = withUnsaved(
    active?.messages ?? [],
    'staff',
    sendingReply?.case_id === active?.id ? sendingReply : null,
  );
  const unsaved = isUnsaved(messages.at(-1));

  const query = filter.trim().toLowerCase();
  const all = cases ?? [];
  const mine = all.filter((item) => item.assigned_to_me).length;
  const colleagues = all.filter((item) => item.with_colleague).length;
  const reasonCounts = new Map<string, number>();
  for (const item of all) {
    const label = reasonLabel(item.reason);
    reasonCounts.set(label, (reasonCounts.get(label) ?? 0) + 1);
  }
  // The last case with the chosen reason may be gone after a refresh.
  const chosenReason = reasonCounts.has(why) ? why : '';
  const shown = all.filter(
    (item) =>
      (!query ||
        item.subject.toLowerCase().includes(query) ||
        item.reference.toLowerCase().includes(query)) &&
      (!who || who === holder(item)) &&
      (!chosenReason || reasonLabel(item.reason) === chosenReason),
  );
  // The server sends the oldest first.
  if (newestFirst) shown.reverse();

  return (
    <>
      {problem && !problem.from && (
        <Attention>
          <ErrorState message={problem.message} />
        </Attention>
      )}
      <button
        className="quiet-button staff-sign-out"
        disabled={pending}
        onClick={signOut}
      >
        Sign out of staff desk
      </button>
      <div className="staff-workspace">
        <aside className="staff-inbox" aria-label="Support cases">
          <div className="staff-inbox-heading">
            <h2 id="staff-cases-heading">Cases</h2>
            {cases && <span className="count-badge">{cases.length}</span>}
          </div>
          {cases && cases.length > 0 && (
            <div className="staff-filter">
              <label>
                Find a case
                <input
                  type="search"
                  value={filter}
                  onChange={(event) => setFilter(event.target.value)}
                  placeholder="Subject or reference"
                />
              </label>
              <label>
                Show
                <select
                  value={who}
                  onChange={(event) => setWho(event.target.value)}
                >
                  <option value="">All cases ({all.length})</option>
                  <option value="mine">Assigned to you ({mine})</option>
                  <option value="waiting">
                    Waiting to be claimed ({all.length - mine - colleagues})
                  </option>
                  {colleagues > 0 && (
                    <option value="colleague">
                      With a colleague ({colleagues})
                    </option>
                  )}
                </select>
              </label>
              <label>
                Reason
                <select
                  value={chosenReason}
                  onChange={(event) => setWhy(event.target.value)}
                >
                  <option value="">All reasons</option>
                  {[...reasonCounts].map(([label, count]) => (
                    <option key={label} value={label}>
                      {label} ({count})
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Order
                <select
                  value={newestFirst ? 'newest' : 'oldest'}
                  onChange={(event) =>
                    setNewestFirst(event.target.value === 'newest')
                  }
                >
                  <option value="oldest">Oldest first</option>
                  <option value="newest">Newest first</option>
                </select>
              </label>
            </div>
          )}
          {cases === null ? (
            listError ? (
              <ErrorState
                message={listError}
                retry={() => {
                  setListError('');
                  loadCases().catch(failList);
                }}
              />
            ) : (
              <Skeleton shape="cases" rows={4} label="Finding cases…" />
            )
          ) : cases.length === 0 ? (
            <p>No cases are available for this shop.</p>
          ) : shown.length === 0 ? (
            <>
              <p>
                {query
                  ? `No cases match “${filter.trim()}”.`
                  : 'No cases match these filters.'}
              </p>
              <button
                type="button"
                className="quiet-button"
                onClick={() => {
                  setFilter('');
                  setWho('');
                  setWhy('');
                }}
              >
                Show all cases
              </button>
            </>
          ) : (
            <ul className="staff-case-list">
              {shown.map((item) => {
                const selected = active?.id === item.conversation_id;
                const subjectId = `case-${item.conversation_id}`;
                const referenceId = `${subjectId}-reference`;
                return (
                  <li key={item.conversation_id}>
                    <article
                      className={`staff-case-card${selected ? ' selected' : ''}`}
                      aria-current={selected ? 'true' : undefined}
                    >
                      <h3 id={subjectId}>{item.subject}</h3>
                      <p className="staff-case-meta">
                        <span id={referenceId}>{item.reference}</span>
                        <span
                          className={`case-badge ${item.assigned_to_me ? 'mine' : 'waiting'}`}
                        >
                          {item.assigned_to_me
                            ? item.handling === 'waiting_for_customer'
                              ? 'Waiting for the customer'
                              : 'Assigned to you'
                            : item.with_colleague
                              ? 'With a colleague'
                              : item.needs_takeover
                                ? 'Colleague’s account is off'
                                : 'Waiting to be claimed'}
                        </span>
                      </p>
                      <p className="small muted">
                        {reasonLabel(item.reason)} · chat started{' '}
                        <time dateTime={item.created_at}>
                          {new Date(item.created_at).toLocaleString(undefined, {
                            dateStyle: 'medium',
                            timeStyle: 'short',
                          })}
                        </time>
                      </p>
                      {item.waiting_since && (
                        <p className="small">
                          <strong>The customer is waiting for a person.</strong>{' '}
                          Last wrote{' '}
                          <time dateTime={item.waiting_since}>
                            {new Date(item.waiting_since).toLocaleString(
                              undefined,
                              { dateStyle: 'medium', timeStyle: 'short' },
                            )}
                          </time>
                        </p>
                      )}
                      <button
                        className="quiet-button"
                        disabled={pending}
                        aria-describedby={`${subjectId} ${referenceId}`}
                        onClick={() =>
                          item.assigned_to_me
                            ? openAssigned(item.conversation_id)
                            : claim(item.conversation_id)
                        }
                      >
                        {item.assigned_to_me
                          ? 'Open case'
                          : item.needs_takeover
                            ? 'Take over case'
                            : 'Claim case'}
                      </button>
                    </article>
                  </li>
                );
              })}
            </ul>
          )}
        </aside>
        <section className="staff-case" aria-labelledby="staff-case-heading">
          {active ? (
            <>
              <div className="staff-case-heading">
                <h2 id="staff-case-heading" ref={caseHeading} tabIndex={-1}>
                  <span className="case-reference">
                    {active.case_reference}:
                  </span>{' '}
                  {active.subject}
                </h2>
                <span className="case-badge">{humanize(active.status)}</span>
              </div>
              {active.handling && (
                <div className="case-handling">
                  <p className="small muted" role="status">
                    {HANDLING[active.handling]}
                  </p>
                  {active.handling !== 'assistant' && (
                    <button
                      className="button secondary"
                      disabled={pending}
                      onClick={() => handBack(active.id)}
                    >
                      Hand back to the assistant
                    </button>
                  )}
                </div>
              )}
              {active.has_older_messages && (
                <Notice>
                  Only the latest {active.history_limit} messages are here.
                  Older messages are not shown.
                </Notice>
              )}
              <ChatLog
                label="Customer conversation"
                latest={messages.at(-1)?.id}
                own={unsaved}
              >
                <ol className="support-messages">
                  {messages.map((message, index) => (
                    <ChatMessage
                      key={messageKey(message)}
                      message={message}
                      arriving={arrived(message)}
                      dayLabel={newDay(messages, index)}
                      author={
                        message.role === 'customer'
                          ? 'Customer'
                          : message.role === 'staff'
                            ? isUnsaved(message)
                              ? 'Your reply'
                              : 'Verified staff reply'
                            : 'Automated assistant'
                      }
                    >
                      {isUnsaved(message) && (
                        <small className="muted">Sending…</small>
                      )}
                    </ChatMessage>
                  ))}
                </ol>
              </ChatLog>
              {/* A new key discards unsent text, so it cannot reach another customer. */}
              <StaffCaseForms
                key={active.id}
                notes={active.private_notes}
                pending={pending}
                sendingReply={unsaved}
                problem={problem}
                onSend={(...message) => sendCaseMessage(active.id, ...message)}
              />
              <Notice>
                Sending a staff reply records a real staff-authored message in
                this synthetic test environment. It does not approve returns,
                refunds or other financial actions.
              </Notice>
            </>
          ) : opening ? (
            <Skeleton shape="messages" rows={4} label="Opening the case…" />
          ) : (
            <div className="staff-case-empty">
              <h2 id="staff-case-heading">No case open</h2>
              <p>Select or claim a case to review it.</p>
            </div>
          )}
        </section>
      </div>
    </>
  );
}

function StaffSupportSession() {
  const { base, slug } = useShop();
  const [session, setSession] = useState<StaffSession | null>(null);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [pending, setPending] = useState(false);
  const latestCheck = useRef(0);
  const accountConfirmed = useRef(true);
  const confirmedAt = useRef({ wall: 0, steady: 0 });
  const [doubt, setDoubt] = useState<'warned' | 'covered' | null>(null);

  async function loadSession() {
    setSession(await api<StaffSession>(`${base}/staff/session`));
  }

  async function retrySession() {
    setError('');
    try {
      await loadSession();
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  function leaveDesk(message: string) {
    // Remove the desk first, so its open case goes even if the next request fails.
    setNotice(message);
    setSession(null);
    setDoubt(null);
    retrySession();
  }

  useEffect(() => {
    let mounted = true;
    api<StaffSession>(`${base}/staff/session`)
      .then((value) => {
        if (mounted) setSession(value);
      })
      .catch((reason: unknown) => {
        if (mounted) setError(errorMessage(reason));
      });
    return () => {
      mounted = false;
    };
  }, [base]);

  // Asks the server who is signed in. Only the newest answer changes the page.
  const checkAccount = useCallback(async () => {
    const check = ++latestCheck.current;
    const asked = readClocks();
    accountConfirmed.current = false;
    const giveUp = new AbortController();
    const limit = window.setTimeout(() => giveUp.abort(), ANSWER_MS);
    let next: StaffSession | null = null;
    try {
      next = await api<StaffSession>(`${base}/staff/session`, {
        signal: giveUp.signal,
      });
    } catch (reason) {
      // 401 is a clear "no": the account may no longer use the desk.
      if (!sessionEnded(reason)) {
        if (check === latestCheck.current)
          setDoubt((current) => current ?? 'warned');
        throw reason;
      }
    } finally {
      window.clearTimeout(limit);
    }
    if (check === latestCheck.current) {
      // A "yes" from before a long sleep says nothing about who is here now.
      if (next?.user && ageOf(asked) >= COVER_MS) {
        setDoubt('covered');
        throw new Error('The account check was answered too late.');
      }
      accountConfirmed.current = true;
      confirmedAt.current = asked;
      setDoubt(null);
      if (!next?.user) setNotice(SESSION_ENDED);
      // The same account keeps its desk: StaffDesk is keyed by the user ID.
      setSession((current) => next ?? (current && { ...current, user: null }));
    }
    return next?.user?.id;
  }, [base]);

  // Another tab may sign in as someone else or sign out, and a session can end
  // while nobody touches the page. Check when this tab regains attention and at
  // intervals. A failed check is not evidence of a change, so unsent work is kept,
  // but nothing new is shown, and the desk is covered if the doubt lasts.
  const shownUser = session?.user?.id;
  useEffect(() => {
    if (!shownUser) return;
    let active = true;
    let timer = 0;
    accountConfirmed.current = true;
    confirmedAt.current = readClocks();
    function coverWhenOld() {
      if (ageOf(confirmedAt.current) >= COVER_MS) setDoubt('covered');
    }
    function schedule(delay: number) {
      window.clearTimeout(timer);
      if (active) timer = window.setTimeout(recheck, delay);
    }
    function recheck() {
      coverWhenOld();
      if (document.visibilityState === 'hidden') return;
      checkAccount().then(
        () => schedule(CHECK_MS),
        () => schedule(RETRY_MS),
      );
    }
    schedule(CHECK_MS);
    const watch = window.setInterval(coverWhenOld, 1_000);
    window.addEventListener('focus', recheck);
    document.addEventListener('visibilitychange', recheck);
    return () => {
      active = false;
      latestCheck.current += 1;
      window.clearTimeout(timer);
      window.clearInterval(watch);
      window.removeEventListener('focus', recheck);
      document.removeEventListener('visibilitychange', recheck);
    };
  }, [checkAccount, shownUser]);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true);
    setError('');
    try {
      const csrf =
        session?.csrf_token ??
        (await api<StaffSession>(`${base}/staff/auth/csrf`)).csrf_token;
      const result = await api<StaffSession>(`${base}/staff/auth/login`, {
        method: 'POST',
        headers: { 'X-CSRF-Token': csrf },
        body: JSON.stringify({ email, password }),
      });
      setEmail('');
      setPassword('');
      setNotice('');
      setSession(result);
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setPending(false);
    }
  }

  if (!session)
    return (
      <div className="container section-space">
        {error ? (
          <ErrorState message={error} retry={retrySession} />
        ) : (
          <LoadingState />
        )}
      </div>
    );

  return (
    <section className="container section-space">
      <PageHeading title="Staff support desk" />
      <p className="muted staff-identity">
        {session.user && <Avatar name={session.user.display_name} />}
        {session.user
          ? `${doubt ? 'Last confirmed as' : 'Signed in as'} ${session.user.display_name}. Cases are limited to this shop and assigned staff.`
          : `Sign in with a ${slug === 'juniper' ? 'Juniper' : 'Harbor'} staff account. Customer accounts cannot enter this desk.`}
      </p>
      {error && <ErrorState message={error} />}
      {!session.user ? (
        <>
          {notice && <Notice>{notice}</Notice>}
          <form
            className="auth-card staff-sign-in"
            onSubmit={signIn}
            aria-label="Staff sign in"
          >
            <label>
              Staff email
              <input
                type="email"
                autoComplete="username"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                required
              />
            </label>
            <label>
              Password
              <input
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                required
                minLength={12}
                maxLength={128}
              />
            </label>
            <button className="button" disabled={pending}>
              {pending ? 'Signing in…' : 'Sign in to staff desk'}
            </button>
          </form>
        </>
      ) : (
        <>
          {doubt && (
            <div className="staff-doubt">
              <Notice>
                {doubt === 'covered'
                  ? 'Cases are hidden until we can confirm who is signed in. We keep trying. Anything you were writing comes back if it is still you.'
                  : 'We cannot confirm that you are still signed in. We keep trying. Your cases will be hidden if this lasts.'}
              </Notice>
            </div>
          )}
          {/* Covered, not removed, so the same person gets unsent text back. */}
          <div hidden={doubt === 'covered'}>
            <nav className="desk-sections" aria-label="Staff desk sections">
              {SECTIONS.map(({ heading, icon, label }) => (
                <a href={`#${heading}`} key={heading}>
                  <Icon name={icon} /> {label}
                </a>
              ))}
            </nav>
            <StaffDesk
              key={session.user.id}
              csrfToken={session.csrf_token}
              sameAccount={async () =>
                accountConfirmed.current || (await checkAccount()) === shownUser
              }
              onSignedOut={() =>
                leaveDesk('You have signed out of the staff desk.')
              }
              onSessionEnded={() => leaveDesk(SESSION_ENDED)}
            />
            <StaffRefunds
              key={`refunds-${session.user.id}`}
              csrfToken={session.csrf_token}
              sameAccount={async () =>
                accountConfirmed.current || (await checkAccount()) === shownUser
              }
              onSessionEnded={() => leaveDesk(SESSION_ENDED)}
            />
            <StaffOutbox
              key={`outbox-${session.user.id}`}
              sameAccount={async () =>
                accountConfirmed.current || (await checkAccount()) === shownUser
              }
              onSessionEnded={() => leaveDesk(SESSION_ENDED)}
            />
            <StaffManager
              key={`manager-${session.user.id}`}
              csrfToken={session.csrf_token}
              sameAccount={async () =>
                accountConfirmed.current || (await checkAccount()) === shownUser
              }
              onSessionEnded={() => leaveDesk(SESSION_ENDED)}
            />
          </div>
        </>
      )}
    </section>
  );
}

export function StaffSupportPage() {
  const { base } = useShop();
  // A different shop gets a fresh page: nothing from the previous shop's desk survives.
  return <StaffSupportSession key={base} />;
}
