import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { ApiError, api, errorMessage } from '../api';
import {
  Attention,
  ErrorState,
  Notice,
  PriceDisplay,
  Skeleton,
} from '../components';
import { useShop } from '../shop';

type Cause = 'change_of_mind' | 'shop_mistake';
type RefundState = 'requested' | 'checked_yes' | 'rejected' | 'paid';

interface Refund {
  refund_id: string;
  order_reference: string;
  order_total_minor: number;
  amount_minor: number;
  state: RefundState;
  cause: Cause;
  reason: string;
  requested_by: string;
  checked_by: string | null;
  check_note: string | null;
  paid_by: string | null;
  older_order: boolean;
  delivered_on: string | null;
  last_return_day: string | null;
  asked_late: boolean;
  can_check: boolean;
  can_pay: boolean;
  item_name?: string | null;
  order_item_id?: string | null;
  can_ask_again?: boolean;
  other_refunds_minor?: number;
}

interface WaitingItem {
  order_item_id: string;
  order_reference: string;
  product_name: string;
  quantity: number;
  amount_minor: number;
  kind: 'cancelled' | 'returned';
  return_reason: string | null;
  other_refunds_minor?: number;
}

interface RefundList {
  is_manager: boolean;
  has_more: boolean;
  refunds: Refund[];
  waiting_items?: WaitingItem[];
  waiting_has_more?: boolean;
}

type Send = (path: string, body: unknown, done: string) => Promise<boolean>;

const STATES: Record<RefundState, string> = {
  requested: 'Waiting for a Manager',
  checked_yes: 'Approved, waiting for payment',
  rejected: 'Refused',
  paid: 'Paid (simulation)',
};
const CAUSES: Record<Cause, string> = {
  change_of_mind: 'The customer changed their mind',
  shop_mistake: 'Our mistake (wrong, broken or late)',
};

// Typed dollars become whole cents without fractions, which computers round.
function toCents(typed: string): number | null {
  const parts = /^(\d{1,7})(?:\.(\d{1,2}))?$/.exec(typed.trim());
  if (!parts) return null;
  const cents =
    Number(parts[1]) * 100 + Number((parts[2] ?? '').padEnd(2, '0'));
  return cents > 0 ? cents : null;
}

// The server sends a calendar day of the shop, so no time zone may move it.
const day = (value: string) =>
  new Date(`${value}T00:00:00Z`).toLocaleDateString(undefined, {
    dateStyle: 'medium',
    timeZone: 'UTC',
  });

function AskForm({ pending, send }: { pending: boolean; send: Send }) {
  const [reference, setReference] = useState('');
  const [amount, setAmount] = useState('');
  const [cause, setCause] = useState<Cause | ''>('');
  const [reason, setReason] = useState('');
  const [amountError, setAmountError] = useState('');
  // Kept until the shop accepts the request, so a lost answer cannot ask twice.
  const [requestId, setRequestId] = useState(() => crypto.randomUUID());

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const cents = toCents(amount);
    if (cents === null) {
      setAmountError('Type an amount in dollars, such as 25 or 25.50.');
      return;
    }
    setAmountError('');
    const sent = await send(
      '',
      {
        order_reference: reference.trim(),
        amount_minor: cents,
        cause,
        reason: reason.trim(),
        request_id: requestId,
      },
      'The refund was asked for. A Manager must check it next.',
    );
    if (!sent) return;
    setReference('');
    setAmount('');
    setCause('');
    setReason('');
    setRequestId(crypto.randomUUID());
  }

  return (
    <form
      className="staff-refund-form"
      onSubmit={submit}
      aria-label="Ask for a refund"
    >
      <h3>Ask for a refund</h3>
      <label>
        Order reference
        <input
          value={reference}
          onChange={(event) => setReference(event.target.value)}
          maxLength={40}
          required
        />
      </label>
      <label>
        Amount in dollars
        <input
          inputMode="decimal"
          value={amount}
          onChange={(event) => setAmount(event.target.value)}
          aria-invalid={amountError ? true : undefined}
          aria-describedby={amountError ? 'refund-amount-error' : undefined}
          required
        />
      </label>
      {amountError && (
        <p id="refund-amount-error" role="alert">
          {amountError}
        </p>
      )}
      <label>
        Why the money goes back
        <select
          value={cause}
          onChange={(event) => setCause(event.target.value as Cause)}
          required
        >
          <option value="">Choose one</option>
          {Object.entries(CAUSES).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <label>
        What happened (10 to 300 characters)
        <textarea
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          minLength={10}
          maxLength={300}
          required
        />
      </label>
      <button className="button" disabled={pending}>
        Ask for this refund
      </button>
    </form>
  );
}

function AskForItem({
  orderReference,
  orderItemId,
  amount,
  reason,
  label,
  pending,
  send,
}: {
  orderReference: string;
  orderItemId: string;
  amount: number;
  reason: string;
  label: string;
  pending: boolean;
  send: Send;
}) {
  // One id for every try, so a repeated click or a lost answer cannot ask twice.
  const [requestId, setRequestId] = useState(() => crypto.randomUUID());

  async function ask() {
    const sent = await send(
      '',
      {
        order_reference: orderReference,
        amount_minor: amount,
        cause: 'change_of_mind',
        reason,
        request_id: requestId,
        order_item_id: orderItemId,
      },
      'The refund was asked for. A Manager must check it next.',
    );
    if (sent) setRequestId(crypto.randomUUID());
  }

  return (
    <button className="button" disabled={pending} onClick={ask}>
      {label}
    </button>
  );
}

function OtherRefunds({ amount }: { amount?: number }) {
  if (!amount) return null;
  return (
    <p>
      Other refunds on this order:{' '}
      <PriceDisplay amount={amount} currency="USD" />. Check that they are not
      for this same item.
    </p>
  );
}

function WaitingCard({
  item,
  pending,
  send,
}: {
  item: WaitingItem;
  pending: boolean;
  send: Send;
}) {
  return (
    <li>
      <h4>
        {item.product_name} · {item.order_reference}
      </h4>
      <p>
        The customer {item.kind} this item. Price for {item.quantity}:{' '}
        <PriceDisplay amount={item.amount_minor} currency="USD" />
      </p>
      {item.return_reason && <p>Their reason: {item.return_reason}</p>}
      {item.kind === 'returned' && (
        <p className="small muted">Check the item before you ask.</p>
      )}
      <OtherRefunds amount={item.other_refunds_minor} />
      <AskForItem
        orderReference={item.order_reference}
        orderItemId={item.order_item_id}
        amount={item.amount_minor}
        reason={`The customer ${item.kind} this item.`}
        label={`Ask for the refund of ${item.product_name}`}
        pending={pending}
        send={send}
      />
    </li>
  );
}

function CheckForm({
  refund,
  pending,
  send,
}: {
  refund: Refund;
  pending: boolean;
  send: Send;
}) {
  const [note, setNote] = useState('');

  function decide(approve: boolean) {
    return send(
      `/${refund.refund_id}/check`,
      { approve, note: note.trim() },
      approve
        ? 'You approved the refund. Another person must pay it.'
        : 'You refused the refund.',
    );
  }

  return (
    <form
      aria-label={`Check the refund for ${refund.order_reference}`}
      onSubmit={(event) => {
        event.preventDefault();
        const button = (event.nativeEvent as SubmitEvent)
          .submitter as HTMLButtonElement | null;
        if (button) decide(button.value === 'yes');
      }}
    >
      <label>
        Evidence you saw (10 to 300 characters)
        <textarea
          value={note}
          onChange={(event) => setNote(event.target.value)}
          minLength={10}
          maxLength={300}
          required
        />
      </label>
      <div className="button-row">
        <button className="button" value="yes" disabled={pending}>
          Approve
        </button>
        <button className="button secondary" value="no" disabled={pending}>
          Refuse
        </button>
      </div>
    </form>
  );
}

function RefundCard({
  refund,
  pending,
  send,
}: {
  refund: Refund;
  pending: boolean;
  send: Send;
}) {
  // One key for every try, so a repeated click or a lost answer cannot pay twice.
  const [payKey] = useState(() => crypto.randomUUID());

  return (
    <li>
      <h4>{refund.order_reference}</h4>
      {refund.item_name && <p>For one item: {refund.item_name}</p>}
      <p>
        <strong>
          <PriceDisplay amount={refund.amount_minor} currency="USD" />
        </strong>{' '}
        of <PriceDisplay amount={refund.order_total_minor} currency="USD" /> ·{' '}
        <span className="case-badge">{STATES[refund.state]}</span>
      </p>
      <p>
        {CAUSES[refund.cause]}: {refund.reason}
      </p>
      <p className="small muted">
        {refund.delivered_on && refund.last_return_day
          ? `Delivered ${day(refund.delivered_on)}. Last day to return: ${day(refund.last_return_day)}.`
          : 'Not delivered yet.'}
        {refund.asked_late && ' Asked for after the last day.'}
        {refund.older_order &&
          ' Ordered before the current return rules, so a person decides.'}
      </p>
      <p className="small muted">
        Asked by {refund.requested_by}.
        {refund.checked_by &&
          ` Checked by ${refund.checked_by}: “${refund.check_note}”.`}
        {refund.paid_by && ` Paid by ${refund.paid_by}.`}
      </p>
      {(refund.can_check || refund.can_pay || refund.can_ask_again) && (
        <OtherRefunds amount={refund.other_refunds_minor} />
      )}
      {refund.can_check && (
        <CheckForm refund={refund} pending={pending} send={send} />
      )}
      {refund.can_pay && (
        <button
          className="button"
          disabled={pending}
          onClick={() =>
            send(
              `/${refund.refund_id}/pay`,
              { idempotency_key: payKey },
              'The refund is paid. This is a simulation: no real money moved.',
            )
          }
        >
          Pay the refund for {refund.order_reference}
        </button>
      )}
      {refund.can_ask_again && refund.order_item_id && (
        <AskForItem
          orderReference={refund.order_reference}
          orderItemId={refund.order_item_id}
          amount={refund.amount_minor}
          reason={refund.reason}
          label={`Ask again for the refund of ${refund.item_name}`}
          pending={pending}
          send={send}
        />
      )}
    </li>
  );
}

export function StaffRefunds({
  csrfToken,
  sameAccount,
  onSessionEnded,
}: {
  csrfToken: string;
  sameAccount: () => Promise<boolean>;
  onSessionEnded: () => void;
}) {
  const { base } = useShop();
  const [list, setList] = useState<RefundList | null>(null);
  const [open, setOpen] = useState(false);
  const [pending, setPending] = useState(false);
  const [problem, setProblem] = useState('');
  const [listError, setListError] = useState('');
  const [done, setDone] = useState('');
  const latest = useRef(0);
  const live = useRef(true);

  // An answer for a person who has signed out must not reach the next one.
  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
    };
  }, []);

  function ended(reason: unknown) {
    if (!(reason instanceof ApiError) || reason.status !== 401) return false;
    if (live.current) onSessionEnded();
    return true;
  }

  async function load() {
    const mine = ++latest.current;
    setListError('');
    try {
      const found = await api<RefundList>(`${base}/staff/refunds`);
      const same = await sameAccount();
      if (!live.current || mine !== latest.current) return;
      if (same) setList(found);
      else setListError('We could not check who is signed in. Try again.');
    } catch (reason) {
      if (!ended(reason) && live.current && mine === latest.current)
        setListError(errorMessage(reason));
    }
  }

  const send: Send = async (path, body, message) => {
    setPending(true);
    setProblem('');
    setDone('');
    let sent = false;
    try {
      await api(`${base}/staff/refunds${path}`, {
        method: 'POST',
        headers: { 'X-CSRF-Token': csrfToken },
        body: JSON.stringify(body),
      });
      sent = true;
      if (live.current) setDone(message);
    } catch (reason) {
      if (ended(reason)) return false;
      if (live.current) setProblem(errorMessage(reason));
    }
    // Also after a refusal: a colleague may have acted first.
    if (live.current) await load();
    if (live.current) setPending(false);
    return sent;
  };

  return (
    <section className="staff-refunds" aria-labelledby="staff-refunds-heading">
      <h2 id="staff-refunds-heading">Refunds</h2>
      <p className="muted">
        One person asks, a Manager checks, and a third person pays. Payments
        here are simulated. Leave out card numbers, passwords and email
        addresses: the shop hides them, and sometimes the words after them.
      </p>
      {!open ? (
        <button
          className="button secondary"
          onClick={() => {
            setOpen(true);
            load();
          }}
        >
          Open refunds
        </button>
      ) : (
        <>
          {done && (
            <Attention>
              <Notice tone="success">{done}</Notice>
            </Attention>
          )}
          {problem && (
            <Attention>
              <ErrorState message={problem} />
            </Attention>
          )}
          {!!list?.waiting_items?.length && (
            <>
              <h3>Cancelled and returned items waiting for a refund</h3>
              <ul className="staff-refund-list">
                {list.waiting_items.map((item) => (
                  <WaitingCard
                    key={item.order_item_id}
                    item={item}
                    pending={pending}
                    send={send}
                  />
                ))}
              </ul>
              {list.waiting_has_more && (
                <Notice>
                  More items are waiting. The oldest {list.waiting_items.length}{' '}
                  are shown.
                </Notice>
              )}
            </>
          )}
          <AskForm pending={pending} send={send} />
          <h3>All refunds</h3>
          {listError ? (
            <ErrorState message={listError} retry={load} />
          ) : !list ? (
            <Skeleton shape="cases" rows={3} label="Finding refunds…" />
          ) : list.refunds.length === 0 ? (
            <p>No refunds have been asked for in this shop.</p>
          ) : (
            <>
              {list.has_more && (
                <Notice>
                  Only the first {list.refunds.length} refunds are shown,
                  unfinished ones first.
                </Notice>
              )}
              <ul className="staff-refund-list">
                {list.refunds.map((refund) => (
                  <RefundCard
                    key={refund.refund_id}
                    refund={refund}
                    pending={pending}
                    send={send}
                  />
                ))}
              </ul>
            </>
          )}
        </>
      )}
    </section>
  );
}
