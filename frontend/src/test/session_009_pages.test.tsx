import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App';

// The real pages over a small invented server. Nothing leaves the test.
interface Customer {
  id: string;
  display_name: string;
}
const ANA: Customer = { id: 'user-ana', display_name: 'Ana Example' };
const BEN: Customer = { id: 'user-ben', display_name: 'Ben Example' };

let signedIn: Customer | null;
let sessionCalls: number;
let checkoutAnswer: { status: number; body: unknown };
let failing: Set<string>;
let saved: unknown[];
let sessionHeld: Promise<void> | null;

const image = {
  status: 'pending',
  url: null,
  alt_text: 'Lamp',
};
const product = {
  id: 'product-lamp',
  name: 'Invented lamp',
  description: 'A lamp.',
  category: 'home',
  price_from_minor: 4200,
  currency: 'USD',
  image,
  variants: [
    {
      id: 'variant-lamp',
      sku: 'LAMP-1',
      sale_unit: 'item',
      attributes: {},
      price_minor: 4200,
      currency: 'USD',
      available_quantity: 14,
    },
  ],
};
const cart = {
  version: 1,
  currency: 'USD',
  subtotal_minor: 4200,
  total_minor: 4200,
  item_count: 1,
  items: [
    {
      variant_id: 'variant-lamp',
      product_id: 'product-lamp',
      product_name: 'Invented lamp',
      attributes: {},
      sale_unit: 'item',
      quantity: 1,
      available_quantity: 14,
      unit_price_minor: 4200,
      line_total_minor: 4200,
      image,
    },
  ],
};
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
  messages: [
    {
      id: 'message-1',
      reference: 'MSG-1',
      role: 'assistant',
      content: 'Your order is on its way.',
      created_at: '2026-12-16T09:00:00Z',
      request_id: null,
      verified_staff: false,
      evidence: [
        {
          kind: 'order',
          reference: 'ORD-1',
          source: 'owned runtime order and purchase snapshots',
          fields: [
            'status',
            'items',
            'fulfilment_events',
            'total_minor',
            'payment.amount_minor',
          ],
        },
      ],
    },
  ],
};

function fakeServer(input: string, init?: RequestInit) {
  const path = input.replace('/api/v1', '').split('?')[0];
  const key = `${init?.method ?? 'GET'} ${path.replace('/merchants/juniper', '')}`;
  if (failing.has(key))
    return Response.json(
      { error: { code: 'temporary', message: 'The shop is busy.' } },
      { status: 500 },
    );
  if (key === 'GET /merchants')
    return Response.json({
      items: [{ id: 'juniper', slug: 'juniper', name: 'Juniper Demo' }],
    });
  if (key === 'GET /session') {
    sessionCalls += 1;
    return Response.json({
      user: signedIn && { ...signedIn, email: `${signedIn.id}@example.test` },
      csrf_token: `csrf-${signedIn?.id}`,
    });
  }
  if (key === 'POST /auth/login') {
    signedIn = ANA;
    return Response.json({
      user: { ...ANA, email: 'ana@test.dev' },
      csrf_token: 'csrf-user-ana',
    });
  }
  if (key === 'POST /auth/logout') return new Response(null, { status: 204 });
  if (key === 'GET /products')
    return Response.json({ items: [product], total: 1 });
  if (key === 'GET /products/product-lamp') return Response.json(product);
  if (key === 'GET /categories') return Response.json({ items: [] });
  if (key === 'GET /cart') return Response.json(cart);
  if (key === 'PUT /cart/items/variant-lamp') {
    const body = JSON.parse(String(init?.body));
    saved.push(body);
    return Response.json({
      ...cart,
      items: [{ ...cart.items[0], quantity: body.quantity }],
    });
  }
  if (key === 'POST /checkouts')
    return Response.json(checkoutAnswer.body, {
      status: checkoutAnswer.status,
    });
  if (key === 'GET /orders')
    return Response.json({
      items: [
        {
          id: `order-${signedIn?.id}`,
          reference: `ORD-OF-${signedIn?.id}`,
          status: 'placed',
          total_minor: 4200,
          currency: 'USD',
          created_at: '2026-12-16T09:00:00Z',
          items: [],
        },
      ],
      total: 1,
    });
  if (key === 'GET /support/conversations')
    return Response.json({
      conversations: [chat],
      execution_mode: chat.execution_mode,
    });
  if (key === 'GET /support/conversations/chat-1') return Response.json(chat);
  throw new Error(`Unexpected request: ${key}`);
}

function open(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

async function returnToTab() {
  await act(async () => {
    window.dispatchEvent(new Event('focus'));
    await new Promise((resolve) => setTimeout(resolve, 20));
  });
}

beforeEach(() => {
  signedIn = ANA;
  sessionCalls = 0;
  failing = new Set();
  saved = [];
  sessionHeld = null;
  sessionStorage.clear();
  vi.stubGlobal('scrollTo', vi.fn());
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string, init?: RequestInit) => {
      const answer = fakeServer(input, init);
      if (input.endsWith('/session')) await sessionHeld;
      return answer;
    }),
  );
});

describe('a checkout problem is shown beside the button that was pressed', () => {
  it.each([
    [
      'a refused checkout',
      {
        status: 409,
        body: {
          error: { code: 'CART_CHANGED', message: 'Your cart changed.' },
        },
      },
      'Your cart changed.',
    ],
    [
      'a failed simulated payment',
      { status: 201, body: { status: 'failed' } },
      /Simulated payment failed/,
    ],
  ])('for %s', async (_case, answer, text) => {
    checkoutAnswer = answer;
    open('/juniper/checkout');
    const button = await screen.findByRole('button', {
      name: 'Place simulated order',
    });
    await userEvent.click(button);
    const message = await screen.findByText(text);
    expect(button.closest('form')).toContainElement(message);
    // Above the button, and focused, so the browser brings all of it into view.
    expect(
      message.compareDocumentPosition(button) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(message.closest('[tabindex="-1"]')).toHaveFocus();
  });
});

describe('a quantity can be typed', () => {
  it('replaces the number after Backspace', async () => {
    open('/juniper/products/product-lamp');
    const box = await screen.findByLabelText('Quantity');
    await userEvent.type(box, '{Backspace}');
    expect(box).toHaveValue(null);
    await userEvent.type(box, '3');
    expect(box).toHaveValue(3);
  });

  it.each(['{Backspace}', '{Backspace}0', '9'])(
    'adds nothing while the box holds a number that is not possible (%s)',
    async (typed) => {
      open('/juniper/products/product-lamp');
      const box = await screen.findByLabelText('Quantity');
      await userEvent.type(box, typed);
      await userEvent.click(
        screen.getByRole('button', { name: /Add to cart/ }),
      );
      expect(box).toBeInvalid();
      expect(saved).toEqual([]);
      expect(screen.queryByText(/Added to your cart/)).not.toBeInTheDocument();
    },
  );

  it('saves a typed cart quantity once, when it is complete', async () => {
    open('/juniper/cart');
    const box = await screen.findByLabelText('Quantity for Invented lamp');
    await userEvent.type(box, '{Backspace}12');
    expect(saved).toEqual([]);
    await userEvent.keyboard('{Enter}');
    await waitFor(() => expect(saved).toEqual([{ quantity: 12 }]));
    expect(box).toHaveFocus();
  });

  it('saves a typed cart quantity after a short pause', async () => {
    open('/juniper/cart');
    const box = await screen.findByLabelText('Quantity for Invented lamp');
    await userEvent.type(box, '{Backspace}3');
    expect(saved).toEqual([]);
    await waitFor(() => expect(saved).toEqual([{ quantity: 3 }]), {
      timeout: 2000,
    });
    expect(box).toHaveFocus();
  });

  it('says so when a typed cart quantity is not possible', async () => {
    open('/juniper/cart');
    const box = await screen.findByLabelText('Quantity for Invented lamp');
    await userEvent.type(box, '{Backspace}15');
    fireEvent.blur(box);
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Not changed. Choose a number from 1 to 14.',
    );
    expect(box).toHaveValue(1);
    expect(saved).toEqual([]);
  });

  it('saves a cart quantity at once when the arrows are used', async () => {
    open('/juniper/cart');
    const box = await screen.findByLabelText('Quantity for Invented lamp');
    fireEvent.change(box, { target: { value: '2' } });
    await waitFor(() => expect(saved).toEqual([{ quantity: 2 }]));
  });
});

describe('another tab changes who is signed in', () => {
  it('replaces the name and the orders together', async () => {
    open('/juniper/orders');
    await screen.findByText(/ORD-OF-user-ana/);
    signedIn = BEN;
    await returnToTab();
    expect(await screen.findByText(/ORD-OF-user-ben/)).toBeInTheDocument();
    expect(screen.queryByText(/ORD-OF-user-ana/)).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole('link', { name: 'Account' }));
    expect(await screen.findByText(/Ben Example/)).toBeInTheDocument();
    expect(screen.queryByText(/Ana Example/)).not.toBeInTheDocument();
  });

  it('changes a page that is still in view when another tab says so', async () => {
    open('/juniper/orders');
    await screen.findByText(/ORD-OF-user-ana/);
    signedIn = BEN;
    const otherTab = new BroadcastChannel('customer-session');
    otherTab.postMessage('changed');
    expect(await screen.findByText(/ORD-OF-user-ben/)).toBeInTheDocument();
    expect(screen.queryByText(/ORD-OF-user-ana/)).not.toBeInTheDocument();
    otherTab.close();
  });

  it('hides the private page until the server says who is here', async () => {
    open('/juniper/orders');
    await screen.findByText(/ORD-OF-user-ana/);
    failing.add('GET /session');
    const otherTab = new BroadcastChannel('customer-session');
    otherTab.postMessage('changed');
    await waitFor(() =>
      expect(screen.getByText(/ORD-OF-user-ana/)).not.toBeVisible(),
    );
    signedIn = BEN;
    failing.clear();
    expect(
      await screen.findByText(/ORD-OF-user-ben/, {}, { timeout: 6000 }),
    ).toBeVisible();
    expect(screen.queryByText(/ORD-OF-user-ana/)).not.toBeInTheDocument();
    otherTab.close();
  });

  it('gives the same customer the page and unsent text back', async () => {
    open('/juniper/support');
    await userEvent.click(await screen.findByRole('button', { name: /SUP-1/ }));
    await userEvent.type(await screen.findByRole('textbox'), 'Unfinished');
    const otherTab = new BroadcastChannel('customer-session');
    const before = sessionCalls;
    otherTab.postMessage('changed');
    await waitFor(() => expect(sessionCalls).toBe(before + 1));
    await waitFor(() => expect(screen.getByRole('textbox')).toBeVisible());
    expect(screen.getByRole('textbox')).toHaveValue('Unfinished');
    otherTab.close();
  });

  it('is not fooled by a change while the page is still loading', async () => {
    let release = () => {};
    sessionHeld = new Promise((resolve) => {
      release = resolve;
    });
    open('/juniper/account');
    await waitFor(() => expect(sessionCalls).toBe(1));
    signedIn = BEN;
    sessionHeld = null;
    const otherTab = new BroadcastChannel('customer-session');
    otherTab.postMessage('changed');
    await waitFor(() => expect(sessionCalls).toBe(2));
    release();
    expect(await screen.findByText(/Ben Example/)).toBeInTheDocument();
    expect(screen.queryByText(/Ana Example/)).not.toBeInTheDocument();
    otherTab.close();
  });

  it('hides the private page when a sign-out is only half answered', async () => {
    open('/juniper/orders');
    await screen.findByText(/ORD-OF-user-ana/);
    failing.add('GET /session');
    await userEvent.click(screen.getByRole('button', { name: 'Sign out' }));
    await waitFor(() =>
      expect(screen.getByText(/ORD-OF-user-ana/)).not.toBeVisible(),
    );
  });

  it('tells other tabs when this one signs out', async () => {
    const otherTab = new BroadcastChannel('customer-session');
    const heard = vi.fn();
    otherTab.onmessage = heard;
    open('/juniper/orders');
    await screen.findByText(/ORD-OF-user-ana/);
    signedIn = null;
    await userEvent.click(screen.getByRole('button', { name: 'Sign out' }));
    await waitFor(() => expect(heard).toHaveBeenCalledTimes(1));
    otherTab.close();
  });

  it('removes the private page when the customer signed out there', async () => {
    open('/juniper/orders');
    await screen.findByText(/ORD-OF-user-ana/);
    signedIn = null;
    await returnToTab();
    expect(screen.queryByText(/ORD-OF-user-ana/)).not.toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: 'A little space of your own' }),
    ).toBeInTheDocument();
  });

  it('keeps unsent chat text while the same customer is signed in', async () => {
    open('/juniper/support');
    await userEvent.click(await screen.findByRole('button', { name: /SUP-1/ }));
    const box = await screen.findByRole('textbox');
    await userEvent.type(box, 'Unfinished question');
    const before = sessionCalls;
    await returnToTab();
    expect(sessionCalls).toBe(before + 1);
    expect(screen.getByRole('textbox')).toHaveValue('Unfinished question');
  });

  it('keeps the page when the check itself fails', async () => {
    open('/juniper/orders');
    await screen.findByText(/ORD-OF-user-ana/);
    failing.add('GET /session');
    await returnToTab();
    expect(screen.getByText(/ORD-OF-user-ana/)).toBeInTheDocument();
  });
});

describe('a page that could not load offers another try', () => {
  it.each([
    ['home', '/juniper', 'GET /products'],
    ['product', '/juniper/products/product-lamp', 'GET /products/product-lamp'],
  ])('on the %s page', async (_page, path, request) => {
    failing.add(request);
    open(path);
    const problem = await screen.findByRole('alert');
    expect(problem).toHaveTextContent('The shop is busy.');
    failing.clear();
    await userEvent.click(
      within(problem).getByRole('button', { name: 'Try again' }),
    );
    expect(
      await screen.findByRole('heading', { name: 'Invented lamp' }),
    ).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });
});

describe('words and headings', () => {
  it('does not flash "already signed in" while a sign-in opens the next page', async () => {
    signedIn = null;
    open('/juniper/login');
    await userEvent.type(await screen.findByLabelText('Email'), 'ana@test.dev');
    await userEvent.type(screen.getByLabelText('Password'), 'fictional-pass');
    const seen = new Set<string>();
    const watch = new MutationObserver(() =>
      document.querySelectorAll('h1').forEach((h) => seen.add(h.textContent!)),
    );
    watch.observe(document.body, { childList: true, subtree: true });
    const form = screen.getByRole('form', { name: 'Sign in' });
    await userEvent.click(within(form).getByRole('button'));
    await screen.findByText(/Ana Example/);
    watch.disconnect();
    expect([...seen]).not.toContain('You are already signed in.');
  });

  it('names the checked details in plain words', async () => {
    open('/juniper/support');
    await userEvent.click(await screen.findByRole('button', { name: /SUP-1/ }));
    const line = await screen.findByText(/Verified fields/);
    expect(line).toHaveTextContent(
      'Verified fields: status, items, delivery progress, order total, payment amount',
    );
    expect(
      screen.getByText('Source: your order and what you bought'),
    ).toBeInTheDocument();
  });

  it('does not skip a heading level in the collection', async () => {
    open('/juniper/catalogue');
    await screen.findByRole('heading', { name: 'Invented lamp', level: 3 });
    const levels = screen
      .getAllByRole('heading')
      .map((heading) => Number(heading.tagName[1]));
    levels.forEach((level, index) =>
      expect(level - (levels[index - 1] ?? 0)).toBeLessThanOrEqual(1),
    );
  });

  it.each(['login', 'register'])(
    'gives the %s page a main heading when already signed in',
    async (page) => {
      open(`/juniper/${page}`);
      await waitFor(() =>
        expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1),
      );
    },
  );
});
