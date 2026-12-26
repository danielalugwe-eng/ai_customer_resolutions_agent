import type { Expected } from './scenarios';

export interface InspectorEvent {
  sequence: number;
  run: number;
  scenario_id: string | null;
  conversation_id: string;
  at: string;
  elapsed_ms: number;
  stage: string;
  status: string;
  source: 'recorded' | 'derived';
  summary: string;
  details: Record<string, unknown>;
}

export interface Snapshot {
  environment_notice: string;
  execution_mode: string;
  /** Changes when a timeline is cleared, expires or is lost in a restart. */
  timeline_id: string;
  scenario_id: string | null;
  events: InspectorEvent[];
  events_dropped: number;
  not_exposed: string[];
}

export type Check =
  | { verdict: 'NOT RUN' }
  | { verdict: 'RUNNING'; run: number }
  | {
      verdict: 'MATCHES EXPECTED' | 'DIFFERS';
      run: number;
      differences: string[];
      failedAt: string | null;
    };

/** Events grouped by run, newest run first. */
export function runs(events: InspectorEvent[]) {
  const grouped = new Map<number, InspectorEvent[]>();
  for (const event of events)
    grouped.set(event.run, [...(grouped.get(event.run) ?? []), event]);
  return [...grouped.entries()]
    .sort(([a], [b]) => b - a)
    .map(([run, items]) => ({ run, events: items }));
}

const list = (value: unknown) => (Array.isArray(value) ? value : []);
const shown = (value: unknown) =>
  value === null || value === undefined ? 'none' : String(value);

/** Compares the newest run tagged with a scenario against its expected outcome. */
export function check(
  events: InspectorEvent[],
  scenarioId: string,
  expected: Expected,
): Check {
  const latest = runs(
    events.filter((event) => event.scenario_id === scenarioId),
  )[0];
  if (!latest) return { verdict: 'NOT RUN' };
  const items = latest.events;
  const saved = items.find((event) => event.stage === 'saved');
  if (!saved) return { verdict: 'RUNNING', run: latest.run };

  const failed = items.find((event) => event.status === 'failed');
  const intent = items.find(
    (event) => event.stage === 'intent' && event.status === 'completed',
  );
  const route = items.find((event) => event.stage === 'route');
  const decision = [...items]
    .reverse()
    .find((event) => event.stage === 'guardrail' && event.source === 'derived');
  const reply = items.find((event) => event.stage === 'response');
  const tools = items
    .filter((event) => event.stage === 'tool' && event.status === 'started')
    .map((event) => String(event.details.tool));

  const differences: string[] = [];
  const compare = (name: string, actual: unknown, wanted: unknown) => {
    if (wanted !== undefined && shown(actual) !== shown(wanted))
      differences.push(
        `${name}: expected ${shown(wanted)}, got ${shown(actual)}`,
      );
  };
  compare('Intent', intent?.details.intent, expected.intent);
  compare(
    'Specialists',
    list(route?.details.specialists).join(', '),
    expected.specialists?.join(', '),
  );
  compare('Tools', tools.join(', '), expected.tools?.join(', '));
  compare('Decision', decision?.status, expected.decision);
  if (expected.reason !== undefined)
    compare('Reason', decision?.details.reason, expected.reason);
  for (const text of expected.replyIncludes ?? [])
    if (!String(reply?.details.reply ?? '').includes(text))
      differences.push(`Reply: expected it to include “${text}”`);
  if (saved.status !== 'completed')
    differences.push('Saved: nothing from this request was saved');

  return {
    verdict: differences.length ? 'DIFFERS' : 'MATCHES EXPECTED',
    run: latest.run,
    differences,
    failedAt: failed ? `${failed.stage}: ${failed.summary}` : null,
  };
}
