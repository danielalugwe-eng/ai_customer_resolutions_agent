import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App';

const lamp = {
  id: 'lamp',
  merchant_id: 'juniper',
  name: 'Invented lamp',
  category: 'home',
  description: 'A lamp that does not exist.',
  image: {
    subject_id: 'lamp',
    url: '/lamp.png',
    alt_text: 'Lamp photograph',
    status: 'available',
  },
  price_from_minor: 4200,
  currency: 'USD',
  variants: [
    {
      id: 'lamp-1',
      sku: 'LAMP-1',
      attributes: {},
      price_minor: 4200,
      currency: 'USD',
      available_quantity: 3,
      sale_unit: 'item',
    },
  ],
};

let answer: (response: Response) => void;

async function fakeServer(input: string) {
  const path = input.split('?')[0].replace('/api/v1', '');
  if (path === '/merchants')
    return Response.json({
      items: [{ id: 'juniper', slug: 'juniper', name: 'Juniper Demo' }],
    });
  if (path === '/merchants/juniper/session')
    return Response.json({ user: null, csrf_token: 'fictional' });
  if (path === '/merchants/juniper/categories')
    return Response.json({ items: [] });
  if (path === '/merchants/juniper/products')
    return Response.json({ items: [lamp], total: 1, limit: 24, offset: 0 });
  if (path === '/merchants/juniper/products/lamp')
    return new Promise<Response>((resolve) => (answer = resolve));
  throw new Error(`Unexpected request: ${path}`);
}

function open(path: string | { pathname: string; state: unknown }) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

async function clickLamp() {
  open('/juniper/catalogue');
  await userEvent.click(
    await screen.findByRole('link', { name: /Invented lamp/ }),
  );
}

beforeEach(() => {
  vi.stubGlobal('scrollTo', vi.fn());
  vi.stubGlobal('fetch', vi.fn(fakeServer));
});

describe('opening a product from its card', () => {
  it('shows the picture and name at once, and a price only from the server', async () => {
    await clickLamp();
    expect(
      screen.getByRole('heading', { level: 1, name: 'Invented lamp' }),
    ).toBeInTheDocument();
    const picture = screen.getByRole('img', { name: 'Lamp photograph' });
    expect(screen.getByText('Taking a closer look…')).toBeInTheDocument();
    expect(document.querySelector('main')).not.toHaveTextContent(
      /\$|available|Out of stock/,
    );

    await act(async () => answer(Response.json({ ...lamp, name: 'New name' })));
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(
      'New name',
    );
    expect(screen.getByText('$42.00')).toBeInTheDocument();
    expect(screen.getByText('3 available')).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'Lamp photograph' })).toBe(picture);
  });

  it('replaces the preview with the problem when the server refuses', async () => {
    await clickLamp();
    await act(async () =>
      answer(
        Response.json(
          { error: { code: 'not_found', message: 'No such product.' } },
          { status: 404 },
        ),
      ),
    );
    expect(screen.getByRole('alert')).toHaveTextContent('No such product.');
    expect(screen.queryByRole('heading', { level: 1 })).toBeNull();
    expect(screen.queryByRole('img')).toBeNull();
  });
});

it('opens a product from a saved link, without a card', async () => {
  open('/juniper/products/lamp');
  await screen.findByText('Taking a closer look…');
  expect(screen.queryByRole('heading', { level: 1 })).toBeNull();
  await act(async () => answer(Response.json(lamp)));
  expect(screen.getByText('$42.00')).toBeInTheDocument();
});

it('does not trust a remembered preview after a reload or Back', async () => {
  const { name, category, image } = lamp;
  open({
    pathname: '/juniper/products/lamp',
    state: { preview: { name, category, image } },
  });
  await screen.findByText('Taking a closer look…');
  expect(screen.queryByText('Invented lamp')).toBeNull();
  expect(screen.queryByRole('img')).toBeNull();
});
