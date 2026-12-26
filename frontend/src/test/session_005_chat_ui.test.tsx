import { act, fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { SupportPage } from '../pages/Support';
import type { SupportConversation, SupportMessage } from '../types';

const shop = vi.hoisted(() => ({
  base: '/merchants/juniper',
  slug: 'juniper',
  merchant: { id: 'merchant-juniper', slug: 'juniper', name: 'Juniper Demo' },
  user: { id: 'customer-a', kind: 'customer' },
  mutate: vi.fn(),
}));
vi.mock('../shop', () => ({ useShop: () => shop }));

function message(
  id: string,
  role: SupportMessage['role'],
  content: string,
  created_at: string,
): SupportMessage {
  return {
    id,
    reference: `M-${id}`,
    request_id: `request-${id}`,
    sequence: Number(id),
    role,
    content,
    created_at,
    evidence: [],
  };
}

let conversation: SupportConversation;

function show() {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string) =>
      new URL(input, 'http://localhost').pathname.endsWith('/conversations')
        ? Response.json({
            conversations: [conversation],
            limit: 50,
            offset: 0,
            has_more: false,
            execution_mode: 'deterministic_simulation',
          })
        : Response.json(conversation),
    ),
  );
  render(
    <MemoryRouter>
      <SupportPage />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  shop.mutate.mockReset();
  conversation = {
    id: 'conversation-1',
    reference: 'C-1',
    status: 'open',
    created_at: '2026-12-10T09:00:00Z',
    updated_at: '2026-12-10T09:00:00Z',
    execution_mode: 'deterministic_simulation',
    history_limit: 100,
    has_older_messages: false,
    older_before_sequence: null,
    messages: [],
  };
});

describe('customer chat improvements', () => {
  it('fills the composer from a starter suggestion without sending it', async () => {
    show();
    await userEvent.click(
      await screen.findByRole('button', { name: 'Where is my order?' }),
    );
    expect(screen.getByRole('textbox', { name: 'Your message' })).toHaveValue(
      'Where is my order?',
    );
    expect(screen.getByRole('textbox', { name: 'Your message' })).toHaveFocus();
    expect(shop.mutate).not.toHaveBeenCalled();
  });

  it('offers suggestions only in an empty conversation', async () => {
    conversation.messages = [
      message('1', 'customer', 'Hello', '2026-12-10T09:00:00Z'),
    ];
    show();
    await screen.findByText('Hello');
    expect(
      screen.queryByRole('group', { name: 'Example questions' }),
    ).toBeNull();
  });

  it('separates messages from different days and keeps every message readable', async () => {
    conversation.messages = [
      message('1', 'customer', 'First question', '2026-12-09T09:00:00Z'),
      message('2', 'assistant', 'First answer', '2026-12-09T09:00:05Z'),
      message('3', 'customer', 'Next day', '2026-12-10T09:00:00Z'),
    ];
    show();
    const log = await screen.findByRole('log', {
      name: 'Conversation messages',
    });
    expect(within(log).getAllByRole('listitem')).toHaveLength(3);
    const days = log.querySelectorAll('.chat-day');
    expect(days).toHaveLength(2);
    expect(within(log).getByText('Automated assistant')).toBeInTheDocument();
  });

  it('shows a hidden typing indicator while a message is being checked', async () => {
    conversation.messages = [
      message('1', 'customer', 'Hello', '2026-12-10T09:00:00Z'),
    ];
    let finish: (value: SupportConversation) => void = () => {};
    shop.mutate.mockImplementation(
      () =>
        new Promise((resolve) => {
          finish = resolve;
        }),
    );
    show();
    await userEvent.type(
      await screen.findByRole('textbox', { name: 'Your message' }),
      'Where is my order?',
    );
    await userEvent.click(screen.getByRole('button', { name: 'Send message' }));
    const log = screen.getByRole('log', { name: 'Conversation messages' });
    expect(log.querySelector('.chat-typing')).not.toBeNull();
    // The message itself shows at once (Session 018); the dots stay hidden from readers.
    expect(within(log).getAllByRole('listitem')).toHaveLength(2);
    await act(async () => finish(conversation));
    expect(log.querySelector('.chat-typing')).toBeNull();
  });

  it('scrolls to the newest message and offers a way back after scrolling up', async () => {
    conversation.messages = [
      message('1', 'customer', 'Hello', '2026-12-10T09:00:00Z'),
    ];
    show();
    const log = await screen.findByRole('log', {
      name: 'Conversation messages',
    });
    Object.defineProperty(log, 'scrollHeight', { value: 1000 });
    Object.defineProperty(log, 'clientHeight', { value: 200 });
    log.scrollTop = 100;
    fireEvent.scroll(log);
    const jump = await screen.findByRole('button', {
      name: /Jump to latest message/,
    });
    log.scrollTo = vi.fn();
    await userEvent.click(jump);
    expect(log.scrollTo).toHaveBeenCalledWith(
      expect.objectContaining({ top: 1000 }),
    );
  });
});
