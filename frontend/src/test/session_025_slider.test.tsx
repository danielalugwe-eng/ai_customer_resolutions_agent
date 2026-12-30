import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, expect, it, vi } from 'vitest';
import App from '../App';

const product = (id: string, name: string, price: number) => ({
  id,
  merchant_id: 'm1',
  name,
  category: 'accessories',
  description: '',
  variants: [{ id: `v-${id}` }],
  image: {
    subject_id: id,
    url: `/pictures/${id}.png`,
    alt_text: name,
    status: 'available',
  },
  price_from_minor: price,
  currency: 'USD',
});
let items: ReturnType<typeof product>[];

beforeEach(() => {
  items = [
    ...['A', 'B', 'C', 'D'].map((name) => product(name, `Thing ${name}`, 100)),
    product('e0841ad6-b524-5c5a-80be-36895aa545fc', 'Crossbody bag', 3500),
    product('c353a62a-4013-5b19-8480-48f85889545a', 'Wireless mouse', 1900),
    product('7f34eef3-563f-5168-9606-97dfcd04af30', 'Water bottle', 2400),
  ];
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null);
  vi.stubGlobal('fetch', async (url: string) => {
    const path = url.replace('/api/v1/merchants', '');
    if (path === '')
      return Response.json({
        items: [{ id: 'm1', slug: 'juniper', name: 'Juniper Demo' }],
      });
    if (path.endsWith('/session'))
      return Response.json({ user: null, csrf_token: 'fictional' });
    if (path.endsWith('/cart')) return Response.json({ items: [] });
    return Response.json({ items, total: items.length, limit: 100, offset: 0 });
  });
});

async function openSlider() {
  render(
    <MemoryRouter initialEntries={['/juniper']}>
      <App />
    </MemoryRouter>,
  );
  return screen.findByRole('region', { name: 'Featured products' });
}
const chosen = (slider: HTMLElement) =>
  within(within(slider).getByRole('group', { name: 'Choose a product' }))
    .getAllByRole('button')
    .find((button) => button.getAttribute('aria-current') === 'true')
    ?.textContent;

it('shows the name, price and page of a product as the shop has them now', async () => {
  items[4] = product(items[4].id, 'Renamed bag', 3650);
  const slider = await openSlider();
  expect(
    within(slider).getByRole('link', { name: 'View Renamed bag' }),
  ).toHaveAttribute('href', `/juniper/products/${items[4].id}`);
  expect(chosen(slider)).toBe('Renamed bag$36.50');
  expect(
    screen.getByRole('heading', {
      level: 1,
      name: 'Made for your kind of day.',
    }),
  ).toBeInTheDocument();
});

it('goes round with the arrow buttons, the arrow keys and the product names', async () => {
  const slider = await openSlider();
  const press = (name: string | RegExp) =>
    userEvent.click(within(slider).getByRole('button', { name }));
  await press('Previous product');
  expect(chosen(slider)).toContain('Water bottle');
  await press('Next product');
  expect(chosen(slider)).toContain('Crossbody bag');
  await userEvent.keyboard('{ArrowRight}');
  expect(chosen(slider)).toContain('Wireless mouse');
  await press(/^Water bottle/);
  expect(chosen(slider)).toContain('Water bottle');
});

it('stops for a person who pauses it', async () => {
  const slider = await openSlider();
  expect(slider.querySelector('i.running')).not.toBeNull();
  await userEvent.click(
    within(slider).getByRole('button', { name: 'Pause the slideshow' }),
  );
  expect(slider.querySelector('i.running')).toBeNull();
  expect(
    within(slider).getByRole('button', { name: 'Play the slideshow' }),
  ).toBeInTheDocument();
});

it('does not move by itself for a person who asked for less motion', async () => {
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: query === '(prefers-reduced-motion: reduce)',
  }));
  const slider = await openSlider();
  expect(slider.querySelector('i.running')).toBeNull();
});

it.each([
  [
    'its picture is no longer approved',
    () => (items[5].image.status = 'withdrawn'),
  ],
  ['it is no longer sold', () => items.splice(5, 1)],
])('shows the plain header without a product when %s', async (_, change) => {
  change();
  render(
    <MemoryRouter initialEntries={['/juniper']}>
      <App />
    </MemoryRouter>,
  );
  expect(
    await screen.findByRole('link', { name: 'Explore the collection' }),
  ).toBeInTheDocument();
  expect(
    screen.queryByRole('region', { name: 'Featured products' }),
  ).toBeNull();
});

it('keeps the everyday edit to four products, and says once that pictures are AI-generated', async () => {
  items[1].image.status = 'review_candidate';
  await openSlider();
  const cards = screen.getAllByRole('article');
  expect(cards).toHaveLength(4);
  expect(within(cards[0]).queryByText(/AI-generated/)).toBeNull();
  expect(within(cards[1]).getByText(/AI-generated/)).toHaveTextContent(
    'Pending approval',
  );
  expect(screen.getByRole('contentinfo')).toHaveTextContent(
    'AI-generated product illustrations',
  );
});
