import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { StaffSupportPage } from '../pages/StaffSupport';
import { SupportPage } from '../pages/Support';
import type { SupportHandling } from '../types';

const shop = vi.hoisted(() => ({
  base: '/merchants/juniper',
  slug: 'juniper',
  merchant: { id: 'merchant-juniper', slug: 'juniper', name: 'Juniper Demo' },
  user: { id: 'customer-a', kind: 'customer' },
  mutate: vi.fn(),
}));
vi.mock('../shop', () => ({ useShop: () => shop }));

const at = '2026-12-25T09:00:00Z';
let handling: SupportHandling;
let listed: Record<string, unknown>;
let refuse: boolean;
let posts: { path: string; body: Record<string, unknown> | null }[];

const chat = () => ({
  id: 'chat-1',
  reference: 'C-1',
  case_reference: 'ESC-1',
  subject: 'Lamp',
  status: 'escalated',
  handling,
  created_at: at,
  updated_at: at,
  execution_mode: 'deterministic_simulation',
  history_limit: 100,
  has_older_messages: false,
  older_before_sequence: null,
  messages: [],
  private_notes: [],
});

beforeEach(() => {
  handling = 'person';
  listed = {};
  refuse = false;
  posts = [];
  shop.mutate.mockReset();
  vi.stubGlobal('fetch', async (url: string, options: RequestInit = {}) => {
    const path = new URL(url, 'http://localhost').pathname;
    if (options.method === 'POST') {
      posts.push({
        path: path.replace(/.*\/cases/, ''),
        body: options.body ? JSON.parse(options.body as string) : null,
      });
      if (refuse)
        return Response.json(
          { error: { code: 'CUSTOMER_WAITING', message: 'Reply first.' } },
          { status: 409 },
        );
      handling = path.endsWith('/hand-back')
        ? 'assistant'
        : 'waiting_for_customer';
      return Response.json(chat());
    }
    if (path.endsWith('/staff/session'))
      return Response.json({
        user: { id: 'staff-1', display_name: 'Ana' },
        csrf_token: 'csrf',
      });
    if (path.endsWith('/staff/cases'))
      return Response.json({
        has_more: false,
        cases: [
          {
            conversation_id: 'chat-1',
            reference: 'ESC-1',
            subject: 'Lamp',
            status: 'escalated',
            reason: 'customer_requested_human',
            created_at: at,
            assigned_to_me: true,
            needs_takeover: false,
            handling,
            ...listed,
          },
        ],
      });
    if (path.endsWith('/support/conversations'))
      return Response.json({
        conversations: [chat()],
        limit: 50,
        offset: 0,
        has_more: false,
        execution_mode: 'deterministic_simulation',
      });
    return Response.json(chat());
  });
});
afterEach(() => vi.unstubAllGlobals());

describe('who handles a chat', () => {
  it('refreshes the list too when a case is opened', async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <StaffSupportPage />
      </MemoryRouter>,
    );
    const open = await screen.findByRole('button', { name: 'Open case' });
    listed = { subject: 'Changed since the list was loaded' };
    await user.click(open);
    expect(
      await screen.findByText('Changed since the list was loaded'),
    ).toBeVisible();
  });

  it('lets staff ask, shows the wait, and hands the chat back', async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <StaffSupportPage />
      </MemoryRouter>,
    );
    await user.click(await screen.findByRole('button', { name: 'Open case' }));
    expect(await screen.findByText(/You answer this chat/)).toBeVisible();
    await user.type(
      screen.getByLabelText('Reply to customer'),
      'Which colour?',
    );
    await user.click(
      screen.getByRole('button', { name: 'Send and wait for an answer' }),
    );
    expect(await screen.findByText('Waiting for the customer')).toBeVisible();
    expect(posts).toEqual([
      {
        path: '/chat-1/questions',
        body: { content: 'Which colour?', request_id: expect.any(String) },
      },
    ]);
    await waitFor(() =>
      expect(screen.getByLabelText('Reply to customer')).toHaveValue(''),
    );
    await user.click(
      screen.getByRole('button', { name: 'Hand back to the assistant' }),
    );
    expect(
      await screen.findByText(/The assistant answers new messages/),
    ).toBeVisible();
    expect(posts[1]).toEqual({ path: '/chat-1/hand-back', body: null });
    expect(
      screen.queryByRole('button', { name: 'Hand back to the assistant' }),
    ).toBeNull();
    await waitFor(() =>
      expect(
        screen.getByRole('heading', { name: 'ESC-1: Lamp' }),
      ).toHaveFocus(),
    );
  });

  it('sends the same words with the same id from either button', async () => {
    refuse = true;
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <StaffSupportPage />
      </MemoryRouter>,
    );
    await user.click(await screen.findByRole('button', { name: 'Open case' }));
    await user.type(await screen.findByLabelText('Reply to customer'), 'Hi.');
    for (const [count, name] of [
      'Send verified staff reply',
      'Send and wait for an answer',
    ].entries()) {
      await user.click(screen.getByRole('button', { name }));
      expect(await screen.findByText('Reply first.')).toBeVisible();
      expect(posts).toHaveLength(count + 1);
      await waitFor(() =>
        expect(screen.getByRole('button', { name })).toBeEnabled(),
      );
    }
    expect(posts[1].body).toEqual(posts[0].body);
  });

  it('shows a Manager that a customer waits for a colleague', async () => {
    listed = {
      assigned_to_me: false,
      needs_takeover: true,
      with_colleague: true,
      waiting_since: at,
    };
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <StaffSupportPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText('With a colleague')).toBeVisible();
    expect(screen.getByText(/customer is waiting for a person/)).toBeVisible();
    await user.selectOptions(screen.getByLabelText('Show'), [
      'With a colleague (1)',
    ]);
    await user.click(screen.getByRole('button', { name: 'Take over case' }));
    await waitFor(() => expect(posts[0].path).toBe('/chat-1/claim'));
  });

  it.each([
    ['person', /the automated assistant does not answer here/],
    ['waiting_for_customer', /The shop team asked you a question/],
  ] as const)('tells the customer when it is %s', async (who, words) => {
    handling = who;
    render(
      <MemoryRouter>
        <SupportPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText(words)).toBeVisible();
    expect(screen.queryByText(/Saved for human review/)).toBeNull();
  });
});
