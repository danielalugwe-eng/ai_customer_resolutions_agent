import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ManagerNames } from '../pages/ManagerNames';

vi.mock('../shop', () => ({
  useShop: () => ({ base: '/merchants/juniper', slug: 'juniper' }),
}));

const rows = [
  { product_id: 'prod-1', product: 'Juniper Lamp' },
  { product_id: 'prod-1', product: 'Juniper Lamp' },
];
let calls: { url: string; init?: RequestInit }[];
let reply: () => Response;

beforeEach(() => {
  calls = [];
  reply = () => Response.json({ product_id: 'prod-1', product: 'Desk Lamp' });
  vi.stubGlobal(
    'fetch',
    async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), init });
      return reply();
    },
  );
});
afterEach(() => vi.unstubAllGlobals());

function show() {
  const onRenamed = vi.fn();
  const onSessionEnded = vi.fn();
  render(
    <ManagerNames
      csrfToken="csrf-test"
      rows={rows}
      onRenamed={onRenamed}
      onSessionEnded={onSessionEnded}
    />,
  );
  return { onRenamed, onSessionEnded, user: userEvent.setup() };
}
const box = () => screen.getByLabelText('New name for Juniper Lamp');
const button = () =>
  screen.getByRole('button', { name: 'Rename Juniper Lamp' });

describe('Manager product names', () => {
  it('shows a product with two options once and sends the trimmed name', async () => {
    const { user, onRenamed } = show();
    await user.type(box(), '  Desk Lamp ');
    await user.click(button());
    expect(
      await screen.findByText('Juniper Lamp is now called Desk Lamp.'),
    ).toBeTruthy();
    expect(calls).toHaveLength(1);
    expect(calls[0].url).toBe(
      '/api/v1/merchants/juniper/staff/manager/products/prod-1/name',
    );
    expect(calls[0].init?.body).toBe(JSON.stringify({ name: 'Desk Lamp' }));
    expect(
      (calls[0].init?.headers as Record<string, string>)['X-CSRF-Token'],
    ).toBe('csrf-test');
    expect(onRenamed).toHaveBeenCalledOnce();
  });

  it('sends nothing for an empty name', async () => {
    const { user } = show();
    await user.type(box(), '   ');
    await user.click(button());
    expect(
      await screen.findByText('Type a new name for Juniper Lamp.'),
    ).toBeTruthy();
    expect(calls).toHaveLength(0);
  });

  it('shows the server reason and does not claim success', async () => {
    reply = () =>
      Response.json(
        { error: { code: 'PRODUCT_NOT_FOUND', message: 'Not in this shop.' } },
        { status: 404 },
      );
    const { user, onRenamed } = show();
    await user.type(box(), 'Desk Lamp');
    await user.click(button());
    expect(await screen.findByText('Not in this shop.')).toBeTruthy();
    expect(onRenamed).not.toHaveBeenCalled();
  });

  it('leaves the desk when the session has ended', async () => {
    reply = () =>
      Response.json(
        { error: { code: 'UNAUTHENTICATED', message: 'Sign in.' } },
        { status: 401 },
      );
    const { user, onSessionEnded } = show();
    await user.type(box(), 'Desk Lamp');
    await user.click(button());
    await vi.waitFor(() => expect(onSessionEnded).toHaveBeenCalledOnce());
  });
});
