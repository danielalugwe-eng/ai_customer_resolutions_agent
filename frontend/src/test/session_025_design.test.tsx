import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App';
import { attributesLabel } from '../components';
import { Avatar } from '../icons';

const at = '2026-12-25T09:00:00Z';
let user: { id: string; email: string; display_name: string } | null;
let inCart: number;
let orders: object[];
let ordersFail: boolean;
let asked: string[];

beforeEach(() => {
  user = {
    id: 'u1',
    email: 'sam@example.com',
    display_name: 'Sam Lee Invented',
  };
  inCart = 0;
  orders = [];
  ordersFail = false;
  asked = [];
  vi.stubGlobal('scrollTo', vi.fn());
  vi.stubGlobal('fetch', async (url: string) => {
    const path = url.replace('/api/v1/merchants', '');
    asked.push(path);
    if (path === '')
      return Response.json({
        items: [{ id: 'm1', slug: 'juniper', name: 'Juniper Demo' }],
      });
    if (path.endsWith('/session'))
      return Response.json({ user, csrf_token: 'fictional' });
    if (path.endsWith('/cart'))
      return Response.json({ items: [{ quantity: inCart }] });
    if (path.endsWith('/messages/unread')) return Response.json({ unread: 0 });
    if (path.endsWith('/orders'))
      return ordersFail
        ? Response.json(
            { error: { code: 'busy', message: 'Orders are unavailable.' } },
            { status: 500 },
          )
        : Response.json({ items: orders });
    if (path.endsWith('/categories')) return Response.json({ items: [] });
    return Response.json({ items: [], total: 0, limit: 24, offset: 0 });
  });
});
afterEach(() => vi.unstubAllGlobals());

const visit = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );

const order = (number: number) => ({
  id: `o${number}`,
  reference: `JUNIPER-${number}`,
  status: 'processing',
  currency: 'USD',
  total_minor: 1000 * number,
  created_at: at,
  items: [],
});

describe('the options of a product', () => {
  it.each([
    [
      { color: 'slate', sale_unit: 'item', pieces_per_sale_unit: 1 },
      'Color: slate',
    ],
    [
      { size: 'M', sale_unit: 'pack', pieces_per_sale_unit: 6 },
      'Size: M · Pieces Per Sale Unit: 6',
    ],
    [
      { size: 'EU42', sale_unit: 'pair', pieces_per_sale_unit: 2 },
      'Size: EU42',
    ],
    [{ sale_unit: 'item', pieces_per_sale_unit: 1 }, ''],
  ])('%j reads "%s"', (attributes, label) => {
    expect(attributesLabel(attributes)).toBe(label);
  });
});

describe('the initials beside a name', () => {
  it.each([
    ['Simulation staff (ana)', 'SA'],
    ['Élodie', 'É'],
    ['Sam Lee Invented', 'SI'],
    ['Sam (  )', 'S'],
  ])('%s shows %s', (name, letters) => {
    render(<Avatar name={name} />);
    expect(screen.getByText(letters)).toBeInTheDocument();
  });
});

describe('the shop header', () => {
  it('counts the pieces in the cart and keeps the name of the link', async () => {
    inCart = 3;
    visit('/juniper/account');
    const link = await screen.findByRole('link', { name: 'Cart' });
    await waitFor(() => expect(link).toHaveAccessibleDescription('3 items'));
  });

  it('asks for no cart when nobody is signed in', async () => {
    user = null;
    visit('/juniper/catalogue');
    expect(await screen.findByRole('link', { name: 'Cart' })).toBeVisible();
    expect(asked.filter((path) => path.endsWith('/cart'))).toEqual([]);
  });

  it('keeps the shop menu away from the staff desk', async () => {
    visit('/juniper/staff/support');
    expect(await screen.findByText('Staff only')).toBeVisible();
    expect(screen.queryByRole('link', { name: 'Shop all' })).toBeNull();
    expect(screen.getByRole('link', { name: 'View the shop' })).toHaveAttribute(
      'href',
      '/juniper',
    );
  });
});

describe('the profile', () => {
  it('shows who is signed in and only the newest purchases', async () => {
    orders = [5, 4, 3, 2, 1].map(order);
    visit('/juniper/account');
    // The loading state is also a <main>, so wait for the real page first.
    await screen.findByRole('heading', { name: /Hello, Sam/ });
    const main = within(screen.getByRole('main'));
    expect(main.getByText('SI')).toBeInTheDocument();
    const links = await main.findAllByRole('link', { name: /^JUNIPER-/ });
    expect(links.map((link) => link.textContent)).toEqual([
      'JUNIPER-5',
      'JUNIPER-4',
      'JUNIPER-3',
    ]);
    expect(links[0]).toHaveAttribute('href', '/juniper/orders/o5');
    expect(main.getByText('$50.00')).toBeVisible();
  });

  it('says so when there is nothing yet', async () => {
    visit('/juniper/account');
    expect(await screen.findByText(/Nothing yet/)).toBeVisible();
  });

  it('keeps the rest of the page when the purchases cannot load', async () => {
    ordersFail = true;
    visit('/juniper/account');
    expect(await screen.findByText('Orders are unavailable.')).toBeVisible();
    expect(screen.getByLabelText('Display name')).toBeVisible();
    ordersFail = false;
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText(/Nothing yet/)).toBeVisible();
  });
});

describe('the catalogue', () => {
  it('asks the server for the chosen order and starts on the first page', async () => {
    visit('/juniper/catalogue?category=clothing&offset=24');
    await userEvent.selectOptions(
      await screen.findByLabelText('Sort by'),
      'Price, highest first',
    );
    await waitFor(() =>
      expect(asked.at(-2)).toContain(
        'category=clothing&limit=24&offset=0&sort=price_high',
      ),
    );
  });
});
