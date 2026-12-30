import { useEffect, useRef, useState } from 'react';
import { api, errorMessage } from '../api';
import { ErrorState, LoadingState, Notice, PriceDisplay } from '../components';
import { useShop } from '../shop';

interface CancelRow {
  id: string;
  name: string;
  quantity: number;
  amount_minor: number;
  cancelled_at: string | null;
  can_cancel: boolean;
  reason: string | null;
}

interface CancelRules {
  order_reference: string;
  status: string;
  policy_version: string | null;
  rules: string;
  items: CancelRow[];
}

// Lets the customer cancel one item of an order that has not been sent yet. Two steps:
// first the rules and the item, then a confirmation. Nothing changes until the second step.
export function ItemCancellation({
  orderId,
  currency,
  onChanged,
}: {
  orderId: string;
  currency: string;
  onChanged?: () => void;
}) {
  const { base, mutate } = useShop();
  const [rules, setRules] = useState<CancelRules | null>(null);
  const [error, setError] = useState('');
  const [chosen, setChosen] = useState<CancelRow | null>(null);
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
    api<CancelRules>(
      `${base}/orders/${encodeURIComponent(orderId)}/cancellation`,
    )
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

  async function confirmCancel(item: CancelRow) {
    setPending(true);
    setError('');
    setDone('');
    try {
      const updated = await mutate<CancelRules>(
        `/orders/${encodeURIComponent(orderId)}/items/${encodeURIComponent(item.id)}/cancel`,
        'POST',
        { confirmed: true },
      );
      if (!live.current) return;
      setRules(updated);
      onChanged?.();
      setChosen(null);
      setConfirmed(false);
      setDone(
        `${item.name} was cancelled. The shop team checks the refund of its price and sends you a message with the decision. The rest of your order is unchanged.`,
      );
    } catch (reason) {
      if (live.current) setError(errorMessage(reason));
    } finally {
      if (live.current) setPending(false);
    }
  }

  return (
    <section
      className="surface order-cancel"
      aria-labelledby="cancel-one-heading"
    >
      <h2 id="cancel-one-heading">Cancel one item</h2>
      {error && <ErrorState message={error} />}
      {!rules ? (
        !error && <LoadingState label="Checking what can be cancelled…" />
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
                {item.cancelled_at ? (
                  <p className="small">Cancelled.</p>
                ) : item.can_cancel ? (
                  <button
                    className="button secondary"
                    disabled={pending}
                    onClick={() => {
                      setChosen(item);
                      setConfirmed(false);
                      setDone('');
                    }}
                  >
                    Cancel {item.name}
                  </button>
                ) : (
                  <p className="small muted">{item.reason}</p>
                )}
              </li>
            ))}
          </ul>
          {chosen && (
            <div
              className="surface"
              role="group"
              aria-label="Confirm cancellation"
            >
              <p>
                Only <strong>{chosen.name}</strong> will be cancelled. The rest
                of order {rules.order_reference} stays as it is.
              </p>
              <label className="checkbox-label">
                <input
                  type="checkbox"
                  checked={confirmed}
                  onChange={(event) => setConfirmed(event.target.checked)}
                />{' '}
                I confirm I want to cancel this one item.
              </label>
              <div>
                <button
                  className="button"
                  disabled={!confirmed || pending}
                  onClick={() => confirmCancel(chosen)}
                >
                  Confirm cancellation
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
