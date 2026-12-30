import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ItemCancellation } from '../pages/ItemCancellation';

const mocks = vi.hoisted(() => ({ mutate: vi.fn() }));

vi.mock('../shop', () => ({
  useShop: () => ({ base: '/api/v1/merchants/juniper', mutate: mocks.mutate }),
}));

const rules = {
  order_reference: 'JUNIPER-0007',
  status: 'processing',
  policy_version: '2026-12-25-1',
  rules: 'Only this item is cancelled.',
  items: [
    {
      id: 'item-laptop',
      name: 'Juniper Laptop',
      quantity: 1,
      amount_minor: 5900,
      cancelled_at: null,
      can_cancel: true,
      reason: null,
    },
    {
      id: 'item-headphones',
      name: 'Harbor Headphones',
      quantity: 1,
      amount_minor: 3200,
      cancelled_at: null,
      can_cancel: true,
      reason: null,
    },
  ],
};

beforeEach(() => {
  mocks.mutate.mockReset();
  vi.stubGlobal('fetch', async () => Response.json(rules));
});

describe('Cancel one item', () => {
  it('asks for a confirmation before anything is cancelled', async () => {
    const user = userEvent.setup();
    render(<ItemCancellation orderId="order-1" currency="USD" />);
    await user.click(
      await screen.findByRole('button', { name: 'Cancel Harbor Headphones' }),
    );
    const confirm = screen.getByRole('button', {
      name: 'Confirm cancellation',
    });
    expect((confirm as HTMLButtonElement).disabled).toBe(true);
    expect(mocks.mutate).not.toHaveBeenCalled();
  });

  it('cancels only the chosen item after the customer confirms', async () => {
    const user = userEvent.setup();
    mocks.mutate.mockResolvedValue({
      ...rules,
      items: [
        rules.items[0],
        {
          ...rules.items[1],
          cancelled_at: '2026-12-25T14:00:00Z',
          can_cancel: false,
        },
      ],
    });
    render(<ItemCancellation orderId="order-1" currency="USD" />);
    await user.click(
      await screen.findByRole('button', { name: 'Cancel Harbor Headphones' }),
    );
    await user.click(screen.getByRole('checkbox'));
    await user.click(
      screen.getByRole('button', { name: 'Confirm cancellation' }),
    );
    await waitFor(() => expect(mocks.mutate).toHaveBeenCalledTimes(1));
    expect(mocks.mutate).toHaveBeenCalledWith(
      '/orders/order-1/items/item-headphones/cancel',
      'POST',
      { confirmed: true },
    );
    expect(
      await screen.findByText(/Harbor Headphones was cancelled.*the decision/),
    ).toBeTruthy();
    // A Manager can still refuse, so the page must not promise the money.
    expect(screen.queryByText(/will be refunded/)).toBeNull();
  });

  it('shows why an item cannot be cancelled instead of a button', async () => {
    fetchRules({
      ...rules,
      items: [
        {
          ...rules.items[0],
          can_cancel: false,
          reason:
            'This is the last item on the order. Ask the shop to cancel the whole order.',
        },
      ],
    });
    render(<ItemCancellation orderId="order-1" currency="USD" />);
    expect(await screen.findByText(/last item on the order/)).toBeTruthy();
    expect(
      screen.queryByRole('button', { name: 'Cancel Juniper Laptop' }),
    ).toBeNull();
  });

  it('keeps the form open with the reason when the shop refuses', async () => {
    const user = userEvent.setup();
    mocks.mutate.mockRejectedValue(new Error('refused'));
    render(<ItemCancellation orderId="order-1" currency="USD" />);
    await user.click(
      await screen.findByRole('button', { name: 'Cancel Harbor Headphones' }),
    );
    await user.click(screen.getByRole('checkbox'));
    await user.click(
      screen.getByRole('button', { name: 'Confirm cancellation' }),
    );
    expect(await screen.findByRole('alert')).toBeTruthy();
    expect(
      screen.getByRole('button', { name: 'Confirm cancellation' }),
    ).toBeTruthy();
  });
});

function fetchRules(body: unknown) {
  vi.stubGlobal('fetch', async () => Response.json(body));
}
