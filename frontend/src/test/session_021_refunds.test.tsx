import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { StaffRefunds } from '../pages/StaffRefunds';

vi.mock('../shop', () => ({
  useShop: () => ({ base: '/merchants/juniper', slug: 'juniper' }),
}));

const refund = {
  refund_id: 'r1',
  order_reference: 'JUNIPER-0001',
  order_total_minor: 5900,
  amount_minor: 2550,
  state: 'requested',
  cause: 'shop_mistake',
  reason: 'The lid arrived cracked',
  requested_by: 'Ana',
  checked_by: null as string | null,
  check_note: null as string | null,
  paid_by: null as string | null,
  older_order: false,
  delivered_on: '2027-03-01' as string | null,
  last_return_day: '2027-03-31' as string | null,
  asked_late: false,
  can_check: false,
  can_pay: false,
};

let rows: Array<typeof refund>;
let waiting: object[];
let posts: Array<{ path: string; body: Record<string, unknown> }>;
let refuse: { status: number; code: string; message: string } | null;
let listFails: boolean;
let offline: boolean;
let hold: Promise<void> | null;
let same: boolean;
const ended = vi.fn();

beforeEach(() => {
  rows = [refund];
  waiting = [];
  posts = [];
  refuse = null;
  listFails = false;
  offline = false;
  hold = null;
  same = true;
  ended.mockReset();
  vi.stubGlobal('fetch', async (url: string, options: RequestInit = {}) => {
    const path = url.replace('/api/v1/merchants/juniper/staff/refunds', '');
    if (options.method === 'POST') {
      posts.push({ path, body: JSON.parse(options.body as string) });
      await hold;
      if (offline) throw new TypeError('network');
      if (refuse)
        return Response.json({ error: refuse }, { status: refuse.status });
      return Response.json({ state: 'requested' });
    }
    if (listFails)
      return Response.json(
        { error: { code: 'busy', message: 'The list is unavailable.' } },
        { status: 500 },
      );
    return Response.json({
      is_manager: true,
      has_more: false,
      refunds: rows,
      waiting_items: waiting,
    });
  });
});
afterEach(() => vi.unstubAllGlobals());

async function open() {
  const user = userEvent.setup();
  render(
    <StaffRefunds
      csrfToken="fictional"
      sameAccount={async () => same}
      onSessionEnded={ended}
    />,
  );
  await user.click(screen.getByRole('button', { name: 'Open refunds' }));
  return user;
}

async function fillIn(
  user: ReturnType<typeof userEvent.setup>,
  amount = '25.5',
) {
  const form = within(screen.getByRole('form', { name: 'Ask for a refund' }));
  await user.type(form.getByLabelText('Order reference'), ' JUNIPER-0001 ');
  await user.type(form.getByLabelText('Amount in dollars'), amount);
  await user.selectOptions(
    form.getByLabelText('Why the money goes back'),
    'change_of_mind',
  );
  await user.type(
    form.getByLabelText(/What happened/),
    'Does not like the colour',
  );
  await user.click(form.getByRole('button', { name: 'Ask for this refund' }));
  return form;
}

describe('staff refunds', () => {
  it('shows the dates and offers no action to someone who may not act', async () => {
    await open();
    expect(await screen.findByText('JUNIPER-0001')).toBeVisible();
    expect(screen.getByText('$25.50')).toBeVisible();
    expect(screen.getByText(/Last day to return: Mar 31, 2027/)).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull();
    expect(screen.queryByRole('button', { name: /^Pay/ })).toBeNull();
  });

  it('sends exact cents and empties the form only after success', async () => {
    const user = await open();
    const form = await fillIn(user);
    expect(
      await screen.findByText(/A Manager must check it next/),
    ).toBeVisible();
    expect(posts).toEqual([
      {
        path: '',
        body: {
          order_reference: 'JUNIPER-0001',
          amount_minor: 2550,
          cause: 'change_of_mind',
          reason: 'Does not like the colour',
          request_id: expect.any(String),
        },
      },
    ]);
    expect(form.getByLabelText('Order reference')).toHaveValue('');
  });

  it('moves to the result, which can be far above the pressed button', async () => {
    const user = await open();
    await fillIn(user);
    const result = await screen.findByText(/A Manager must check it next/);
    await waitFor(() => expect(result.parentElement).toHaveFocus());
  });

  it.each(['0', '1.234', '-5', '1e3', 'ten', '1,50'])(
    'refuses the amount %s before sending',
    async (amount) => {
      const user = await open();
      await fillIn(user, amount);
      expect(
        await screen.findByText(/Type an amount in dollars/),
      ).toBeVisible();
      expect(posts).toEqual([]);
    },
  );

  it('shows why the shop refused, keeps the text and shows no success', async () => {
    refuse = {
      status: 409,
      code: 'RETURN_PERIOD_ENDED',
      message: 'The 30 days have ended.',
    };
    const user = await open();
    const form = await fillIn(user);
    expect(await screen.findByText('The 30 days have ended.')).toBeVisible();
    expect(form.getByLabelText(/What happened/)).toHaveValue(
      'Does not like the colour',
    );
    expect(screen.queryByText(/A Manager must check it next/)).toBeNull();
  });

  it.each([
    ['Approve', true],
    ['Refuse', false],
  ])('sends %s with the evidence', async (name, approve) => {
    rows = [{ ...refund, can_check: true }];
    const user = await open();
    await user.type(
      await screen.findByLabelText(/Evidence you saw/),
      'The photo shows it',
    );
    await user.click(screen.getByRole('button', { name }));
    await waitFor(() =>
      expect(posts).toEqual([
        { path: '/r1/check', body: { approve, note: 'The photo shows it' } },
      ]),
    );
  });

  it('asks with the same id after a lost answer, and a new id after success', async () => {
    offline = true;
    const user = await open();
    const form = await fillIn(user);
    expect(await screen.findByText(/could not reach the shop/)).toBeVisible();
    offline = false;
    await user.click(form.getByRole('button', { name: /Ask for this/ }));
    expect(
      await screen.findByText(/A Manager must check it next/),
    ).toBeVisible();
    await fillIn(user);
    await waitFor(() => expect(posts).toHaveLength(3));
    const [lost, again, next] = posts.map((post) => post.body.request_id);
    expect(again).toBe(lost);
    expect(next).not.toBe(lost);
  });

  it('pays with the same key after a lost answer', async () => {
    rows = [{ ...refund, state: 'checked_yes', can_pay: true }];
    offline = true;
    const user = await open();
    const pay = await screen.findByRole('button', { name: /^Pay the refund/ });
    await user.click(pay);
    expect(await screen.findByText(/could not reach the shop/)).toBeVisible();
    offline = false;
    await user.click(pay);
    expect(await screen.findByText(/no real money moved/)).toBeVisible();
    expect(posts).toHaveLength(2);
    expect(posts[0].body.idempotency_key).toBe(posts[1].body.idempotency_key);
  });

  it('ignores a second click while the payment is on its way', async () => {
    rows = [{ ...refund, state: 'checked_yes', can_pay: true }];
    let release = () => {};
    hold = new Promise((resolve) => (release = resolve));
    const user = await open();
    const pay = await screen.findByRole('button', { name: /^Pay the refund/ });
    await user.dblClick(pay);
    expect(pay).toBeDisabled();
    release();
    expect(await screen.findByText(/no real money moved/)).toBeVisible();
    expect(posts).toHaveLength(1);
  });

  it('says so when there are none, and offers another try after an error', async () => {
    listFails = true;
    rows = [];
    const user = await open();
    expect(await screen.findByText('The list is unavailable.')).toBeVisible();
    listFails = false;
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText(/No refunds have been asked/)).toBeVisible();
  });

  it('offers another try when it cannot tell who is signed in', async () => {
    same = false;
    const user = await open();
    expect(
      await screen.findByText(/could not check who is signed in/),
    ).toBeVisible();
    expect(screen.queryByText('JUNIPER-0001')).toBeNull();
    same = true;
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('JUNIPER-0001')).toBeVisible();
  });

  it('leaves the desk when the session has ended', async () => {
    refuse = { status: 401, code: 'AUTHENTICATION_REQUIRED', message: 'x' };
    const user = await open();
    await fillIn(user);
    await waitFor(() => expect(ended).toHaveBeenCalledOnce());
  });
});

describe('items waiting for a refund', () => {
  it('asks for exactly the price of the returned item', async () => {
    waiting = [
      {
        order_item_id: 'item-1',
        order_reference: 'JUNIPER-0001',
        product_name: 'Desk Lamp',
        quantity: 1,
        amount_minor: 4000,
        kind: 'returned',
        return_reason: 'It does not fit the desk.',
      },
    ];
    const user = await open();
    expect(
      await screen.findByText('Their reason: It does not fit the desk.'),
    ).toBeTruthy();
    await user.click(
      screen.getByRole('button', { name: 'Ask for the refund of Desk Lamp' }),
    );
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0].body).toMatchObject({
      order_reference: 'JUNIPER-0001',
      amount_minor: 4000,
      cause: 'change_of_mind',
      order_item_id: 'item-1',
    });
  });

  it('can ask again for an item after a Manager refused', async () => {
    const refused = {
      ...refund,
      state: 'rejected',
      cause: 'change_of_mind',
      item_name: 'Desk Lamp',
      order_item_id: 'item-1',
      can_ask_again: true,
      other_refunds_minor: 1500,
    };
    rows = [refused];
    const user = await open();
    const again = await screen.findByRole('button', {
      name: 'Ask again for the refund of Desk Lamp',
    });
    expect(screen.getByText(/Other refunds on this order/)).toHaveTextContent(
      '$15.00',
    );
    await user.click(again);
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0].body).toMatchObject({
      amount_minor: refund.amount_minor,
      reason: refund.reason,
      order_item_id: 'item-1',
    });
    await waitFor(() => expect(again).toBeEnabled());
    await user.click(again);
    await waitFor(() => expect(posts).toHaveLength(2));
    expect(posts[1].body.request_id).not.toBe(posts[0].body.request_id);
  });
});
