import { act, fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../api';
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
  sequence: number,
  role: SupportMessage['role'],
  content: string,
  request_id = `request-${sequence}`,
): SupportMessage {
  return {
    id: `id-${sequence}`,
    reference: `M-${sequence}`,
    request_id,
    sequence,
    role,
    content,
    created_at: '2026-12-10T09:00:00Z',
    evidence: [],
  };
}

let conversation: SupportConversation;
let earlier: SupportConversation;
let release: (() => void) | null;

function show(held = false) {
  const gate = held
    ? new Promise<void>((resolve) => {
        release = resolve;
      })
    : Promise.resolve();
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string) => {
      await gate;
      const url = new URL(input, 'http://localhost');
      if (url.pathname.endsWith('/conversations'))
        return Response.json({
          conversations: [conversation],
          limit: 50,
          offset: 0,
          has_more: false,
          execution_mode: 'deterministic_simulation',
        });
      return Response.json(
        url.searchParams.has('before_sequence') ? earlier : conversation,
      );
    }),
  );
  render(
    <MemoryRouter>
      <SupportPage />
    </MemoryRouter>,
  );
}

function holdSend() {
  const held = {} as {
    resolve: (value: SupportConversation) => void;
    reject: (reason: unknown) => void;
  };
  shop.mutate.mockImplementationOnce(
    () =>
      new Promise((resolve, reject) =>
        Object.assign(held, { resolve, reject }),
      ),
  );
  return held;
}

const log = () => screen.getByRole('log', { name: 'Conversation messages' });
const box = () => screen.getByRole('textbox', { name: 'Your message' });
const row = (text: string) => within(log()).getByText(text).closest('li')!;

async function write(text: string) {
  await userEvent.type(
    await screen.findByRole('textbox', { name: 'Your message' }),
    text,
  );
  await userEvent.click(screen.getByRole('button', { name: 'Send message' }));
}

/** The server's answer: the sent message, saved, and a reply to it. */
function answered(content: string): SupportConversation {
  const { request_id } = shop.mutate.mock.lastCall![2];
  return {
    ...conversation,
    messages: [
      ...conversation.messages,
      message(3, 'customer', content, request_id),
      message(4, 'assistant', 'It is on the way.', request_id),
    ],
  };
}

beforeEach(() => {
  shop.mutate.mockReset();
  release = null;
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
    messages: [
      message(1, 'customer', 'Hello'),
      message(2, 'assistant', 'Hi there'),
    ],
  };
});

describe('sending a message', () => {
  it('shows it at once and keeps the same bubble when it is saved', async () => {
    const held = holdSend();
    show();
    await write('Where is it?');
    const sent = row('Where is it?');
    expect(sent).toHaveTextContent('Sending…');
    expect(box()).toHaveValue('');
    expect(shop.mutate.mock.lastCall![2]).toEqual({
      request_id: expect.any(String),
      content: 'Where is it?',
    });

    await act(async () => held.resolve(answered('Where is it?')));
    // The same element: a second one would play the entrance again.
    expect(row('Where is it?')).toBe(sent);
    expect(sent).not.toHaveTextContent('Sending…');
    expect(sent).toHaveTextContent('Message reference: M-3');
  });

  it('shows the first message of an empty conversation with the waiting dots', async () => {
    conversation.messages = [];
    holdSend();
    show();
    await write('First');
    expect(row('First')).toHaveTextContent('Sending…');
    expect(log().querySelector('.chat-typing')).not.toBeNull();
  });

  it('says it is not confirmed after a lost answer, and retries the same message', async () => {
    const held = holdSend();
    show();
    await write('Where is it?');
    const first = shop.mutate.mock.lastCall![2];
    await act(async () => held.reject(new Error('Network lost')));
    expect(row('Where is it?')).toHaveTextContent('Not confirmed yet');
    expect(log().querySelector('.chat-typing')).toBeNull();
    expect(box()).toHaveValue('Where is it?');

    const again = holdSend();
    await userEvent.click(
      screen.getByRole('button', { name: 'Retry same message' }),
    );
    expect(shop.mutate.mock.lastCall![2]).toEqual(first);
    expect(row('Where is it?')).toHaveTextContent('Sending…');
    await act(async () => again.resolve(answered('Where is it?')));
    expect(within(log()).getAllByText('Where is it?')).toHaveLength(1);
  });

  it('shows a message once when a refresh finds it saved without a reply', async () => {
    const held = holdSend();
    show();
    await write('Where is it?');
    const { request_id } = shop.mutate.mock.lastCall![2];
    await act(async () => held.reject(new Error('Network lost')));
    conversation = {
      ...conversation,
      messages: [
        ...conversation.messages,
        message(3, 'customer', 'Where is it?', request_id),
      ],
    };
    await userEvent.click(
      screen.getByRole('button', { name: 'Refresh conversation' }),
    );
    await screen.findByText('Message reference: M-3');
    expect(within(log()).getAllByText('Where is it?')).toHaveLength(1);
    expect(within(log()).queryByText('Not confirmed yet')).toBeNull();
  });

  it('takes a refused message out of the chat and gives the text back', async () => {
    const held = holdSend();
    show();
    await write('Where is it?');
    await act(async () =>
      held.reject(new ApiError(422, 'INVALID', 'That was refused.')),
    );
    expect(within(log()).queryByText('Where is it?')).toBeNull();
    expect(box()).toHaveValue('Where is it?');
    expect(screen.getByRole('alert')).toHaveTextContent('That was refused.');
  });
});

describe('message entrance', () => {
  it('marks only messages that arrive after opening', async () => {
    const held = holdSend();
    show();
    await screen.findByText('Hello');
    expect(log().querySelectorAll('.arriving')).toHaveLength(0);
    await write('Where is it?');
    await act(async () => held.resolve(answered('Where is it?')));
    expect(row('It is on the way.')).toHaveClass('arriving');
    expect(row('Hello')).not.toHaveClass('arriving');
  });

  it('does not mark older messages loaded on request', async () => {
    conversation.has_older_messages = true;
    conversation.older_before_sequence = 1;
    earlier = {
      ...conversation,
      has_older_messages: false,
      older_before_sequence: null,
      messages: [message(0, 'customer', 'Much earlier')],
    };
    show();
    await userEvent.click(
      await screen.findByRole('button', { name: 'Load earlier messages' }),
    );
    await screen.findByText('Much earlier');
    expect(log().querySelectorAll('.arriving')).toHaveLength(0);
  });
});

describe('scrolling', () => {
  async function scrollUp() {
    await screen.findByText('Hello');
    Object.defineProperty(log(), 'scrollHeight', { value: 1000 });
    Object.defineProperty(log(), 'clientHeight', { value: 200 });
    log().scrollTop = 100;
    fireEvent.scroll(log());
  }

  async function refreshWithNews() {
    conversation = {
      ...conversation,
      messages: [...conversation.messages, message(3, 'staff', 'News')],
    };
    await userEvent.click(
      screen.getByRole('button', { name: 'Refresh conversation' }),
    );
    await screen.findByText('News');
  }

  it('leaves someone reading older messages where they are', async () => {
    show();
    await scrollUp();
    await refreshWithNews();
    expect(log().scrollTop).toBe(100);
    expect(
      screen.getByRole('button', { name: /Jump to latest message/ }),
    ).toBeInTheDocument();
  });

  it('follows new messages for someone at the bottom', async () => {
    show();
    await scrollUp();
    log().scrollTop = 780;
    fireEvent.scroll(log());
    await refreshWithNews();
    expect(log().scrollTop).toBe(1000);
  });

  it('goes to the bottom for your own message', async () => {
    holdSend();
    show();
    await scrollUp();
    await write('Where is it?');
    expect(log().scrollTop).toBe(1000);
  });
});

describe('loading', () => {
  it('shows skeletons, not an empty page, until conversations arrive', async () => {
    show(true);
    expect(screen.getByText('Finding your conversations…')).toBeInTheDocument();
    expect(document.querySelectorAll('.skeleton')).toHaveLength(2);
    expect(screen.queryByText("Let's work through it together.")).toBeNull();
    await act(async () => release!());
    await screen.findByText('Hello');
    expect(document.querySelector('.skeleton')).toBeNull();
  });
});
