import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { check, runs } from '../inspector/compare';
import type { InspectorEvent, Snapshot } from '../inspector/compare';
import { SCENARIOS } from '../inspector/scenarios';
import SupportInspectorPage from '../pages/SupportInspector';

const shop = vi.hoisted(() => ({
  base: '/merchants/juniper',
  slug: 'juniper',
  merchant: { id: 'merchant-juniper', slug: 'juniper', name: 'Juniper Demo' },
  user: { id: 'customer-a', kind: 'customer' },
  mutate: vi.fn(),
}));
vi.mock('../shop', () => ({ useShop: () => shop }));

let sequence = 0;
function event(
  run: number,
  stage: string,
  status: string,
  details: Record<string, unknown> = {},
  extra: Partial<InspectorEvent> = {},
): InspectorEvent {
  sequence += 1;
  return {
    sequence,
    run,
    scenario_id: 'OA-14',
    conversation_id: 'conversation-1',
    at: '2026-12-14T12:00:00Z',
    elapsed_ms: sequence,
    stage,
    status,
    source: 'recorded',
    summary: `${stage} ${status}`,
    details,
    ...extra,
  };
}

// The events the backend records for "I want to speak to a human".
function humanRun(run: number, reason = 'customer_requested_human') {
  return [
    event(run, 'message', 'received', {
      message: 'I want to speak to a human',
    }),
    event(run, 'intent', 'completed', { intent: 'general' }),
    event(run, 'route', 'completed', { specialists: ['support'] }),
    event(run, 'guardrail', 'escalated', { reason }, { source: 'derived' }),
    event(run, 'response', 'completed', {
      reply: 'You asked for human review. … Review request ESC-1 is recorded.',
    }),
    event(run, 'saved', 'completed'),
  ];
}
const expected = SCENARIOS.find((item) => item.id === 'OA-14')!.expected!;

describe('comparing a run with its expected outcome', () => {
  it('matches when every expected field agrees', () => {
    expect(check(humanRun(1), 'OA-14', expected)).toMatchObject({
      verdict: 'MATCHES EXPECTED',
      differences: [],
    });
  });

  it('names each difference', () => {
    const result = check(humanRun(1, 'policy_unavailable'), 'OA-14', expected);
    expect(result).toMatchObject({
      verdict: 'DIFFERS',
      differences: [
        'Reason: expected customer_requested_human, got policy_unavailable',
      ],
    });
  });

  it('uses only the newest run of that scenario', () => {
    const events = [...humanRun(1, 'policy_unavailable'), ...humanRun(2)];
    expect(check(events, 'OA-14', expected)).toMatchObject({
      verdict: 'MATCHES EXPECTED',
      run: 2,
    });
  });

  it('is NOT RUN without a tagged run, and RUNNING until the save result arrives', () => {
    expect(check(humanRun(1), 'OA-02', expected).verdict).toBe('NOT RUN');
    expect(check(humanRun(1).slice(0, 3), 'OA-14', expected).verdict).toBe(
      'RUNNING',
    );
  });

  it('reports a failed request and the step where it failed', () => {
    const events = [
      event(1, 'message', 'received'),
      event(1, 'request', 'failed', { code: 'REQUEST_CONFLICT' }),
      event(1, 'saved', 'failed'),
    ];
    const result = check(events, 'OA-14', expected);
    expect(result).toMatchObject({ verdict: 'DIFFERS' });
    if (result.verdict !== 'DIFFERS') return;
    expect(result.failedAt).toBe('request: request failed');
    expect(result.differences).toContain(
      'Saved: nothing from this request was saved',
    );
  });

  it('groups events by run, newest first', () => {
    expect(
      runs([...humanRun(1), ...humanRun(2)]).map((item) => item.run),
    ).toEqual([2, 1]);
  });
});

let snapshot: Snapshot;
let inspectorOff: boolean;

beforeEach(() => {
  sequence = 0;
  inspectorOff = false;
  snapshot = {
    environment_notice: 'Development inspector: test data only',
    execution_mode: 'deterministic_simulation',
    timeline_id: 'timeline-1',
    scenario_id: null,
    events: [],
    events_dropped: 0,
    not_exposed: ['Model reasoning or chain-of-thought.'],
  };
  shop.user = { id: 'customer-a', kind: 'customer' };
  sessionStorage.clear();
  shop.mutate.mockReset();
  shop.mutate.mockImplementation(async (...[, method, body]) => {
    if (method === 'PUT') snapshot = { ...snapshot, ...body };
    if (method === 'DELETE')
      snapshot = { ...snapshot, events: [], timeline_id: 'timeline-cleared' };
    return method === 'DELETE' ? undefined : snapshot;
  });
  vi.stubGlobal(
    'fetch',
    vi.fn(async () =>
      inspectorOff
        ? Response.json(
            { error: { code: 'UNAVAILABLE', message: 'Unavailable.' } },
            { status: 404 },
          )
        : Response.json(snapshot),
    ),
  );
});

function showInspector() {
  return render(
    <MemoryRouter>
      <SupportInspectorPage />
    </MemoryRouter>,
  );
}

async function chooseScenario(id: string) {
  const list = await screen.findByRole('navigation', { name: 'Scenarios' });
  await userEvent.click(
    within(list).getByRole('button', { name: new RegExp(`^${id}`) }),
  );
}

async function exported() {
  const created: Blob[] = [];
  vi.stubGlobal('URL', {
    ...URL,
    createObjectURL: (blob: Blob) => {
      created.push(blob);
      return 'blob:evidence';
    },
    revokeObjectURL: () => {},
  });
  const click = vi
    .spyOn(HTMLAnchorElement.prototype, 'click')
    .mockImplementation(() => {});
  await userEvent.click(
    await screen.findByRole('button', { name: 'Export evidence' }),
  );
  expect(click).toHaveBeenCalled();
  return JSON.parse(await created[0].text());
}

describe('the development inspector page', () => {
  it('says plainly when the backend has the inspector switched off', async () => {
    inspectorOff = true;
    showInspector();
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'SUPPORT_INSPECTOR=true',
    );
  });

  it('marks itself as development-only and explains the mode', async () => {
    showInspector();
    expect(
      await screen.findByText(/Development inspector · test data only/),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/No language model is connected/),
    ).toBeInTheDocument();
    expect(
      screen.getByText('Model reasoning or chain-of-thought.'),
    ).toBeInTheDocument();
  });

  it('tags new messages with the chosen scenario through the API', async () => {
    showInspector();
    await chooseScenario('OA-14');
    await userEvent.click(
      screen.getByRole('button', { name: 'Tag new messages as OA-14' }),
    );
    expect(shop.mutate).toHaveBeenCalledWith(
      '/support/inspector/scenario',
      'PUT',
      { scenario_id: 'OA-14' },
    );
    expect(
      await screen.findByText('New messages are being tagged OA-14.'),
    ).toBeInTheDocument();
  });

  it('shows new events as they arrive, without a reload', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      showInspector();
      expect(await screen.findByText(/No messages yet/)).toBeInTheDocument();
      snapshot = { ...snapshot, events: humanRun(1) };
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1600);
      });
      expect(
        await screen.findByRole('heading', { name: 'Run 1 · OA-14 · Saved' }),
      ).toBeInTheDocument();
      expect(screen.getByText('customer_requested_human')).toBeInTheDocument();
      expect(
        screen.getByText('Derived from the recorded outcome'),
      ).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it('allows PASS only after the newest run matches', async () => {
    snapshot = { ...snapshot, events: humanRun(1, 'policy_unavailable') };
    showInspector();
    await chooseScenario('OA-14');
    expect(await screen.findByText('DIFFERS')).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'PASS' })).toBeDisabled();
    await userEvent.click(screen.getByRole('radio', { name: 'FAIL' }));
    expect(screen.getByRole('radio', { name: 'FAIL' })).toBeChecked();
  });

  it('lets the owner record PASS for a matching run and keeps it on reload', async () => {
    snapshot = { ...snapshot, events: humanRun(1) };
    const { unmount } = showInspector();
    await chooseScenario('OA-14');
    expect(await screen.findByText('MATCHES EXPECTED')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('radio', { name: 'PASS' }));
    unmount();

    showInspector();
    await chooseScenario('OA-14');
    expect(await screen.findByRole('radio', { name: 'PASS' })).toBeChecked();
  });

  it('flags a verdict as out of date when a newer run exists, on the page and in the export', async () => {
    snapshot = { ...snapshot, events: humanRun(1) };
    const first = showInspector();
    await chooseScenario('OA-14');
    await userEvent.click(await screen.findByRole('radio', { name: 'PASS' }));
    expect(screen.queryByText(/out of date/)).toBeNull();
    first.unmount();

    snapshot = {
      ...snapshot,
      events: [...humanRun(1), ...humanRun(2, 'policy_unavailable')],
    };
    showInspector();
    await chooseScenario('OA-14');
    expect(await screen.findByRole('status')).toHaveTextContent(
      'Your PASS is out of date: it was recorded for run 1, and the newest run is 2.',
    );
    const { scenarios } = await exported();
    expect(
      scenarios.find((item: { id: string }) => item.id === 'OA-14'),
    ).toMatchObject({
      owner_verdict: 'PASS',
      owner_verdict_run: 1,
      owner_verdict_out_of_date: true,
    });

    await userEvent.click(screen.getByRole('radio', { name: 'FAIL' }));
    expect(screen.queryByText(/out of date/)).toBeNull();
  });

  it('does not let a PASS from an erased timeline match a new run with the same number', async () => {
    snapshot = { ...snapshot, events: humanRun(1) };
    const first = showInspector();
    await chooseScenario('OA-14');
    await userEvent.click(await screen.findByRole('radio', { name: 'PASS' }));
    expect(screen.queryByText(/earlier timeline was erased/)).toBeNull();
    first.unmount();

    snapshot = {
      ...snapshot,
      timeline_id: 'timeline-2',
      events: humanRun(1, 'policy_unavailable'),
    };
    showInspector();
    await chooseScenario('OA-14');
    expect(
      await screen.findByText(/Your PASS is out of date/),
    ).toHaveTextContent('an earlier timeline');
    expect(screen.getByText(/earlier timeline was erased/)).toBeInTheDocument();
    const evidence = await exported();
    expect(evidence).toMatchObject({
      timeline_id: 'timeline-2',
      earlier_timeline_erased: true,
    });
    expect(
      evidence.scenarios.find((item: { id: string }) => item.id === 'OA-14'),
    ).toMatchObject({ owner_verdict: 'PASS', owner_verdict_out_of_date: true });

    await userEvent.click(screen.getByRole('button', { name: 'I understand' }));
    expect(screen.queryByText(/earlier timeline was erased/)).toBeNull();
  });

  it('says that a PASS has lost its events when there is no newer run', async () => {
    snapshot = { ...snapshot, events: humanRun(1) };
    const first = showInspector();
    await chooseScenario('OA-14');
    await userEvent.click(await screen.findByRole('radio', { name: 'PASS' }));
    expect(screen.queryByText(/events erased/)).toBeNull();
    const before = await exported();
    expect(
      before.scenarios.find((item: { id: string }) => item.id === 'OA-14'),
    ).toMatchObject({ owner_verdict_events_erased: false });
    first.unmount();

    snapshot = { ...snapshot, timeline_id: 'timeline-2', events: [] };
    showInspector();
    await chooseScenario('OA-14');
    expect(await screen.findByRole('status')).toHaveTextContent(
      'The events behind your PASS were erased',
    );
    expect(
      screen.getByText(/New messages are no longer tagged/),
    ).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'I understand' }));
    expect(screen.getByText(/PASS \(events erased\)/)).toBeInTheDocument();
    const { scenarios } = await exported();
    expect(
      scenarios.find((item: { id: string }) => item.id === 'OA-14'),
    ).toMatchObject({
      owner_verdict: 'PASS',
      owner_verdict_out_of_date: false,
      owner_verdict_events_erased: true,
    });
    expect(
      scenarios.find((item: { id: string }) => item.id === 'OA-02'),
    ).toMatchObject({
      owner_verdict: 'NOT RUN',
      owner_verdict_events_erased: false,
    });
  });

  it('does not report an erased timeline after the owner clears it', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      snapshot = { ...snapshot, events: humanRun(1) };
      showInspector();
      fireEvent.click(
        await screen.findByRole('button', { name: 'Clear timeline' }),
      );
      await act(() => vi.advanceTimersByTimeAsync(3200));
      expect(screen.getByText(/No messages yet/)).toBeInTheDocument();
      expect(screen.queryByText(/earlier timeline was erased/)).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it('warns when old events were dropped and before the server is stopped', async () => {
    snapshot = { ...snapshot, events: humanRun(40), events_dropped: 12 };
    showInspector();
    expect(
      await screen.findByText(/oldest 12 events were dropped/),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Export before you stop the server/),
    ).toBeInTheDocument();
  });

  it('does not call a repeated request saved', async () => {
    snapshot = {
      ...snapshot,
      events: [
        event(3, 'message', 'received'),
        event(3, 'request', 'completed'),
        event(3, 'saved', 'completed'),
      ],
    };
    showInspector();
    expect(
      await screen.findByRole('heading', {
        name: 'Run 3 · OA-14 · Repeat: nothing new saved',
      }),
    ).toBeInTheDocument();
  });

  it('does not show one customer’s verdicts to the next', async () => {
    snapshot = { ...snapshot, events: humanRun(1) };
    const { unmount } = showInspector();
    await chooseScenario('OA-14');
    await userEvent.click(await screen.findByRole('radio', { name: 'PASS' }));
    unmount();

    shop.user = { id: 'customer-b', kind: 'customer' };
    snapshot = { ...snapshot, events: [] };
    showInspector();
    await chooseScenario('OA-14');
    expect(await screen.findByRole('radio', { name: 'NOT RUN' })).toBeChecked();
  });

  it('lets manual scenarios be judged without an automatic check', async () => {
    showInspector();
    await chooseScenario('OA-17');
    expect(await screen.findByText(/Owner judgement/)).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'PASS' })).toBeEnabled();
  });

  it('exports the evidence as a JSON file', async () => {
    snapshot = { ...snapshot, events: humanRun(1) };
    showInspector();
    const evidence = await exported();
    const human = evidence.scenarios.find(
      (item: { id: string }) => item.id === 'OA-14',
    );
    expect(human.engineering_check.verdict).toBe('MATCHES EXPECTED');
    expect(human.events).toHaveLength(6);
    expect(evidence.not_exposed).toEqual([
      'Model reasoning or chain-of-thought.',
    ]);
  });

  it('clears the timeline through the API', async () => {
    snapshot = { ...snapshot, events: humanRun(1) };
    showInspector();
    await screen.findByRole('heading', { name: /Run 1/ });
    await userEvent.click(
      screen.getByRole('button', { name: 'Clear timeline' }),
    );
    expect(shop.mutate).toHaveBeenCalledWith(
      '/support/inspector/events',
      'DELETE',
    );
    await waitFor(() =>
      expect(screen.queryByRole('heading', { name: /Run 1/ })).toBeNull(),
    );
  });
});
