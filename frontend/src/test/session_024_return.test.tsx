import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ItemReturn } from '../pages/ItemReturn';

const mocks = vi.hoisted(() => ({ mutate: vi.fn() }));

vi.mock('../shop', () => ({
  useShop: () => ({ base: '/api/v1/merchants/juniper', mutate: mocks.mutate }),
}));

const rules = {
  order_reference: 'JUNIPER-0009',
  status: 'delivered',
  policy_version: '2026-12-25-1',
  return_limit_minor: 10000,
  last_return_day: '2027-01-24',
  rules: 'Items up to $100 can be returned here within 30 days of delivery.',
  items: [
    {
      id: 'item-jar',
      name: 'Glass Jar',
      quantity: 1,
      amount_minor: 4000,
      returned_at: null,
      can_return: true,
      reason: null,
    },
    {
      id: 'item-laptop',
      name: 'Juniper Laptop',
      quantity: 1,
      amount_minor: 90000,
      returned_at: null,
      can_return: false,
      reason:
        'This item is over the limit for an instant return. Ask the shop team.',
    },
  ],
};

beforeEach(() => {
  mocks.mutate.mockReset();
  vi.stubGlobal('fetch', async () => Response.json(rules));
});

describe('Return one item', () => {
  it('keeps the send button off until the reason is long enough and the box is ticked', async () => {
    const user = userEvent.setup();
    render(<ItemReturn orderId="order-9" currency="USD" />);
    await user.click(
      await screen.findByRole('button', { name: 'Return Glass Jar' }),
    );
    const send = screen.getByRole('button', {
      name: 'Send return request',
    }) as HTMLButtonElement;
    expect(send.disabled).toBe(true);
    await user.type(screen.getByRole('textbox'), 'too short');
    await user.click(screen.getByRole('checkbox'));
    expect(send.disabled).toBe(true);
    expect(mocks.mutate).not.toHaveBeenCalled();
  });

  it('sends the trimmed reason and the confirmation for the chosen item only', async () => {
    const user = userEvent.setup();
    mocks.mutate.mockResolvedValue({
      ...rules,
      items: [
        {
          ...rules.items[0],
          returned_at: '2026-12-25T15:00:00Z',
          can_return: false,
        },
        rules.items[1],
      ],
    });
    render(<ItemReturn orderId="order-9" currency="USD" />);
    await user.click(
      await screen.findByRole('button', { name: 'Return Glass Jar' }),
    );
    await user.type(
      screen.getByRole('textbox'),
      '  The lid arrived cracked.  ',
    );
    await user.click(screen.getByRole('checkbox'));
    await user.click(
      screen.getByRole('button', { name: 'Send return request' }),
    );
    await waitFor(() => expect(mocks.mutate).toHaveBeenCalledTimes(1));
    expect(mocks.mutate).toHaveBeenCalledWith(
      '/orders/order-9/items/item-jar/return',
      'POST',
      { confirmed: true, reason: 'The lid arrived cracked.' },
    );
    expect(
      await screen.findByText(
        /Your return of Glass Jar was approved.*the decision/,
      ),
    ).toBeTruthy();
    // A Manager can still refuse, so the page must not promise the money.
    expect(screen.queryByText(/will be refunded/)).toBeNull();
  });

  it('shows why an item cannot be returned instead of a button', async () => {
    render(<ItemReturn orderId="order-9" currency="USD" />);
    expect(
      await screen.findByText(
        'This item is over the limit for an instant return. Ask the shop team.',
      ),
    ).toBeTruthy();
    expect(
      screen.queryByRole('button', { name: 'Return Juniper Laptop' }),
    ).toBeNull();
  });
});
