import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { StaffSupportPage } from '../pages/StaffSupport';

const shop = vi.hoisted(() => ({
  base: '/merchants/juniper',
  slug: 'juniper',
}));
vi.mock('../shop', () => ({ useShop: () => shop }));

const NOTE = 'Note visible only to assigned staff';
const REPLY = 'Reply to customer';
const SAVE_NOTE = 'Save private note';
const SEND_REPLY = 'Send verified staff reply';
const ANA = 'case-ana';
const BEN = 'case-ben';
const CARA = 'case-cara';
const subjects: Record<string, string> = {
  [ANA]: 'Ana lamp',
  [BEN]: 'Ben towel',
  [CARA]: 'Cara mouse',
};

interface Sent {
  caseId: string;
  kind: string;
  content: string;
  request_id: string;
}

// A fictional in-memory server that, like the real one, limits each case to
// its assigned staff member. Nothing leaves the test.
let staff: string | null;
let assigned: Record<string, string | null>;
let sent: Sent[];
let saved: Sent[];
let held: Record<string, Promise<void>>;
let failing: Set<string>;
let rejecting: Set<string>;
let disabled: boolean;
let switchedOff: string | null;
let offline: boolean;
let pageSize: number;
let older: boolean;

function answer(key: string, body: Record<string, string>) {
  if (failing.delete(key))
    return Response.json(
      { error: { code: 'temporary', message: `Unavailable: ${key}` } },
      { status: 503 },
    );
  // The real API answers even the session check with 401 for a disabled account.
  if (disabled)
    return Response.json(
      { error: { code: 'AUTH_REQUIRED', message: 'Sign in.' } },
      { status: 401 },
    );
  const [method, path] = key.split(' ');
  if (path === '/auth/login') staff = body.email.split('@')[0];
  if (path === '/session' || path === '/auth/login')
    return Response.json({
      user: staff ? { id: `id-${staff}`, display_name: staff } : null,
      csrf_token: 'fictional-csrf',
    });
  // Like the real API, a missing or ended session gets 401 on every desk request.
  if (!staff || rejecting.delete(key))
    return Response.json(
      { error: { code: 'AUTHENTICATION_REQUIRED', message: 'Sign in.' } },
      { status: 401 },
    );
  if (path === '/auth/logout') {
    staff = null;
    return new Response(null, { status: 204 });
  }
  const summary = (id: string) => ({
    conversation_id: id,
    reference: `REF-${id}`,
    subject: subjects[id],
    status: 'escalated',
    created_at: '2026-12-14T12:00:00Z',
  });
  if (path === '/cases') {
    const open = Object.keys(subjects).filter(
      (id) =>
        !assigned[id] || [staff, switchedOff].includes(assigned[id] as string),
    );
    const offset = Number(body.offset);
    return Response.json({
      cases: open.slice(offset, offset + pageSize).map((id) => ({
        ...summary(id),
        assigned_to_me: assigned[id] === staff,
        needs_takeover: ![null, undefined, staff].includes(assigned[id]),
      })),
      has_more: open.length > offset + pageSize,
    });
  }
  const [, , id, action] = path.split('/');
  if (
    action === 'claim' &&
    assigned[id] &&
    ![staff, switchedOff].includes(assigned[id])
  )
    return Response.json(
      {
        error: {
          code: 'CASE_ALREADY_ASSIGNED',
          message: 'This case is already assigned.',
        },
      },
      { status: 409 },
    );
  if (action === 'claim') assigned[id] = staff;
  if (assigned[id] !== staff)
    return Response.json(
      { error: { code: 'NOT_FOUND', message: 'Support case is unavailable.' } },
      { status: 404 },
    );
  if (method === 'POST' && action !== 'claim')
    saved.push({ ...(body as unknown as Sent), caseId: id, kind: action });
  const stored = (kind: string) =>
    saved
      .filter((item) => item.caseId === id && item.kind === kind)
      .map((item) => ({ id: item.request_id, content: item.content }));
  return Response.json({
    ...summary(id),
    id,
    updated_at: `revision-${saved.length}`,
    case_reference: `REF-${id}`,
    has_older_messages: older,
    messages: [
      { id: `${id}-message`, role: 'customer', content: `Message from ${id}` },
      ...stored('replies').map((item) => ({ ...item, role: 'staff' })),
    ],
    private_notes: [
      { id: `${id}-note`, content: `Private note on ${id}` },
      ...stored('notes'),
    ],
  });
}

async function fakeServer(input: string, init?: RequestInit) {
  const url = new URL(input, 'http://localhost');
  const path = url.pathname.split('/staff')[1];
  const key = `${init?.method ?? 'GET'} ${path}`;
  const body = init?.body
    ? JSON.parse(String(init.body))
    : { offset: url.searchParams.get('offset') ?? '0' };
  const [, , caseId, kind] = path.split('/');
  if (kind === 'notes' || kind === 'replies')
    sent.push({ ...body, caseId, kind });
  if (offline) throw new TypeError('Failed to fetch');
  const response = answer(key, body);
  const delay = held[key];
  delete held[key];
  await Promise.race([
    delay,
    new Promise((_, reject) =>
      init?.signal?.addEventListener('abort', () =>
        reject(new DOMException('Aborted', 'AbortError')),
      ),
    ),
  ]);
  return response;
}

// Delays the next matching response, which the server has already prepared.
function hold(key: string) {
  let release = () => {};
  held[key] = new Promise((resolve) => {
    release = resolve;
  });
  return () =>
    act(async () => {
      release();
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
}

function caseButton(id: string) {
  const card = screen.getByRole('heading', { name: subjects[id] });
  return within(card.closest('article')!).getByRole('button');
}

const openHeading = (id: string) => `REF-${id}: ${subjects[id]}`;
const shownCase = () =>
  screen.queryByRole('heading', { name: /^REF-/ })?.textContent;
const press = (name: string) =>
  userEvent.click(screen.getByRole('button', { name }));

async function openCase(id: string) {
  await userEvent.click(caseButton(id));
  await screen.findByRole('heading', { name: openHeading(id) });
  await waitFor(() => expect(caseButton(id)).toBeEnabled());
}

async function openDesk() {
  render(<StaffSupportPage />);
  await screen.findByRole('heading', { name: subjects[ANA] });
}

async function signIn(name: string) {
  await userEvent.type(
    await screen.findByLabelText('Staff email'),
    `${name}@example.test`,
  );
  await userEvent.type(screen.getByLabelText('Password'), 'fictional-password');
  await press('Sign in to staff desk');
  await screen.findByText(new RegExp(`Signed in as ${name}`));
  await screen.findByRole('heading', { name: subjects[CARA] });
}

beforeEach(() => {
  staff = 'alice';
  assigned = { [ANA]: 'alice', [BEN]: 'alice', [CARA]: null };
  sent = [];
  saved = [];
  held = {};
  failing = new Set();
  rejecting = new Set();
  disabled = false;
  switchedOff = null;
  offline = false;
  pageSize = 100;
  older = false;
  shop.base = '/merchants/juniper';
  vi.stubGlobal('fetch', vi.fn(fakeServer));
});

describe('unsent staff text stays with the case it was written for', () => {
  it.each([
    ['reply', 'opening', REPLY, SEND_REPLY, 'replies', BEN],
    ['reply', 'claiming', REPLY, SEND_REPLY, 'replies', CARA],
    ['private note', 'opening', NOTE, SAVE_NOTE, 'notes', BEN],
    ['private note', 'claiming', NOTE, SAVE_NOTE, 'notes', CARA],
  ])(
    'does not carry a %s over when %s another case',
    async (_text, _action, label, sendButton, kind, nextCase) => {
      await openDesk();
      await openCase(ANA);
      await userEvent.type(screen.getByLabelText(label), 'For Ana only');

      await openCase(nextCase);
      await press(sendButton);
      expect(sent).toEqual([]);
      expect(screen.getByLabelText(label)).toHaveValue('');

      await userEvent.type(screen.getByLabelText(label), 'For the next case');
      await press(sendButton);
      await waitFor(() => expect(screen.getByLabelText(label)).toHaveValue(''));
      expect(sent).toMatchObject([
        { caseId: nextCase, kind, content: 'For the next case' },
      ]);

      await waitFor(() => expect(caseButton(ANA)).toBeEnabled());
      await openCase(ANA);
      expect(screen.getByLabelText(label)).toHaveValue('');
    },
  );

  it('keeps an unsent reply when a note is saved and the case is reopened', async () => {
    await openDesk();
    await openCase(ANA);
    await userEvent.type(screen.getByLabelText(REPLY), 'Unfinished reply');
    await userEvent.type(screen.getByLabelText(NOTE), 'Checked the order');
    await press(SAVE_NOTE);

    expect(await screen.findByText('Checked the order')).toBeInTheDocument();
    expect(screen.getByLabelText(NOTE)).toHaveValue('');
    await waitFor(() => expect(caseButton(ANA)).toBeEnabled());
    await openCase(ANA);
    expect(screen.getByLabelText(REPLY)).toHaveValue('Unfinished reply');
    expect(sent).toMatchObject([
      { caseId: ANA, kind: 'notes', content: 'Checked the order' },
    ]);
  });

  it('keeps a reply that failed to send and retries it with the same request ID', async () => {
    await openDesk();
    await openCase(ANA);
    await userEvent.type(screen.getByLabelText(REPLY), 'Your lamp is fine');
    failing.add(`POST /cases/${ANA}/replies`);
    await press(SEND_REPLY);
    expect(await screen.findByRole('alert')).toHaveTextContent('Unavailable');
    expect(screen.getByLabelText(REPLY)).toHaveValue('Your lamp is fine');

    await press(SEND_REPLY);
    await waitFor(() => expect(screen.getByLabelText(REPLY)).toHaveValue(''));
    expect(sent).toHaveLength(2);
    expect(sent[1]).toEqual(sent[0]);
    expect(sent[0]).toMatchObject({ caseId: ANA, kind: 'replies' });
  });

  it('does not erase text typed while a reply is being sent', async () => {
    await openDesk();
    await openCase(ANA);
    const release = hold(`POST /cases/${ANA}/replies`);
    await userEvent.type(screen.getByLabelText(REPLY), 'First');
    await press(SEND_REPLY);
    await userEvent.type(screen.getByLabelText(REPLY), ' and second');
    // The box is locked, and its text shows in the conversation (Session 018).
    expect(screen.getByLabelText(REPLY)).toHaveAttribute('readonly');
    expect(screen.getByLabelText(REPLY)).toHaveValue('');
    expect(screen.getByText('First')).toBeInTheDocument();

    await release();
    expect(screen.getByLabelText(REPLY)).toHaveValue('');
    await userEvent.type(screen.getByLabelText(REPLY), 'Second');
    expect(screen.getByLabelText(REPLY)).toHaveValue('Second');
  });

  it('keeps a private note out of the customer conversation while saving', async () => {
    await openDesk();
    await openCase(ANA);
    const release = hold(`POST /cases/${ANA}/notes`);
    await userEvent.type(screen.getByLabelText(NOTE), 'Only for staff');
    await press(SAVE_NOTE);
    expect(screen.getByRole('log')).not.toHaveTextContent('Only for staff');
    expect(screen.getByRole('log')).not.toHaveTextContent('Sending');
    await release();
    expect(screen.getByRole('log')).not.toHaveTextContent('Only for staff');
  });

  it('reports an error when the browser cannot create a request ID', async () => {
    vi.stubGlobal('crypto', {});
    await openDesk();
    await openCase(ANA);
    await userEvent.type(screen.getByLabelText(REPLY), 'Hello');
    await press(SEND_REPLY);
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(sent).toEqual([]);
    expect(screen.getByLabelText(REPLY)).toHaveValue('Hello');
  });
});

describe('only the case staff chose last is shown', () => {
  it('ignores a slow response for a case opened earlier', async () => {
    await openDesk();
    const releaseBen = hold(`GET /cases/${BEN}`);
    await userEvent.click(caseButton(BEN));
    await openCase(ANA);
    await userEvent.type(screen.getByLabelText(REPLY), 'For Ana ');

    await releaseBen();
    expect(shownCase()).toBe(openHeading(ANA));
    await userEvent.type(screen.getByLabelText(REPLY), 'only');
    await press(SEND_REPLY);
    await waitFor(() => expect(screen.getByLabelText(REPLY)).toHaveValue(''));
    expect(sent).toMatchObject([{ caseId: ANA, content: 'For Ana only' }]);
  });

  it('ignores a slow response after another case is claimed', async () => {
    await openDesk();
    const releaseAna = hold(`GET /cases/${ANA}`);
    await userEvent.click(caseButton(ANA));
    await openCase(CARA);
    await releaseAna();
    expect(shownCase()).toBe(openHeading(CARA));
  });

  it('ignores a slow failure for a case opened earlier', async () => {
    await openDesk();
    const releaseBen = hold(`GET /cases/${BEN}`);
    failing.add(`GET /cases/${BEN}`);
    await userEvent.click(caseButton(BEN));
    await openCase(ANA);
    await releaseBen();
    expect(shownCase()).toBe(openHeading(ANA));
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('does not let an older copy of a case hide a reply just sent', async () => {
    await openDesk();
    await openCase(ANA);
    const releaseOlder = hold(`GET /cases/${ANA}`);
    await userEvent.click(caseButton(ANA));
    await userEvent.type(screen.getByLabelText(REPLY), 'Just sent');
    await press(SEND_REPLY);
    expect(await screen.findByText('Just sent')).toBeInTheDocument();
    await releaseOlder();
    expect(screen.getByText('Just sent')).toBeInTheDocument();
  });

  it('removes the previous case while the next one is loading', async () => {
    await openDesk();
    await openCase(ANA);
    const releaseBen = hold(`GET /cases/${BEN}`);
    await userEvent.click(caseButton(BEN));
    expect(shownCase()).toBeUndefined();
    expect(screen.queryByLabelText(REPLY)).not.toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('Opening the case');

    await releaseBen();
    expect(shownCase()).toBe(openHeading(BEN));
  });

  it('keeps showing the loading message until the newest case arrives', async () => {
    await openDesk();
    const releaseBen = hold(`GET /cases/${BEN}`);
    const releaseAna = hold(`GET /cases/${ANA}`);
    await userEvent.click(caseButton(BEN));
    await userEvent.click(caseButton(ANA));
    await releaseBen();
    expect(shownCase()).toBeUndefined();
    expect(screen.getByRole('status')).toHaveTextContent('Opening the case');

    await releaseAna();
    expect(shownCase()).toBe(openHeading(ANA));
  });

  it('shows an error and no case when opening fails, then clears the error', async () => {
    await openDesk();
    await openCase(ANA);
    failing.add(`GET /cases/${BEN}`);
    await userEvent.click(caseButton(BEN));
    expect(await screen.findByRole('alert')).toHaveTextContent('Unavailable');
    expect(shownCase()).toBeUndefined();

    await openCase(ANA);
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('keeps the open case and its text when a claim fails', async () => {
    await openDesk();
    await openCase(ANA);
    await userEvent.type(screen.getByLabelText(REPLY), 'For Ana only');
    failing.add(`POST /cases/${CARA}/claim`);
    await userEvent.click(caseButton(CARA));
    expect(await screen.findByRole('alert')).toHaveTextContent('Unavailable');
    expect(shownCase()).toBe(openHeading(ANA));
    expect(screen.getByLabelText(REPLY)).toHaveValue('For Ana only');
  });
});

describe('signing out removes everything the staff member had open', () => {
  it('shows the next staff member no case and no unsent text', async () => {
    await openDesk();
    await openCase(ANA);
    await userEvent.type(screen.getByLabelText(NOTE), 'Alice note');
    await userEvent.type(screen.getByLabelText(REPLY), 'Alice reply');
    await press('Sign out of staff desk');

    await signIn('bob');
    expect(shownCase()).toBeUndefined();
    expect(screen.queryByText(subjects[ANA])).not.toBeInTheDocument();
    await openCase(CARA);
    expect(screen.getByLabelText(NOTE)).toHaveValue('');
    expect(screen.getByLabelText(REPLY)).toHaveValue('');
  });

  it('discards a case that arrives after sign-out', async () => {
    await openDesk();
    const releaseAna = hold(`GET /cases/${ANA}`);
    await userEvent.click(caseButton(ANA));
    await press('Sign out of staff desk');
    await screen.findByLabelText('Staff email');
    await releaseAna();

    await signIn('bob');
    expect(shownCase()).toBeUndefined();
    expect(screen.queryByText(`Private note on ${ANA}`)).toBeNull();
  });

  it('removes the case even when the new session cannot be loaded', async () => {
    await openDesk();
    await openCase(ANA);
    await userEvent.type(screen.getByLabelText(REPLY), 'Alice reply');
    failing.add('GET /session');
    await press('Sign out of staff desk');

    expect(await screen.findByRole('alert')).toHaveTextContent('Unavailable');
    expect(shownCase()).toBeUndefined();
    expect(screen.queryByText(`Private note on ${ANA}`)).toBeNull();
    expect(screen.queryByLabelText(REPLY)).not.toBeInTheDocument();

    await press('Try again');
    expect(await screen.findByLabelText('Staff email')).toBeInTheDocument();
  });

  it('keeps the case open when sign-out itself fails', async () => {
    await openDesk();
    await openCase(ANA);
    failing.add('POST /auth/logout');
    await press('Sign out of staff desk');
    expect(await screen.findByRole('alert')).toHaveTextContent('Unavailable');
    expect(shownCase()).toBe(openHeading(ANA));
  });
});

describe('an ended or changed staff session never leaves the old desk visible', () => {
  it('removes the open case and asks to sign in when the session has expired', async () => {
    await openDesk();
    await openCase(ANA);
    await userEvent.type(screen.getByLabelText(REPLY), 'Alice reply');
    staff = null;
    await press(SEND_REPLY);

    expect(await screen.findByLabelText('Staff email')).toHaveValue('');
    expect(screen.getByText(/staff session has ended/)).toBeInTheDocument();
    expect(shownCase()).toBeUndefined();
    expect(screen.queryByText(`Private note on ${ANA}`)).toBeNull();
    expect(screen.queryByLabelText(REPLY)).not.toBeInTheDocument();
  });

  it('signs out when the session ends while another case is opening', async () => {
    await openDesk();
    await openCase(ANA);
    staff = null;
    await userEvent.click(caseButton(BEN));
    expect(await screen.findByLabelText('Staff email')).toBeInTheDocument();
    expect(screen.queryByText(subjects[ANA])).toBeNull();
  });

  it('replaces the desk when another tab signs in as someone else', async () => {
    await openDesk();
    await openCase(ANA);
    await userEvent.type(screen.getByLabelText(REPLY), 'Alice reply');
    staff = 'bob';
    fireEvent.focus(window);

    expect(await screen.findByText(/Signed in as bob/)).toBeInTheDocument();
    expect(shownCase()).toBeUndefined();
    expect(screen.queryByLabelText(REPLY)).not.toBeInTheDocument();
    expect(screen.queryByText(`Private note on ${ANA}`)).toBeNull();
  });

  it('keeps the work when the focus check confirms the same staff member', async () => {
    await openDesk();
    await openCase(ANA);
    await userEvent.type(screen.getByLabelText(REPLY), 'Alice reply');
    fireEvent.focus(window);
    await waitFor(() =>
      expect(fetch).toHaveBeenLastCalledWith(
        '/api/v1/merchants/juniper/staff/session',
        expect.anything(),
      ),
    );
    expect(shownCase()).toBe(openHeading(ANA));
    expect(screen.getByLabelText(REPLY)).toHaveValue('Alice reply');
  });

  it('keeps the work when the focus check cannot reach the server', async () => {
    await openDesk();
    await openCase(ANA);
    await userEvent.type(screen.getByLabelText(REPLY), 'Alice reply');
    failing.add('GET /session');
    fireEvent.focus(window);
    await waitFor(() => expect(failing.size).toBe(0));
    expect(shownCase()).toBe(openHeading(ANA));
    expect(screen.getByLabelText(REPLY)).toHaveValue('Alice reply');
  });

  it('never shows the next staff member’s case under the previous name after a failed check', async () => {
    await openDesk();
    await openCase(ANA);
    staff = 'bob';
    assigned[BEN] = 'bob';
    failing.add('GET /session');
    fireEvent.focus(window);
    await waitFor(() => expect(failing.size).toBe(0));
    await userEvent.click(caseButton(BEN));

    expect(await screen.findByText(/Signed in as bob/)).toBeInTheDocument();
    expect(shownCase()).toBeUndefined();
    expect(screen.queryByText(`Private note on ${ANA}`)).toBeNull();
  });

  it('opens nothing while the account still cannot be confirmed', async () => {
    await openDesk();
    staff = 'bob';
    assigned[BEN] = 'bob';
    failing.add('GET /session');
    fireEvent.focus(window);
    await waitFor(() => expect(failing.size).toBe(0));
    failing.add('GET /session');
    await userEvent.click(caseButton(BEN));

    expect(await screen.findByRole('alert')).toHaveTextContent('Unavailable');
    expect(shownCase()).toBeUndefined();
    expect(screen.queryByText(`Private note on ${BEN}`)).toBeNull();
  });

  it('does not list the next staff member’s cases while the account cannot be confirmed', async () => {
    await openDesk();
    staff = 'bob';
    failing.add('GET /session');
    fireEvent.focus(window);
    await waitFor(() => expect(failing.size).toBe(0));
    failing.add('GET /session');
    await userEvent.click(caseButton(ANA));

    await waitFor(() => expect(failing.size).toBe(0));
    expect(await screen.findByRole('alert')).toHaveTextContent('Unavailable');
    expect(
      screen.getByRole('heading', { name: subjects[ANA] }),
    ).toBeInTheDocument();
  });

  it.each([
    ['a failed check is retried', 'bob', true, 6_000, /Signed in as bob/],
    ['an idle screen is checked', null, false, 61_000, /session has ended/],
  ])(
    'removes the old desk without any click: %s',
    async (_name, next, failsOnce, wait, shown) => {
      vi.useFakeTimers({ shouldAdvanceTime: true });
      try {
        await openDesk();
        await openCase(ANA);
        staff = next;
        if (failsOnce) {
          failing.add('GET /session');
          fireEvent.focus(window);
          await waitFor(() => expect(failing.size).toBe(0));
        }
        await act(() => vi.advanceTimersByTimeAsync(wait));

        expect(await screen.findByText(shown)).toBeInTheDocument();
        expect(shownCase()).toBeUndefined();
        expect(screen.queryByText(`Private note on ${ANA}`)).toBeNull();
      } finally {
        vi.useRealTimers();
      }
    },
  );

  it('keeps unsent work through regular checks of the same staff member', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      await openDesk();
      await openCase(ANA);
      fireEvent.change(screen.getByLabelText(REPLY), {
        target: { value: 'Alice reply' },
      });
      await act(() => vi.advanceTimersByTimeAsync(130_000));
      expect(shownCase()).toBe(openHeading(ANA));
      expect(screen.getByLabelText(REPLY)).toHaveValue('Alice reply');

      staff = null;
      await act(() => vi.advanceTimersByTimeAsync(61_000));
      expect(await screen.findByText(/session has ended/)).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it('ignores an account check that answers after someone else signed in', async () => {
    await openDesk();
    const releaseCheck = hold('GET /session');
    fireEvent.focus(window);
    await press('Sign out of staff desk');
    await signIn('bob');
    await releaseCheck();
    expect(screen.getByText(/Signed in as bob/)).toBeInTheDocument();
  });

  it('does not let a late rejection from the old desk sign out the next staff member', async () => {
    await openDesk();
    rejecting.add(`GET /cases/${BEN}`);
    const releaseBen = hold(`GET /cases/${BEN}`);
    await userEvent.click(caseButton(BEN));
    await press('Sign out of staff desk');
    await signIn('bob');
    await openCase(CARA);
    await userEvent.type(screen.getByLabelText(REPLY), 'Bob reply');
    // A slow session check, as on a real network: without it, React applies
    // the sign-out and the fresh session together and the desk never vanishes.
    hold('GET /session');
    await releaseBen();
    expect(screen.getByText(/Signed in as bob/)).toBeInTheDocument();
    expect(shownCase()).toBe(openHeading(CARA));
    expect(screen.getByLabelText(REPLY)).toHaveValue('Bob reply');
  });

  it('clears the previous email from the sign-in form after sign-out', async () => {
    staff = null;
    render(<StaffSupportPage />);
    await signIn('bob');
    await press('Sign out of staff desk');
    expect(await screen.findByLabelText('Staff email')).toHaveValue('');
  });

  it('shows nothing from the previous shop while another shop loads', async () => {
    const { rerender } = render(<StaffSupportPage />);
    await screen.findByRole('heading', { name: subjects[ANA] });
    await openCase(ANA);
    const release = hold('GET /session');
    shop.base = '/merchants/harbor';
    rerender(<StaffSupportPage />);
    expect(shownCase()).toBeUndefined();
    expect(screen.queryByText(subjects[ANA])).toBeNull();
    await release();
  });
});

describe('a case is covered when nobody can confirm who is signed in', () => {
  const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
  // Role queries skip anything hidden from sight, keyboard and screen readers.
  const visibleText = () => ({
    case: shownCase(),
    list: screen.queryByRole('heading', { name: subjects[BEN] }),
    reply: screen.queryByRole('textbox', { name: REPLY }),
    notes: screen.queryByRole('region', { name: 'Private staff notes' }),
  });
  const nothing = { case: undefined, list: null, reply: null, notes: null };

  beforeEach(async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await openDesk();
    await openCase(ANA);
    fireEvent.change(screen.getByLabelText(REPLY), {
      target: { value: 'Alice reply' },
    });
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it('signs out when the account check itself is refused', async () => {
    disabled = true;
    await pass(61_000);
    expect(screen.getByLabelText('Staff email')).toBeInTheDocument();
    expect(screen.getByText(/staff session has ended/)).toBeInTheDocument();
    expect(screen.queryByText(`Private note on ${ANA}`)).toBeNull();
    expect(screen.queryByLabelText(REPLY)).toBeNull();
  });

  it('keeps checking when one regular check is never answered', async () => {
    hold('GET /session');
    await pass(60_500);
    staff = null;
    await pass(20_000);
    expect(screen.getByText(/staff session has ended/)).toBeInTheDocument();
    expect(screen.queryByText(`Private note on ${ANA}`)).toBeNull();
  });

  it('warns at the first failed check and covers everything within two minutes', async () => {
    offline = true;
    await pass(61_000);
    expect(
      screen.getByText(/cannot confirm that you are still signed in/),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Signed in as alice/)).toBeNull();
    await pass(49_000);
    expect(shownCase()).toBe(openHeading(ANA));

    await pass(10_000);
    expect(visibleText()).toEqual(nothing);
    expect(screen.getByRole('status')).toHaveTextContent('Cases are hidden');
  });

  it('brings the case and unsent text back for the same person', async () => {
    offline = true;
    await pass(121_000);
    expect(visibleText()).toEqual(nothing);
    offline = false;
    await pass(6_000);
    expect(shownCase()).toBe(openHeading(ANA));
    expect(screen.getByRole('textbox', { name: REPLY })).toHaveValue(
      'Alice reply',
    );
    expect(screen.getByText(/Signed in as alice/)).toBeInTheDocument();
    expect(screen.queryByText(/cannot confirm|are hidden/)).toBeNull();

    await pass(130_000);
    expect(shownCase()).toBe(openHeading(ANA));
  });

  it('never shows the covered case again when someone else is signed in', async () => {
    offline = true;
    await pass(121_000);
    expect(visibleText()).toEqual(nothing);
    const seen: unknown[] = [];
    const observer = new MutationObserver(() => {
      if (shownCase()) seen.push(shownCase());
    });
    observer.observe(document.body, {
      attributes: true,
      childList: true,
      subtree: true,
    });
    staff = 'bob';
    offline = false;
    await pass(6_000);
    observer.disconnect();
    expect(screen.getByText(/Signed in as bob/)).toBeInTheDocument();
    expect(seen).toEqual([]);
    expect(screen.queryByText(`Private note on ${ANA}`)).toBeNull();
    expect(screen.queryByLabelText(REPLY)).toBeNull();
  });

  it('covers the case in a background tab, where no checks are made', async () => {
    const visibility = vi
      .spyOn(document, 'visibilityState', 'get')
      .mockReturnValue('hidden');
    await pass(121_000);
    expect(visibleText()).toEqual(nothing);
    visibility.mockReturnValue('visible');
    fireEvent(document, new Event('visibilitychange'));
    await pass(100);
    expect(shownCase()).toBe(openHeading(ANA));
    visibility.mockRestore();
  });

  it('covers the case at once when the computer wakes after a long sleep', async () => {
    hold('GET /session');
    vi.setSystemTime(Date.now() + 600_000);
    fireEvent.focus(window);
    expect(visibleText()).toEqual(nothing);
  });

  it.each([
    ['back one hour', -3_600_000],
    ['back one minute', -60_000],
    ['forward one minute', 60_000],
  ])(
    'covers the case within two minutes when the clock is set %s',
    async (_change, shift) => {
      offline = true;
      await pass(30_000);
      vi.setSystemTime(Date.now() + shift);
      await pass(91_000);
      expect(visibleText()).toEqual(nothing);

      offline = false;
      await pass(6_000);
      expect(shownCase()).toBe(openHeading(ANA));
    },
  );

  it('keeps the case open when the clock is set back while the server answers', async () => {
    vi.setSystemTime(Date.now() - 3_600_000);
    await pass(130_000);
    expect(shownCase()).toBe(openHeading(ANA));
    expect(screen.queryByText(/cannot confirm|are hidden/)).toBeNull();
  });

  it('stays covered when a check made before a long sleep is answered after it', async () => {
    const release = hold('GET /session');
    fireEvent.focus(window);
    await pass(100);
    vi.setSystemTime(Date.now() + 600_000);
    await pass(1_000);
    expect(visibleText()).toEqual(nothing);
    await release();
    expect(visibleText()).toEqual(nothing);

    await pass(6_000);
    expect(shownCase()).toBe(openHeading(ANA));
    expect(screen.getByRole('textbox', { name: REPLY })).toHaveValue(
      'Alice reply',
    );
  });

  it('stays covered through every failed check of a long outage', async () => {
    offline = true;
    await pass(121_000);
    let uncovered = 0;
    const observer = new MutationObserver(() => {
      if (shownCase()) uncovered += 1;
    });
    observer.observe(document.body, {
      attributes: true,
      childList: true,
      subtree: true,
    });
    await pass(60_000);
    observer.disconnect();
    expect(uncovered).toBe(0);
    expect(visibleText()).toEqual(nothing);
  });
});

describe('a case that is no longer the staff member’s is removed', () => {
  it('drops the case and refreshes the list when a reply is refused', async () => {
    await openDesk();
    await openCase(ANA);
    await userEvent.type(screen.getByLabelText(REPLY), 'For Ana only');
    assigned[ANA] = 'carol';
    await press(SEND_REPLY);

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'no longer available',
    );
    expect(shownCase()).toBeUndefined();
    await waitFor(() =>
      expect(screen.queryByRole('heading', { name: subjects[ANA] })).toBeNull(),
    );
    expect(saved).toEqual([]);
  });

  it('refreshes the list when a colleague has already claimed the case', async () => {
    await openDesk();
    await openCase(ANA);
    assigned[CARA] = 'carol';
    await userEvent.click(caseButton(CARA));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'already assigned',
    );
    await waitFor(() =>
      expect(
        screen.queryByRole('heading', { name: subjects[CARA] }),
      ).toBeNull(),
    );
    expect(shownCase()).toBe(openHeading(ANA));
  });

  it('shows only the last of three rapidly opened cases, whatever order they arrive in', async () => {
    assigned[CARA] = 'alice';
    await openDesk();
    const releaseBen = hold(`GET /cases/${BEN}`);
    const releaseCara = hold(`GET /cases/${CARA}`);
    const releaseAna = hold(`GET /cases/${ANA}`);
    await userEvent.click(caseButton(BEN));
    await userEvent.click(caseButton(CARA));
    await userEvent.click(caseButton(ANA));
    await releaseAna();
    await releaseCara();
    await releaseBen();
    expect(shownCase()).toBe(openHeading(ANA));
  });
});

describe('the staff list and conversation are complete or say so', () => {
  it('lists and finds cases that are beyond the first page', async () => {
    pageSize = 1;
    await openDesk();
    for (const id of [BEN, CARA])
      expect(
        await screen.findByRole('heading', { name: subjects[id] }),
      ).toBeVisible();
    await userEvent.type(screen.getByLabelText('Find a case'), 'mouse');
    expect(caseButton(CARA)).toHaveTextContent('Claim case');
  });

  it('ignores an older list that arrives after a newer one', async () => {
    await openDesk();
    await openCase(ANA);
    assigned[ANA] = 'carol';
    const releaseOldList = hold('GET /cases');
    await userEvent.type(screen.getByLabelText(REPLY), 'Hello');
    await press(SEND_REPLY);
    await screen.findByRole('alert');

    await openCase(BEN);
    assigned[CARA] = 'carol';
    await userEvent.type(screen.getByLabelText(NOTE), 'Checked');
    await press(SAVE_NOTE);
    const cara = () => screen.queryByRole('heading', { name: subjects[CARA] });
    await waitFor(() => expect(cara()).toBeNull());
    await releaseOldList();
    expect(cara()).toBeNull();
  });

  it('says when older messages of a conversation are not shown', async () => {
    const warning = /older messages are not shown/i;
    await openDesk();
    await openCase(ANA);
    expect(screen.queryByText(warning)).toBeNull();
    older = true;
    await openCase(BEN);
    expect(screen.getByText(warning)).toBeVisible();
  });
});

describe('the staff inbox layout', () => {
  it('filters cases by subject or reference without losing the open case', async () => {
    await openDesk();
    await openCase(ANA);
    await userEvent.type(screen.getByLabelText('Find a case'), 'towel');
    expect(screen.getByRole('heading', { name: subjects[BEN] })).toBeVisible();
    expect(screen.queryByRole('heading', { name: subjects[ANA] })).toBeNull();
    expect(shownCase()).toBe(openHeading(ANA));
    await userEvent.clear(screen.getByLabelText('Find a case'));
    await userEvent.type(screen.getByLabelText('Find a case'), 'nothing');
    expect(screen.getByText('No cases match “nothing”.')).toBeVisible();
  });

  it('marks the open case and moves focus to its heading', async () => {
    await openDesk();
    await openCase(BEN);
    const card = screen
      .getByRole('heading', { name: subjects[BEN] })
      .closest('article')!;
    expect(card).toHaveAttribute('aria-current', 'true');
    expect(
      screen.getByRole('heading', { name: openHeading(BEN) }),
    ).toHaveFocus();
    expect(caseButton(BEN)).toHaveAccessibleDescription(
      `${subjects[BEN]} REF-${BEN}`,
    );
  });

  it('describes each case button differently when every subject is the same', async () => {
    const original = { ...subjects };
    for (const id of Object.keys(subjects)) subjects[id] = 'Customer support';
    try {
      render(<StaffSupportPage />);
      const buttons = await screen.findAllByRole('button', {
        name: /^(Open|Claim) case$/,
      });
      [ANA, BEN, CARA].forEach((id, index) =>
        expect(buttons[index]).toHaveAccessibleDescription(
          `Customer support REF-${id}`,
        ),
      );
    } finally {
      Object.assign(subjects, original);
    }
  });
});

describe('the desk shows a problem where staff are working', () => {
  it.each([
    [REPLY, SEND_REPLY, 'replies'],
    [NOTE, SAVE_NOTE, 'notes'],
  ])(
    'puts a failed "%s" beside its own button',
    async (label, button, kind) => {
      await openDesk();
      await openCase(ANA);
      await userEvent.type(screen.getByLabelText(label), 'Text to keep');
      failing.add(`POST /cases/${ANA}/${kind}`);
      await press(button);
      const form = screen.getByLabelText(label).closest('form')!;
      const problem = await screen.findByRole('alert');
      expect(form).toContainElement(problem);
      await waitFor(() => expect(problem.parentElement).toHaveFocus());
      expect(screen.getByLabelText(label)).toHaveValue('Text to keep');
    },
  );

  it.each(['GET /cases', `GET /cases/${ANA}`])(
    'does not ask for the reply again when only the refresh fails (%s)',
    async (request) => {
      await openDesk();
      await openCase(ANA);
      await userEvent.type(screen.getByLabelText(REPLY), 'Sent once');
      failing.add(request);
      await press(SEND_REPLY);
      expect(await screen.findByRole('alert')).toHaveTextContent(
        'Your reply was sent, but this page could not be refreshed. Do not send it again.',
      );
      expect(screen.getByLabelText(REPLY)).toHaveValue('');
      expect(saved).toHaveLength(1);
    },
  );

  it('moves to the message when a claim fails', async () => {
    await openDesk();
    failing.add(`POST /cases/${CARA}/claim`);
    await userEvent.click(caseButton(CARA));
    const problem = await screen.findByRole('alert');
    expect(problem.parentElement).toHaveFocus();
  });

  it('says that the case list failed and loads it on another try', async () => {
    failing.add('GET /cases');
    render(<StaffSupportPage />);
    const problem = await screen.findByRole('alert');
    expect(screen.queryByText('Finding cases…')).not.toBeInTheDocument();
    await userEvent.click(
      within(problem).getByRole('button', { name: 'Try again' }),
    );
    expect(
      await screen.findByRole('heading', { name: subjects[ANA] }),
    ).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });
});

describe('keyboard position after sending', () => {
  it.each([
    [REPLY, SEND_REPLY],
    [NOTE, SAVE_NOTE],
  ])('returns to "%s"', async (label, button) => {
    await openDesk();
    await openCase(ANA);
    await userEvent.type(screen.getByLabelText(label), 'Finished text');
    await press(button);
    await waitFor(() => expect(screen.getByLabelText(label)).toHaveValue(''));
    await waitFor(() => expect(screen.getByLabelText(label)).toHaveFocus());
  });
});

describe('a case whose staff account was switched off', () => {
  it('is offered to a colleague, who can take it over and open it', async () => {
    assigned[CARA] = 'gone';
    switchedOff = 'gone';
    await openDesk();
    const card = screen
      .getByRole('heading', { name: subjects[CARA] })
      .closest('article')!;
    expect(card).toHaveTextContent('Colleague’s account is off');
    await userEvent.click(
      within(card).getByRole('button', { name: 'Take over case' }),
    );
    await waitFor(() => expect(shownCase()).toBe(openHeading(CARA)));
    expect(card).toHaveTextContent('Assigned to you');
    expect(
      within(card).getByRole('button', { name: 'Open case' }),
    ).toBeInTheDocument();
  });
});
