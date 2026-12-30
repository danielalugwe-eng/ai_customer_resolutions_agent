import { useEffect, useRef, useState } from 'react';
import { api, errorMessage } from '../api';
import { ErrorState, LoadingState, Notice, PriceDisplay } from '../components';
import { useShop } from '../shop';

interface ReturnRow {
  id: string;
  name: string;
  quantity: number;
  amount_minor: number;
  returned_at: string | null;
  can_return: boolean;
  reason: string | null;
}

interface ReturnRules {
  order_reference: string;
  status: string;
  policy_version: string | null;
  return_limit_minor: number;
  last_return_day: string | null;
  rules: string;
  items: ReturnRow[];
}

const MIN_REASON = 10;
const MAX_REASON = 300;

// Lets the customer ask to return one delivered item. Two steps: the item and a reason, then a
// confirmation. Nothing changes until the second step. The shop's rules decide at once; a refund
// still needs the shop team's yes.
export function ItemReturn({
  orderId,
  currency,
  onChanged,
}: {
  orderId: string;
  currency: string;
  onChanged?: () => void;
}) {
  const { base, mutate } = useShop();
  const [rules, setRules] = useState<ReturnRules | null>(null);
  const [error, setError] = useState('');
  const [chosen, setChosen] = useState<ReturnRow | null>(null);
  const [reason, setReason] = useState('');
  const [confirmed, setConfirmed] = useState(false);
  const [pending, setPending] = useState(false);
  const [done, setDone] = useState('');
  const live = useRef(true);

  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    setError('');
    api<ReturnRules>(`${base}/orders/${encodeURIComponent(orderId)}/returns`)
      .then((result) => {
        if (active) setRules(result);
      })
      .catch((reason: unknown) => {
        if (active) setError(errorMessage(reason));
      });
    return () => {
      active = false;
    };
  }, [base, orderId]);

  const text = reason.trim();
  const canSend =
    confirmed &&
    text.length >= MIN_REASON &&
    text.length <= MAX_REASON &&
    !pending;

  async function sendReturn(item: ReturnRow) {
    setPending(true);
    setError('');
    setDone('');
    try {
      const updated = await mutate<ReturnRules>(
        `/orders/${encodeURIComponent(orderId)}/items/${encodeURIComponent(item.id)}/return`,
        'POST',
        { confirmed: true, reason: text },
      );
      if (!live.current) return;
      setRules(updated);
      onChanged?.();
      setChosen(null);
      setReason('');
      setConfirmed(false);
      setDone(
        `Your return of ${item.name} was approved. The shop team checks the item and the refund of its price, and sends you a message with the decision.`,
      );
    } catch (failure) {
      if (live.current) setError(errorMessage(failure));
    } finally {
      if (live.current) setPending(false);
    }
  }

  return (
    <section
      className="surface order-return"
      aria-labelledby="return-one-heading"
    >
      <h2 id="return-one-heading">Return one item</h2>
      {error && <ErrorState message={error} />}
      {!rules ? (
        !error && <LoadingState label="Checking what can be returned…" />
      ) : (
        <>
          <p className="small muted">{rules.rules}</p>
          {done && <Notice>{done}</Notice>}
          <ul className="message-list">
            {rules.items.map((item) => (
              <li key={item.id}>
                <h3>{item.name}</h3>
                <p className="small">
                  {item.quantity} ·{' '}
                  <PriceDisplay
                    amount={item.amount_minor}
                    currency={currency}
                  />
                </p>
                {item.returned_at ? (
                  <p className="small">Return approved.</p>
                ) : item.can_return ? (
                  <button
                    className="button secondary"
                    disabled={pending}
                    onClick={() => {
                      setChosen(item);
                      setReason('');
                      setConfirmed(false);
                      setDone('');
                    }}
                  >
                    Return {item.name}
                  </button>
                ) : (
                  <p className="small muted">{item.reason}</p>
                )}
              </li>
            ))}
          </ul>
          {chosen && (
            <div className="surface" role="group" aria-label="Confirm return">
              <p>
                Only <strong>{chosen.name}</strong> will be returned. The rest
                of order {rules.order_reference} stays as it is.
              </p>
              <label>
                Why are you returning it? ({MIN_REASON} to {MAX_REASON}{' '}
                characters)
                <textarea
                  value={reason}
                  maxLength={MAX_REASON}
                  rows={3}
                  onChange={(event) => setReason(event.target.value)}
                />
              </label>
              <label className="checkbox-label">
                <input
                  type="checkbox"
                  checked={confirmed}
                  onChange={(event) => setConfirmed(event.target.checked)}
                />{' '}
                I confirm I want to return this one item.
              </label>
              <div>
                <button
                  className="button"
                  disabled={!canSend}
                  onClick={() => sendReturn(chosen)}
                >
                  Send return request
                </button>{' '}
                <button
                  className="button secondary"
                  disabled={pending}
                  onClick={() => setChosen(null)}
                >
                  Keep it
                </button>
              </div>
            </div>
          )}
        </>
      )}
    </section>
  );
}
