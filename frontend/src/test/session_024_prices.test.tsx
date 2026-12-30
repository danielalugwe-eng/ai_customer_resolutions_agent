import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { StaffManager } from '../pages/StaffManager';

vi.mock('../shop', () => ({
  useShop: () => ({ base: '/merchants/juniper', slug: 'juniper' }),
}));

const overview = {
  generated_at: '2026-12-25T14:00:00Z',
  catalogue: { products: 1, variants: 1 },
  stock: { low_stock_level: 5, low: [] },
  orders: {},
  refunds: {},
  support_cases: {},
  customer_messages: 0,
  ai: { support_model_mode: 'deterministic', environment: 'local' },
  recent_events: [],
};

const priceRow = {
  id: 'var-1',
  sku: 'JUN-LOW-1',
  product: 'Juniper Lamp',
  attributes: {},
  product_id: 'prod-1',
  price_minor: 4900,
};

let saveCalls: { url: string; init?: RequestInit }[];
let saveReply: () => Response;

beforeEach(() => {
  saveCalls = [];
  saveReply = () => Response.json({ ...priceRow, price_minor: 5500 });
  vi.stubGlobal(
    'fetch',
    async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (init?.method === 'POST') {
        saveCalls.push({ url, init });
        return saveReply();
      }
      return url.endsWith('/prices')
        ? Response.json({ currency: 'USD', variants: [priceRow] })
        : url.endsWith('/policies')
          ? Response.json({ fixed_rules: [], policies: [] })
          : Response.json(overview);
    },
  );
});
afterEach(() => vi.unstubAllGlobals());

async function openWithPrices() {
  const user = userEvent.setup();
  render(
    <StaffManager
      csrfToken="csrf-test"
      sameAccount={async () => true}
      onSessionEnded={vi.fn()}
    />,
  );
  await user.click(screen.getByRole('button', { name: 'Open control room' }));
  await screen.findByText('Juniper Lamp');
  return user;
}

describe('Manager price edits', () => {
  it('shows the current price in dollars', async () => {
    await openWithPrices();
    expect(screen.getByText('$49.00')).toBeTruthy();
  });

  it('saves a typed price in cents with the CSRF token and says so after the server confirms', async () => {
    const user = await openWithPrices();
    await user.type(screen.getByLabelText('New price for Juniper Lamp'), '55');
    await user.click(
      screen.getByRole('button', { name: 'Save price for Juniper Lamp' }),
    );
    expect(
      await screen.findByText(/Juniper Lamp now costs 55.00 dollars/),
    ).toBeTruthy();
    expect(saveCalls).toHaveLength(1);
    expect(saveCalls[0].url).toBe(
      '/api/v1/merchants/juniper/staff/manager/prices/var-1',
    );
    expect(saveCalls[0].init?.body).toBe(JSON.stringify({ price_minor: 5500 }));
    expect(
      (saveCalls[0].init?.headers as Record<string, string>)['X-CSRF-Token'],
    ).toBe('csrf-test');
  });

  it('refuses an impossible price before sending anything', async () => {
    const user = await openWithPrices();
    await user.type(
      screen.getByLabelText('New price for Juniper Lamp'),
      '12.345',
    );
    await user.click(
      screen.getByRole('button', { name: 'Save price for Juniper Lamp' }),
    );
    expect(
      await screen.findByText(
        /Type a price for Juniper Lamp between 0 and 10000.00/,
      ),
    ).toBeTruthy();
    expect(saveCalls).toHaveLength(0);
  });

  it('shows the server reason when the save is refused and does not claim success', async () => {
    const user = await openWithPrices();
    saveReply = () =>
      Response.json(
        {
          error: {
            code: 'VARIANT_NOT_FOUND',
            message: 'That product option is not in this shop.',
          },
        },
        { status: 404 },
      );
    await user.type(screen.getByLabelText('New price for Juniper Lamp'), '10');
    await user.click(
      screen.getByRole('button', { name: 'Save price for Juniper Lamp' }),
    );
    expect(
      await screen.findByText('That product option is not in this shop.'),
    ).toBeTruthy();
    await waitFor(() => expect(screen.queryByText(/now costs/)).toBeNull());
  });
});
