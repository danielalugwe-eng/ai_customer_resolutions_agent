import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App';

// The real pages over a small invented server. Nothing leaves the test.
const ANA = { id: 'user-ana', display_name: 'Ana Example' };

function order(number: number) {
  return {
    id: `order-${number}`,
    reference: `JUNIPER-${number}`,
    status: 'shipped',
    payment_status: 'succeeded',
    currency: 'USD',
    total_minor: 4200,
    created_at: '2026-12-10T09:00:00Z',
    items: [
      {
        product_name: 'Invented lamp',
        sku: 'LAMP-1',
        attributes: {},
        quantity: 1,
        unit_price_minor: 4200,
        line_total_minor: 4200,
        sale_unit: 'item',
        image: null,
      },
    ],
    fulfilment_events: [
      {
        from_state: 'placed',
        to_state: 'processing',
        occurred_at: '2026-12-10T09:01:00Z',
      },
      {
        from_state: 'processing',
        to_state: 'shipped',
        occurred_at: '2026-12-11T15:30:00Z',
      },
    ],
    shipping_minor: 0,
    tax_minor: 0,
  };
}

function staffCase(
  id: string,
  subject: string,
  mine: boolean,
  reason: string,
  day: number,
) {
  return {
    conversation_id: id,
    reference: `SUP-${id}`,
    subject,
    status: 'escalated',
    created_at: `2026-12-${day}T09:00:00Z`,
    assigned_to_me: mine,
    reason,
  };
}

let orders: ReturnType<typeof order>[];
let detail: ReturnType<typeof order>;
let cases: ReturnType<typeof staffCase>[];
let failing: Set<string>;
let sent: string[];

const chat = {
  id: 'chat-1',
  reference: 'SUP-1',
  status: 'open',
  created_at: '2026-12-16T09:00:00Z',
  updated_at: '2026-12-16T09:00:00Z',
  execution_mode: 'deterministic_simulation',
  history_limit: 100,
  has_older_messages: false,
  older_before_sequence: null,
  messages: [],
};

function fakeServer(input: string, init?: RequestInit) {
  const url = new URL(input, 'http://localhost');
  const path = url.pathname.replace('/api/v1', '');
  const key = `${init?.method ?? 'GET'} ${path.replace('/merchants/juniper', '')}`;
  if (failing.delete(key + url.search) || failing.delete(key))
    return Response.json(
      { error: { code: 'temporary', message: 'The shop is busy.' } },
      { status: 500 },
    );
  if (key === 'GET /merchants')
    return Response.json({
      items: [{ id: 'juniper', slug: 'juniper', name: 'Juniper Demo' }],
    });
  if (key === 'GET /session')
    return Response.json({
      user: { ...ANA, email: 'ana@example.test' },
      csrf_token: 'fictional',
    });
  if (key === 'GET /orders') {
    const offset = Number(url.searchParams.get('offset') ?? 0);
    return Response.json({ items: orders.slice(offset, offset + 24) });
  }
  if (key.startsWith('GET /orders/')) return Response.json(detail);
  if (key === 'GET /staff/session')
    return Response.json({
      user: { id: 'staff-1', display_name: 'Desk' },
      csrf_token: 'fictional',
    });
  if (key === 'GET /staff/cases')
    return Response.json({ cases, has_more: false });
  if (key === 'GET /support/conversations')
    return Response.json({
      conversations: [chat],
      execution_mode: chat.execution_mode,
    });
  if (key === 'GET /support/conversations/chat-1') return Response.json(chat);
  if (key === 'POST /support/conversations/chat-1/messages') {
    sent.push(JSON.parse(String(init?.body)).content);
    return Response.json(chat);
  }
  if (key === 'GET /products' || key === 'GET /categories')
    return Response.json({ items: [], total: 0 });
  throw new Error(`Unexpected request: ${key}`);
}

function open(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  orders = [order(1)];
  detail = order(1);
  cases = [
    staffCase('a', 'Lamp', true, 'customer_requested_human', 10),
    staffCase('b', 'Towel', false, 'customer_requested_human', 12),
    staffCase('c', 'Mouse', false, 'refund_review_required', 14),
  ];
  failing = new Set();
  sent = [];
  vi.stubGlobal('scrollTo', vi.fn());
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string, init?: RequestInit) => fakeServer(input, init)),
  );
});

const shownCases = () =>
  within(screen.getByRole('complementary', { name: 'Support cases' }))
    .queryAllByRole('heading', { level: 3 })
    .map((heading) => heading.textContent);

describe('the staff case list', () => {
  async function desk() {
    open('/juniper/staff/support');
    await screen.findByRole('heading', { name: 'Lamp' });
  }

  it('says why each case needs a person, in plain words', async () => {
    await desk();
    const card = screen.getByRole('heading', { name: 'Mouse' });
    expect(card.closest('article')).toHaveTextContent('Refund question');
    expect(document.body).not.toHaveTextContent('refund_review_required');
  });

  it('does not guess the meaning of an unknown reason', async () => {
    cases[0].reason = 'something_new';
    await desk();
    const card = screen.getByRole('heading', { name: 'Lamp' });
    expect(card.closest('article')).toHaveTextContent('Other reason');
  });

  it('filters by who has the case, with real counts', async () => {
    await desk();
    const who = screen.getByLabelText('Show');
    expect(
      within(who)
        .getAllByRole('option')
        .map((option) => option.textContent),
    ).toEqual([
      'All cases (3)',
      'Assigned to you (1)',
      'Waiting to be claimed (2)',
    ]);
    await userEvent.selectOptions(who, 'Waiting to be claimed (2)');
    expect(shownCases()).toEqual(['Towel', 'Mouse']);
  });

  it('filters by reason and combines it with the other filters', async () => {
    await desk();
    await userEvent.selectOptions(
      screen.getByLabelText('Reason'),
      'Asked for a person (2)',
    );
    expect(shownCases()).toEqual(['Lamp', 'Towel']);
    await userEvent.type(screen.getByLabelText('Find a case'), 'towel');
    expect(shownCases()).toEqual(['Towel']);
  });

  it('can put the newest first', async () => {
    await desk();
    expect(shownCases()).toEqual(['Lamp', 'Towel', 'Mouse']);
    await userEvent.selectOptions(
      screen.getByLabelText('Order'),
      'Newest first',
    );
    expect(shownCases()).toEqual(['Mouse', 'Towel', 'Lamp']);
  });

  it('offers a way back when nothing matches', async () => {
    await desk();
    await userEvent.selectOptions(
      screen.getByLabelText('Reason'),
      'Refund question (1)',
    );
    await userEvent.selectOptions(
      screen.getByLabelText('Show'),
      'Assigned to you (1)',
    );
    expect(shownCases()).toEqual([]);
    await userEvent.click(
      screen.getByRole('button', { name: 'Show all cases' }),
    );
    expect(shownCases()).toHaveLength(3);
  });
});

describe('the customer’s orders', () => {
  it('can show every order when there are more than 24', async () => {
    orders = Array.from({ length: 26 }, (_, index) => order(index + 1));
    open('/juniper/orders');
    await screen.findByText('JUNIPER-24');
    expect(screen.queryByText('JUNIPER-25')).not.toBeInTheDocument();
    await userEvent.click(
      screen.getByRole('button', { name: 'Show older orders' }),
    );
    expect(await screen.findByText('JUNIPER-26')).toBeInTheDocument();
    expect(screen.getByText('JUNIPER-1')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'JUNIPER-25' })).toHaveFocus();
    expect(
      screen.queryByRole('button', { name: 'Show older orders' }),
    ).not.toBeInTheDocument();
  });

  it('keeps the orders on the page when the older ones cannot load', async () => {
    orders = Array.from({ length: 26 }, (_, index) => order(index + 1));
    open('/juniper/orders');
    await screen.findByText('JUNIPER-24');
    failing.add('GET /orders?offset=24');
    const more = screen.getByRole('button', { name: 'Show older orders' });
    await userEvent.click(more);
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The shop is busy.',
    );
    expect(screen.getByText('JUNIPER-24')).toBeInTheDocument();
    expect(screen.getByRole('alert').parentElement).toHaveFocus();
    await userEvent.click(more);
    expect(await screen.findByText('JUNIPER-26')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });
});

describe('the order timeline', () => {
  const stage = (name: string) =>
    within(screen.getByRole('list', { name: 'Simulated fulfilment progress' }))
      .getByText(name)
      .closest('li')!;

  it('shows the recorded time of each step and none for a step to come', async () => {
    open('/juniper/orders/order-1');
    await screen.findByRole('heading', { name: 'JUNIPER-1' });
    expect(stage('Shipped').querySelector('time')).toHaveAttribute(
      'datetime',
      '2026-12-11T15:30:00Z',
    );
    expect(stage('Placed').querySelector('time')).toHaveAttribute(
      'datetime',
      '2026-12-10T09:00:00Z',
    );
    expect(stage('Delivered').querySelector('time')).toBeNull();
    expect(stage('Delivered')).not.toHaveTextContent('No time recorded');
  });

  it('does not invent a time that was not recorded', async () => {
    detail = { ...order(1), fulfilment_events: [] };
    open('/juniper/orders/order-1');
    await screen.findByRole('heading', { name: 'JUNIPER-1' });
    expect(stage('Shipped')).toHaveTextContent('No time recorded');
    expect(stage('Shipped').querySelector('time')).toBeNull();
  });

  it('copies the order reference and says so', async () => {
    open('/juniper/orders/order-1');
    await screen.findByRole('heading', { name: 'JUNIPER-1' });
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Copy reference' }));
    expect(await navigator.clipboard.readText()).toBe('JUNIPER-1');
    expect(screen.getByText('Copied')).toBeInTheDocument();
  });

  it('says so when the browser refuses to copy', async () => {
    open('/juniper/orders/order-1');
    await screen.findByRole('heading', { name: 'JUNIPER-1' });
    const user = userEvent.setup();
    vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValue(
      new Error('refused'),
    );
    await user.click(screen.getByRole('button', { name: 'Copy reference' }));
    expect(await screen.findByText(/Could not copy/)).toBeInTheDocument();
  });
});

describe('the chat', () => {
  it('sends with Ctrl and Enter, and Enter alone adds a line', async () => {
    open('/juniper/support');
    await userEvent.click(await screen.findByRole('button', { name: /SUP-1/ }));
    const box = await screen.findByRole('textbox');
    await userEvent.type(box, 'One{Enter}two');
    expect(sent).toEqual([]);
    await userEvent.keyboard('{Control>}{Enter}{/Control}');
    await waitFor(() => expect(sent).toEqual(['One\ntwo']));
  });

  it('sends nothing with Ctrl and Enter while the box is empty', async () => {
    open('/juniper/support');
    await userEvent.click(await screen.findByRole('button', { name: /SUP-1/ }));
    await userEvent.click(await screen.findByRole('textbox'));
    await userEvent.keyboard('{Control>}{Enter}{/Control}');
    await act(() => new Promise((resolve) => setTimeout(resolve, 20)));
    expect(sent).toEqual([]);
  });
});

describe('the name of a browser tab', () => {
  it('returns to the general name on the first page', async () => {
    open('/juniper/orders');
    await waitFor(() => expect(document.title).toBe('Orders · Juniper Demo'));
    await userEvent.click(screen.getByRole('link', { name: 'Change shop' }));
    await screen.findByText(/Find your/);
    expect(document.title).toBe('Juniper & Harbor');
  });

  it.each([
    ['/juniper/orders', 'Orders · Juniper Demo'],
    ['/juniper/support', 'Support · Juniper Demo'],
    ['/juniper/staff/support', 'Staff desk · Juniper Demo'],
    ['/juniper', 'Juniper Demo'],
  ])('for %s', async (path, title) => {
    open(path);
    await waitFor(() => expect(document.title).toBe(title));
  });
});
