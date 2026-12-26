import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ManagerPolicies } from '../pages/ManagerPolicies';

vi.mock('../shop', () => ({
  useShop: () => ({ base: '/merchants/juniper', slug: 'juniper' }),
}));

const version = {
  id: 'p1',
  version: 'desk-1',
  state: 'in_force',
  content: 'Items may be returned within 30 days.',
  starts_at: '2026-12-25T10:00:00Z' as string | null,
  ends_at: null,
  drafted_by: 'Ana',
  approved_by: 'Ben' as string | null,
  can_approve: false,
  can_withdraw: false,
};
const draft = {
  ...version,
  id: 'p2',
  version: 'desk-2',
  state: 'draft',
  content: 'Items may be returned within 30 days. Keep the box.',
  starts_at: null,
  approved_by: null,
  can_approve: true,
  can_withdraw: true,
};
let versions: Array<typeof version>;
let posts: { path: string; body: Record<string, unknown> }[];
let refusal: { status: number; code: string; message: string } | null;
const ended = vi.fn();

beforeEach(() => {
  versions = [version];
  posts = [];
  refusal = null;
  ended.mockReset();
  vi.stubGlobal('fetch', async (url: string, options: RequestInit = {}) => {
    if (options.method === 'POST') {
      posts.push({
        path: url.replace(
          '/api/v1/merchants/juniper/staff/manager/policies',
          '',
        ),
        body: JSON.parse(options.body as string),
      });
      if (refusal)
        return Response.json({ error: refusal }, { status: refusal.status });
    }
    return Response.json({
      fixed_rules: ['A customer has 30 days from delivery to return an item.'],
      policies: [{ key: 'returns', versions }],
    });
  });
});
afterEach(() => vi.unstubAllGlobals());

async function open() {
  const user = userEvent.setup();
  render(<ManagerPolicies csrfToken="csrf-test" onSessionEnded={ended} />);
  await user.click(await screen.findByText(/^Returns:/));
  return user;
}

describe('shop rules', () => {
  it('starts a draft from an older text and says who must approve', async () => {
    const user = await open();
    expect(screen.getByText(/30 days from delivery/)).toBeVisible();
    await user.click(
      screen.getByRole('button', {
        name: 'Use the text of Returns desk-1 again',
      }),
    );
    await user.click(
      screen.getByRole('button', { name: 'Save draft for Returns' }),
    );
    expect(
      await screen.findByText(/A different Manager must approve it/),
    ).toBeVisible();
    expect(posts).toEqual([
      { path: '', body: { policy_key: 'returns', content: version.content } },
    ]);
  });

  it('approves a draft now or at a chosen time', async () => {
    versions = [draft, version];
    const user = await open();
    const form = within(
      screen.getByRole('form', { name: 'Approve Returns desk-2' }),
    );
    const button = form.getByRole('button');
    await user.click(button);
    await screen.findByText(/are approved/);
    await user.type(form.getByLabelText(/Start time/), '2027-01-05T09:30');
    await user.click(button);
    expect(posts.map((post) => post.body)).toEqual([
      { starts_at: null },
      { starts_at: new Date('2027-01-05T09:30').toISOString() },
    ]);
    expect(posts[0].path).toBe('/p2/approve');
    expect(
      screen.queryByRole('form', { name: 'New rules for Returns' }),
    ).toBeNull();
  });

  it('offers the author no approval, only to withdraw', async () => {
    versions = [{ ...draft, can_approve: false }];
    const user = await open();
    expect(screen.queryByRole('button', { name: /^Approve/ })).toBeNull();
    await user.click(
      screen.getByRole('button', { name: 'Withdraw Returns desk-2' }),
    );
    const notice = await screen.findByText('The draft is withdrawn.');
    expect(notice.parentElement).toHaveFocus();
  });

  it('allows a new draft beside one that no Manager wrote here', async () => {
    versions = [{ ...draft, can_approve: false, can_withdraw: false }];
    await open();
    expect(screen.getByText(/Draft, not from this desk/)).toBeVisible();
    expect(
      screen.getByRole('form', { name: 'New rules for Returns' }),
    ).toBeVisible();
  });

  it('shows a refusal and keeps the typed text', async () => {
    refusal = {
      status: 409,
      code: 'DRAFT_WAITING',
      message: 'Already waiting.',
    };
    const user = await open();
    const box = screen.getByLabelText(/New text for Returns/);
    await user.type(box, 'A text of more than twenty letters.');
    await user.click(
      screen.getByRole('button', { name: 'Save draft for Returns' }),
    );
    expect(await screen.findByText('Already waiting.')).toBeVisible();
    expect(box).toHaveValue('A text of more than twenty letters.');
  });

  it('leaves the desk when the session has ended', async () => {
    refusal = { status: 401, code: 'AUTH_REQUIRED', message: 'Sign in.' };
    versions = [draft];
    const user = await open();
    await user.click(
      screen.getByRole('button', { name: 'Withdraw Returns desk-2' }),
    );
    expect(ended).toHaveBeenCalledOnce();
  });
});
