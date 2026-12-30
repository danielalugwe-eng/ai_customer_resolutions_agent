import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App';
import { StaffOutbox } from '../pages/StaffOutbox';
import * as shop from '../shop';

const shipped = {
  id: 'm1',
  kind: 'order_shipped',
  subject: 'Your order is on its way',
  body: 'Order JUNIPER-1 has left the shop.',
  order_id: 'o1' as string | null,
  created_at: '2026-12-25T09:00:00Z',
  read: false,
};
const answered = {
  ...shipped,
  id: 'm2',
  kind: 'staff_reply',
  subject: 'A person answered your question',
  body: 'There is a new answer.',
  order_id: null,
  read: true,
};

let signedIn: string | null;
let messages: Array<typeof shipped>;
let unread: number;
let failing: Set<string>;
let posts: unknown[];

async function fakeServer(input: string, init: RequestInit = {}) {
  const path = input.replace('/api/v1', '').replace('/merchants/juniper', '');
  if (failing.has(path))
    return Response.json(
      { error: { code: 'BUSY', message: 'The shop is busy.' } },
      { status: 503 },
    );
  if (path === '/merchants')
    return Response.json({
      items: [{ id: 'juniper', slug: 'juniper', name: 'Juniper Demo' }],
    });
  if (path === '/session')
    return Response.json({
      user: signedIn && { id: signedIn, display_name: signedIn },
      csrf_token: 'fictional',
    });
  if (path === '/messages/unread') return Response.json({ unread });
  if (path === '/messages') return Response.json({ has_more: false, messages });
  if (path === '/messages/read') {
    posts.push(JSON.parse(init.body as string));
    unread = 0;
    return Response.json({ unread });
  }
  return Response.json({ items: [], total: 0, limit: 24, offset: 0 });
}

beforeEach(() => {
  signedIn = 'ana';
  messages = [shipped, answered];
  unread = 1;
  failing = new Set();
  posts = [];
  vi.stubGlobal('scrollTo', vi.fn());
  vi.stubGlobal('fetch', vi.fn(fakeServer));
});
afterEach(() => vi.unstubAllGlobals());

function open(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

describe('the message bell', () => {
  it('tells how many messages are new, and looks again on return', async () => {
    open('/juniper/catalogue');
    expect(
      await screen.findByRole('link', { name: 'Messages, 1 new' }),
    ).toBeVisible();
    unread = 3;
    act(() => void window.dispatchEvent(new Event('focus')));
    expect(
      await screen.findByRole('link', { name: 'Messages, 3 new' }),
    ).toBeVisible();
  });

  it('is absent for a visitor, who is asked to sign in', async () => {
    signedIn = null;
    open('/juniper/messages');
    expect(await screen.findByText('A little space of your own')).toBeVisible();
    expect(screen.queryByRole('link', { name: /^Messages/ })).toBeNull();
    const asked = vi.mocked(fetch).mock.calls.map(([url]) => url as string);
    expect(asked.some((url) => url.includes('/messages'))).toBe(false);
  });

  it('claims nothing when the count cannot be loaded', async () => {
    failing.add('/messages/unread');
    open('/juniper/catalogue');
    expect(await screen.findByRole('link', { name: 'Messages' })).toBeVisible();
    expect(screen.queryByRole('alert')).toBeNull();
  });
});

describe('the messages page', () => {
  it('shows new messages, links them, and then clears the bell', async () => {
    open('/juniper/messages');
    const first = (await screen.findByText(shipped.subject)).closest('li')!;
    const second = screen.getByText(answered.subject).closest('li')!;
    expect(within(first).getByText('New')).toBeVisible();
    expect(within(second).queryByText('New')).toBeNull();
    expect(within(first).getByRole('link')).toHaveAttribute(
      'href',
      '/juniper/orders/o1',
    );
    expect(within(second).getByRole('link')).toHaveAttribute(
      'href',
      '/juniper/support',
    );
    await waitFor(() => expect(posts).toEqual([{ ids: ['m1'] }]));
    expect(await screen.findByRole('link', { name: 'Messages' })).toBeVisible();
    expect(within(first).getByText('New')).toBeVisible();
  });

  it('sends nothing when every message was read', async () => {
    messages = [answered];
    open('/juniper/messages');
    await screen.findByText(answered.subject);
    expect(posts).toEqual([]);
  });

  it('says so when there are none', async () => {
    messages = [];
    open('/juniper/messages');
    expect(await screen.findByText('No messages yet.')).toBeVisible();
  });

  it('shows a failure, not an empty list, and tries again', async () => {
    failing.add('/messages');
    open('/juniper/messages');
    expect(await screen.findByText('The shop is busy.')).toBeVisible();
    expect(screen.queryByText('No messages yet.')).toBeNull();
    failing.clear();
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText(shipped.subject)).toBeVisible();
    expect(screen.queryByText('The shop is busy.')).toBeNull();
  });
});

describe('the staff list of customer emails', () => {
  const ended = vi.fn();
  let answer: () => Response;
  let same: boolean;

  beforeEach(() => {
    ended.mockReset();
    same = true;
    vi.spyOn(shop, 'useShop').mockReturnValue({
      base: '/merchants/juniper',
    } as ReturnType<typeof shop.useShop>);
    vi.stubGlobal('fetch', async () => answer());
    answer = () =>
      Response.json({
        has_more: false,
        emails: [
          {
            id: 'e1',
            to_name: 'Ana',
            to_address: 'a***@example.com',
            from_name: 'Juniper Demo',
            subject: shipped.subject,
            body: shipped.body,
            created_at: shipped.created_at,
          },
        ],
      });
  });
  afterEach(() => vi.restoreAllMocks());

  async function openEmails() {
    render(
      <StaffOutbox sameAccount={async () => same} onSessionEnded={ended} />,
    );
    await userEvent.click(screen.getByRole('button', { name: 'Open emails' }));
  }

  it('shows them and says that delivery is not connected', async () => {
    await openEmails();
    expect(await screen.findByText(/a\*\*\*@example.com/)).toBeVisible();
    expect(
      screen.getByText(/Email delivery is not connected yet/),
    ).toBeVisible();
  });

  it('hides them when somebody else may be signed in', async () => {
    same = false;
    await openEmails();
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'could not check who is signed in',
    );
    expect(screen.queryByText(shipped.subject)).toBeNull();
  });

  it('leaves the desk when the sign-in has ended', async () => {
    answer = () =>
      Response.json(
        { error: { code: 'AUTH_REQUIRED', message: 'Sign in.' } },
        { status: 401 },
      );
    await openEmails();
    await waitFor(() => expect(ended).toHaveBeenCalledOnce());
  });
});

describe('the bell and the messages page, follow-up checks', () => {
  it('loads the list again when the bell is pressed on the page', async () => {
    messages = [answered];
    unread = 0;
    open('/juniper/messages');
    await screen.findByText(answered.subject);
    messages = [shipped, answered];
    unread = 1;
    await userEvent.click(screen.getByRole('link', { name: 'Messages' }));
    expect(await screen.findByText(shipped.subject)).toBeVisible();
  });

  it('clears a stale count when there is nothing new to mark', async () => {
    unread = 2;
    open('/juniper/catalogue');
    expect(
      await screen.findByRole('link', { name: 'Messages, 2 new' }),
    ).toBeVisible();
    // The bell's number is stale: the server now has nothing new.
    messages = [answered];
    unread = 0;
    await userEvent.click(
      screen.getByRole('link', { name: 'Messages, 2 new' }),
    );
    expect(await screen.findByText(answered.subject)).toBeVisible();
    expect(posts).toEqual([]);
    expect(await screen.findByRole('link', { name: 'Messages' })).toBeVisible();
  });

  it('keeps the answer to a mark that finishes after the page was left', async () => {
    let release!: () => void;
    const held = new Promise<void>((resolve) => {
      release = resolve;
    });
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: string, init: RequestInit = {}) => {
        if (String(input).endsWith('/messages/read')) {
          posts.push(JSON.parse(init.body as string));
          await held;
          unread = 0;
          return Response.json({ unread });
        }
        return fakeServer(input, init);
      }),
    );
    unread = 1;
    open('/juniper/messages');
    await waitFor(() => expect(posts).toHaveLength(1));
    const header = document.querySelector('.site-header') as HTMLElement;
    await userEvent.click(
      within(header).getByRole('link', { name: 'Shop all' }),
    );
    expect(
      await screen.findByRole('link', { name: 'Messages, 1 new' }),
    ).toBeVisible();
    release();
    expect(await screen.findByRole('link', { name: 'Messages' })).toBeVisible();
  });
});
