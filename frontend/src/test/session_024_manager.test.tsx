import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { StaffManager } from '../pages/StaffManager';

vi.mock('../shop', () => ({
  useShop: () => ({ base: '/merchants/juniper', slug: 'juniper' }),
}));

const overview = {
  generated_at: '2026-12-25T14:00:00Z',
  catalogue: { products: 14, variants: 14 },
  stock: {
    low_stock_level: 5,
    low: [
      {
        sku: 'JUN-LOW-1',
        product: 'Everyday sneakers',
        attributes: { size: 'EU42' },
        available: 3,
      },
    ],
  },
  orders: { processing: 2, shipped: 1 },
  refunds: { requested: 1 },
  support_cases: { open: 2 },
  customer_messages: 4,
  ai: { support_model_mode: 'deterministic', environment: 'local' },
  recent_events: [
    {
      event: 'staff.manager_granted',
      target: 'user-1',
      at: '2026-12-25T13:00:00Z',
    },
  ],
};

const prices = {
  currency: 'USD',
  variants: [
    {
      id: 'var-1',
      sku: 'JUN-LOW-1',
      product: 'Juniper Lamp',
      attributes: {},
      product_id: 'prod-1',
      price_minor: 4900,
    },
  ],
};

let reply: () => Response;

beforeEach(() => {
  reply = () => Response.json(overview);
  vi.stubGlobal('fetch', async (input: RequestInfo | URL) =>
    String(input).endsWith('/prices')
      ? Response.json(prices)
      : String(input).endsWith('/policies')
        ? Response.json({ fixed_rules: [], policies: [] })
        : reply(),
  );
});
afterEach(() => vi.unstubAllGlobals());

function renderSection(same = true) {
  return render(
    <StaffManager
      csrfToken="csrf-test"
      sameAccount={async () => same}
      onSessionEnded={vi.fn()}
    />,
  );
}

describe('Manager control room', () => {
  it('shows the counts, the low stock item and the recent records', async () => {
    const user = userEvent.setup();
    renderSection();
    await user.click(screen.getByRole('button', { name: 'Open control room' }));
    expect(await screen.findByText(/14 products/)).toBeTruthy();
    expect(
      screen.getByText('Everyday sneakers (Size: EU42): 3 available'),
    ).toBeTruthy();
    expect(screen.getByText(/Orders: processing: 2, shipped: 1/)).toBeTruthy();
    expect(screen.getByText(/Refunds: requested: 1/)).toBeTruthy();
    expect(screen.getByText(/Staff Manager Granted/)).toBeTruthy();
  });

  it('tells a staff member who is not the Manager why the page is closed', async () => {
    const user = userEvent.setup();
    reply = () =>
      Response.json(
        {
          error: {
            code: 'MANAGER_REQUIRED',
            message: 'Only a Manager can open the control room.',
          },
        },
        { status: 403 },
      );
    renderSection();
    await user.click(screen.getByRole('button', { name: 'Open control room' }));
    expect(
      await screen.findByText(
        "Only this shop's Manager can open the control room.",
      ),
    ).toBeTruthy();
    expect(screen.queryByText(/products,/)).toBeNull();
  });

  it('shows an error, not a blank page, when the server fails', async () => {
    const user = userEvent.setup();
    reply = () =>
      Response.json(
        {
          error: { code: 'busy', message: 'The control room is unavailable.' },
        },
        { status: 500 },
      );
    renderSection();
    await user.click(screen.getByRole('button', { name: 'Open control room' }));
    expect(await screen.findByText(/unavailable/)).toBeTruthy();
  });
});
