import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { SupportPage } from '../pages/Support';
import type { SupportMessage } from '../types';

const shop = vi.hoisted(() => ({
  base: '/merchants/juniper',
  slug: 'juniper',
  merchant: { id: 'merchant-juniper', slug: 'juniper', name: 'Juniper Demo' },
  user: { id: 'customer-a', kind: 'customer' },
  mutate: vi.fn(),
}));
vi.mock('../shop', () => ({ useShop: () => shop }));

const at = '2026-12-25T09:00:00Z';
const reply = (action: 'cancel' | 'return'): SupportMessage => ({
  id: '2',
  reference: 'M-2',
  request_id: 'request-1',
  sequence: 2,
  role: 'assistant',
  content: 'Nothing has been changed.',
  created_at: at,
  evidence: [
    {
      kind: 'item_action',
      reference: 'JUN-1',
      order_id: 'order-1',
      action,
      currency: 'USD',
    },
  ],
});

function show(messages: SupportMessage[]) {
  const conversation = {
    id: 'conversation-1',
    reference: 'C-1',
    status: 'open',
    created_at: at,
    updated_at: at,
    execution_mode: 'deterministic_simulation',
    history_limit: 100,
    has_older_messages: false,
    older_before_sequence: null,
    messages,
  };
  const row = { id: 'item-1', name: 'Desk Lamp', quantity: 1 };
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string) => {
      const path = new URL(input, 'http://localhost').pathname;
      if (path.endsWith('/orders/order-1/cancellation'))
        return Response.json({
          order_reference: 'JUN-1',
          status: 'processing',
          policy_version: '1',
          rules: 'Only this item is cancelled.',
          items: [
            {
              ...row,
              amount_minor: 4000,
              cancelled_at: null,
              can_cancel: true,
              reason: null,
            },
          ],
        });
      if (path.endsWith('/orders/order-1/returns'))
        return Response.json({
          order_reference: 'JUN-1',
          status: 'delivered',
          policy_version: '1',
          return_limit_minor: 10000,
          last_return_day: null,
          rules: 'Return rules.',
          items: [
            {
              ...row,
              amount_minor: 4000,
              returned_at: null,
              can_return: true,
              reason: null,
            },
          ],
        });
      return path.endsWith('/conversations')
        ? Response.json({
            conversations: [conversation],
            limit: 50,
            offset: 0,
            has_more: false,
            execution_mode: 'deterministic_simulation',
          })
        : Response.json(conversation);
    }),
  );
  render(
    <MemoryRouter>
      <SupportPage />
    </MemoryRouter>,
  );
}

beforeEach(() => shop.mutate.mockReset());

describe('cancel or return one item from the chat', () => {
  it('shows the cancel form and sends nothing before the confirmation', async () => {
    show([reply('cancel')]);
    await userEvent.click(
      await screen.findByRole('button', { name: 'Cancel Desk Lamp' }),
    );
    expect(
      screen.getByRole('button', { name: 'Confirm cancellation' }),
    ).toBeDisabled();
    expect(shop.mutate).not.toHaveBeenCalled();
  });

  it('shows the return form for a return', async () => {
    show([reply('return')]);
    expect(
      await screen.findByRole('button', { name: /Return Desk Lamp/ }),
    ).toBeInTheDocument();
  });

  it('offers no form on an older reply', async () => {
    show([
      reply('cancel'),
      {
        ...reply('cancel'),
        id: '3',
        reference: 'M-3',
        request_id: 'request-2',
        sequence: 3,
        role: 'customer',
        content: 'Thanks',
        evidence: [],
      },
    ]);
    await screen.findByText('Thanks');
    expect(screen.queryByText('Cancel one item')).toBeNull();
  });
});
