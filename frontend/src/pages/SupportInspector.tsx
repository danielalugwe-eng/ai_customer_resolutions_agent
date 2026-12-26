import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { ApiError, api, errorMessage } from '../api';
import { ErrorState, LoadingState, PageHeading } from '../components';
import { check, runs } from '../inspector/compare';
import type { Check, InspectorEvent, Snapshot } from '../inspector/compare';
import { SCENARIOS } from '../inspector/scenarios';
import type { Scenario } from '../inspector/scenarios';
import { useShop } from '../shop';

type Verdict = 'PASS' | 'FAIL' | 'BLOCKED' | 'NOT RUN';
type Verdicts = Record<
  string,
  { verdict: Verdict; note: string; run?: number; timeline?: string }
>;

const POLL_MS = 1500;
const MODES: Record<string, string> = {
  deterministic_simulation:
    'Rule-based simulation: no AI model is connected, so no model name or token use exists to show.',
  ollama_local: 'Local Ollama model interprets the message.',
  openai_disabled: 'Online model inference is disabled.',
  openai_mock: 'Test-only mocked model responses (not a real model).',
};
const STAGES: Record<string, string> = {
  message: 'Message',
  request: 'Request',
  intent: 'Intent',
  route: 'Routing',
  specialist: 'Specialist',
  tool: 'Tool',
  guardrail: 'Guardrail',
  escalation: 'Escalation',
  response: 'Response',
  saved: 'Saved',
};

function detail(value: unknown): string {
  if (Array.isArray(value)) return value.length ? value.join(', ') : 'none';
  if (value && typeof value === 'object') return JSON.stringify(value);
  if (value === null || value === undefined) return 'none';
  return String(value);
}

function runOutcome(events: InspectorEvent[]) {
  const saved = events.find((event) => event.stage === 'saved');
  if (!saved) return 'In progress';
  if (saved.status !== 'completed') return 'Failed: nothing saved';
  if (events.some((event) => event.stage === 'request'))
    return 'Repeat: nothing new saved';
  return 'Saved';
}

const runOf = (result: Check | null) =>
  result && 'run' in result ? result.run : undefined;

/** A verdict is about one run. A newer run of the same scenario needs a new verdict. */
function outOfDate(
  owner: Verdicts[string] | undefined,
  result: Check | null,
  timeline: string,
) {
  const newest = runOf(result);
  return (
    owner !== undefined &&
    owner.verdict !== 'NOT RUN' &&
    newest !== undefined &&
    (owner.run !== newest || owner.timeline !== timeline)
  );
}

/** The events a verdict was based on are gone: cleared, expired, dropped or lost in a restart. */
function eventsErased(
  owner: Verdicts[string] | undefined,
  { events, timeline_id }: Snapshot,
) {
  return (
    owner !== undefined &&
    owner.verdict !== 'NOT RUN' &&
    (owner.timeline !== timeline_id ||
      (owner.run !== undefined &&
        !events.some((event) => event.run === owner.run)))
  );
}

function EventRow({ event }: { event: InspectorEvent }) {
  const entries = Object.entries(event.details);
  return (
    <li className={`inspector-event status-${event.status}`}>
      <div className="inspector-event-head">
        <time dateTime={event.at}>
          {new Date(event.at).toLocaleTimeString()}
        </time>
        <span className="muted">+{event.elapsed_ms.toFixed(1)} ms</span>
        <strong>{STAGES[event.stage] ?? event.stage}</strong>
        <span className={`inspector-pill ${event.status}`}>{event.status}</span>
        <span className="inspector-source">
          {event.source === 'derived'
            ? 'Derived from the recorded outcome'
            : 'Recorded as it happened'}
        </span>
      </div>
      <p>{event.summary}</p>
      {entries.length > 0 && (
        <dl>
          {entries.map(([key, value]) => (
            <div key={key}>
              <dt>{key.replaceAll('_', ' ')}</dt>
              <dd>{detail(value)}</dd>
            </div>
          ))}
        </dl>
      )}
    </li>
  );
}

function CheckPanel({
  scenario,
  result,
}: {
  scenario: Scenario;
  result: Check | null;
}) {
  if (!scenario.expected)
    return (
      <p className="inspector-check manual">
        <strong>Owner judgement.</strong> {scenario.manual}
      </p>
    );
  if (!result || result.verdict === 'NOT RUN')
    return (
      <p className="inspector-check">
        <strong>NOT RUN.</strong> Select this scenario, then send its message in
        the customer chat.
      </p>
    );
  if (result.verdict === 'RUNNING')
    return (
      <p className="inspector-check">
        <strong>Run {result.run} in progress…</strong>
      </p>
    );
  return (
    <div
      className={`inspector-check ${result.verdict === 'DIFFERS' ? 'differs' : 'matches'}`}
    >
      <p>
        <strong>{result.verdict}</strong> (run {result.run})
      </p>
      {result.failedAt && <p>Failed at {result.failedAt}</p>}
      {result.differences.length > 0 && (
        <ul>
          {result.differences.map((text) => (
            <li key={text}>{text}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

function InspectorWorkspace() {
  const { base, slug, merchant, mutate, user } = useShop();
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [off, setOff] = useState(false);
  const [error, setError] = useState('');
  const [actionError, setActionError] = useState('');
  const [updated, setUpdated] = useState<Date | null>(null);
  const [selected, setSelected] = useState(SCENARIOS[0].id);
  const storageKey = `owner-verdicts:${base}:${user?.id}`;
  const [verdicts, setVerdicts] = useState<Verdicts>(() =>
    JSON.parse(sessionStorage.getItem(storageKey) ?? '{}'),
  );
  // The timeline this page last showed. A different one means events were lost.
  const timelineKey = `inspector-timeline:${base}:${user?.id}`;
  const [known, setKnown] = useState(() => sessionStorage.getItem(timelineKey));
  const clearing = useRef(false);
  const live = useRef(true);

  const remember = useCallback(
    (timeline: string) => {
      sessionStorage.setItem(timelineKey, timeline);
      setKnown(timeline);
    },
    [timelineKey],
  );
  const accept = useCallback(
    (next: Snapshot) => {
      const last = sessionStorage.getItem(timelineKey);
      if (!last || (clearing.current && last !== next.timeline_id)) {
        clearing.current = false;
        remember(next.timeline_id);
      }
      setSnapshot(next);
    },
    [remember, timelineKey],
  );

  useEffect(() => {
    live.current = true;
    let timer = 0;
    async function poll() {
      try {
        const next = await api<Snapshot>(`${base}/support/inspector`);
        if (!live.current) return;
        accept(next);
        setError('');
        setUpdated(new Date());
      } catch (reason) {
        if (!live.current) return;
        if (reason instanceof ApiError && reason.status === 404) {
          setOff(true);
          return;
        }
        setError(errorMessage(reason));
      }
      if (live.current) timer = window.setTimeout(poll, POLL_MS);
    }
    poll();
    return () => {
      live.current = false;
      window.clearTimeout(timer);
    };
  }, [accept, base]);

  function record(id: string, change: Partial<Verdicts[string]>) {
    setVerdicts((current) => {
      const previous = current[id] ?? { verdict: 'NOT RUN', note: '' };
      const next = { ...current, [id]: { ...previous, ...change } };
      sessionStorage.setItem(storageKey, JSON.stringify(next));
      return next;
    });
  }

  async function choose(id: string | null) {
    setActionError('');
    try {
      const next = await mutate<Snapshot>(
        '/support/inspector/scenario',
        'PUT',
        {
          scenario_id: id,
        },
      );
      if (live.current) accept(next);
    } catch (reason) {
      if (live.current) setActionError(errorMessage(reason));
    }
  }

  async function clearTimeline() {
    setActionError('');
    clearing.current = true;
    try {
      await mutate('/support/inspector/events', 'DELETE');
      if (live.current)
        setSnapshot((current) =>
          current ? { ...current, events: [], scenario_id: null } : current,
        );
    } catch (reason) {
      clearing.current = false;
      if (live.current) setActionError(errorMessage(reason));
    }
  }

  function exportEvidence() {
    if (!snapshot) return;
    const { events } = snapshot;
    const evidence = {
      exported_at: new Date().toISOString(),
      notice: snapshot.environment_notice,
      shop: slug,
      execution_mode: snapshot.execution_mode,
      timeline_id: snapshot.timeline_id,
      earlier_timeline_erased: known !== snapshot.timeline_id,
      events_dropped: snapshot.events_dropped,
      not_exposed: snapshot.not_exposed,
      scenarios: SCENARIOS.map((scenario) => {
        const result = scenario.expected
          ? check(events, scenario.id, scenario.expected)
          : null;
        const owner = verdicts[scenario.id];
        return {
          id: scenario.id,
          title: scenario.title,
          owner_verdict: owner?.verdict ?? 'NOT RUN',
          owner_verdict_run: owner?.run ?? null,
          owner_verdict_out_of_date: outOfDate(
            owner,
            result,
            snapshot.timeline_id,
          ),
          owner_verdict_events_erased: eventsErased(owner, snapshot),
          owner_note: owner?.note ?? '',
          engineering_check: result ?? 'owner judgement',
          events: events.filter((event) => event.scenario_id === scenario.id),
        };
      }),
      untagged_events: events.filter((event) => !event.scenario_id),
    };
    const link = document.createElement('a');
    link.href = URL.createObjectURL(
      new Blob([JSON.stringify(evidence, null, 2)], {
        type: 'application/json',
      }),
    );
    link.download = `inspector-evidence-${slug}-${evidence.exported_at.replaceAll(':', '-')}.json`;
    link.click();
    URL.revokeObjectURL(link.href);
  }

  if (off)
    return (
      <section className="container section-space">
        <PageHeading title="Live chat inspector" />
        <ErrorState message="The inspector is switched off. Start the backend in a local or test environment with SUPPORT_INSPECTOR=true; see the owner testing guide." />
      </section>
    );
  if (!snapshot)
    return (
      <section className="container section-space">
        {error ? (
          <ErrorState message={error} />
        ) : (
          <LoadingState label="Connecting to the inspector…" />
        )}
      </section>
    );

  const scenario =
    SCENARIOS.find((item) => item.id === selected) ?? SCENARIOS[0];
  const checks = Object.fromEntries(
    SCENARIOS.map((item) => [
      item.id,
      item.expected ? check(snapshot.events, item.id, item.expected) : null,
    ]),
  );
  const result = checks[scenario.id];
  const owner = verdicts[scenario.id] ?? { verdict: 'NOT RUN', note: '' };
  const passAllowed =
    !scenario.expected || result?.verdict === 'MATCHES EXPECTED';

  return (
    <section className="container section-space inspector">
      <p className="inspector-banner">
        Development inspector · test data only · not part of the customer
        experience
      </p>
      <PageHeading
        eyebrow="Owner acceptance testing"
        title="Live chat inspector"
      >
        <p>
          Shows what the support workflow did for your own account in{' '}
          {merchant.name}. Open the{' '}
          <Link to={`/${slug}/support`} target="_blank" rel="noopener">
            customer chat in a new tab
          </Link>{' '}
          and send the scenario message there.
        </p>
      </PageHeading>
      <p className="small">
        <strong>Mode:</strong>{' '}
        {MODES[snapshot.execution_mode] ?? snapshot.execution_mode}{' '}
        <span className="muted">
          {error
            ? `Connection problem: ${error} Retrying…`
            : updated && `Live · updated ${updated.toLocaleTimeString()}`}
        </span>
      </p>
      {actionError && <ErrorState message={actionError} />}
      <div className="inspector-layout">
        <nav className="surface inspector-scenarios" aria-label="Scenarios">
          <h2>Scenarios</h2>
          <ul>
            {SCENARIOS.map((item) => (
              <li key={item.id}>
                <button
                  className={item.id === selected ? 'selected' : ''}
                  aria-current={item.id === selected ? 'true' : undefined}
                  onClick={() => setSelected(item.id)}
                >
                  <strong>{item.id}</strong> {item.title}
                  <span className="small muted">
                    {verdicts[item.id]?.verdict ?? 'NOT RUN'}
                    {outOfDate(
                      verdicts[item.id],
                      checks[item.id],
                      snapshot.timeline_id,
                    )
                      ? ' (out of date)'
                      : eventsErased(verdicts[item.id], snapshot) &&
                        ' (events erased)'}
                    {checks[item.id] && ` · check: ${checks[item.id]!.verdict}`}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </nav>
        <div className="inspector-main">
          <section className="surface" aria-labelledby="scenario-heading">
            <h2 id="scenario-heading">
              {scenario.id}: {scenario.title}
            </h2>
            <p>
              {snapshot.scenario_id === scenario.id ? (
                <strong>New messages are being tagged {scenario.id}.</strong>
              ) : (
                <button className="button" onClick={() => choose(scenario.id)}>
                  Tag new messages as {scenario.id}
                </button>
              )}{' '}
              {snapshot.scenario_id && (
                <button className="quiet-button" onClick={() => choose(null)}>
                  Stop tagging
                </button>
              )}
            </p>
            {scenario.message && (
              <p>
                Message to send: <code>{scenario.message}</code>
              </p>
            )}
            <p>
              <strong>Expected reply:</strong> {scenario.expectedReply}
            </p>
            <CheckPanel scenario={scenario} result={result} />
            <fieldset className="inspector-verdict">
              <legend>Your result for {scenario.id}</legend>
              {outOfDate(
                verdicts[scenario.id],
                result,
                snapshot.timeline_id,
              ) ? (
                <p role="status">
                  Your {owner.verdict} is out of date: it was recorded for{' '}
                  {owner.run ? `run ${owner.run}` : 'no run'}
                  {owner.timeline !== snapshot.timeline_id &&
                    ' of an earlier timeline'}
                  , and the newest run is {runOf(result)}. Choose a result
                  again.
                </p>
              ) : (
                eventsErased(verdicts[scenario.id], snapshot) && (
                  <p role="status">
                    The events behind your {owner.verdict} were erased, so this
                    page and a new export cannot prove it. Tag and run the
                    scenario again, or keep an export made before.
                  </p>
                )
              )}
              {(['PASS', 'FAIL', 'BLOCKED', 'NOT RUN'] as Verdict[]).map(
                (verdict) => (
                  <label key={verdict}>
                    <input
                      type="radio"
                      name={`verdict-${scenario.id}`}
                      checked={owner.verdict === verdict}
                      disabled={verdict === 'PASS' && !passAllowed}
                      onChange={() =>
                        record(scenario.id, {
                          verdict,
                          run: runOf(result),
                          timeline: snapshot.timeline_id,
                        })
                      }
                    />
                    {verdict}
                  </label>
                ),
              )}
              {!passAllowed && (
                <p className="small muted">
                  PASS becomes available when the newest run matches the
                  expected outcome.
                </p>
              )}
              <label className="inspector-note">
                Notes for this scenario
                <textarea
                  value={owner.note}
                  maxLength={2000}
                  onChange={(event) =>
                    record(scenario.id, { note: event.target.value })
                  }
                />
              </label>
            </fieldset>
          </section>
          <section className="surface" aria-labelledby="timeline-heading">
            <div className="section-heading">
              <h2 id="timeline-heading">Live timeline</h2>
              <div className="button-row">
                <button className="button secondary" onClick={exportEvidence}>
                  Export evidence
                </button>
                <button className="quiet-button" onClick={clearTimeline}>
                  Clear timeline
                </button>
              </div>
            </div>
            <p className="small muted">
              <strong>Export before you stop the server.</strong> Stopping it
              erases this timeline, and your results do not come back when you
              register again.
            </p>
            {known !== snapshot.timeline_id && (
              <p>
                <strong>An earlier timeline was erased.</strong> This happens
                after two hours without activity or when the server restarts.
                Its events are gone from this page; your recorded results and
                notes are still here. New messages are no longer tagged: choose
                the tag again before the next scenario.{' '}
                <button
                  className="quiet-button"
                  onClick={() => remember(snapshot.timeline_id)}
                >
                  I understand
                </button>
              </p>
            )}
            {snapshot.events_dropped > 0 && (
              <p>
                <strong>
                  The oldest {snapshot.events_dropped} events were dropped.
                </strong>{' '}
                The inspector keeps a limited number, so early scenarios may now
                show NOT RUN or DIFFERS. Export regularly.
              </p>
            )}
            {snapshot.events.length === 0 ? (
              <p className="muted">
                No messages yet. Send one in the customer chat; it appears here
                within two seconds.
              </p>
            ) : (
              runs(snapshot.events).map(({ run, events }) => (
                <article className="inspector-run" key={run}>
                  <h3>
                    Run {run}
                    {events[0].scenario_id &&
                      ` · ${events[0].scenario_id}`} · {runOutcome(events)}
                  </h3>
                  <ol>
                    {events.map((event) => (
                      <EventRow event={event} key={event.sequence} />
                    ))}
                  </ol>
                </article>
              ))
            )}
          </section>
          <section className="surface">
            <h2>What this inspector cannot show</h2>
            <ul>
              {snapshot.not_exposed.map((text) => (
                <li key={text}>{text}</li>
              ))}
            </ul>
          </section>
        </div>
      </div>
    </section>
  );
}

export default function SupportInspectorPage() {
  const { base, user } = useShop();
  // A different shop or account gets a fresh inspector with nothing carried over.
  return <InspectorWorkspace key={`${base}:${user?.id}`} />;
}
