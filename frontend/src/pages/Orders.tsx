import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { api, errorMessage } from '../api';
import {
  Attention,
  attributesLabel,
  CopyButton,
  EmptyState,
  ErrorState,
  humanize,
  LoadingState,
  PageHeading,
  PolicyApplicability,
  PriceDisplay,
  ProductVisual,
} from '../components';
import { Icon } from '../icons';
import { useShop } from '../shop';
import { ItemCancellation } from './ItemCancellation';
import { ItemReturn } from './ItemReturn';
import type { Order } from '../types';

const PAGE_SIZE = 24;

export function OrdersPage() {
  const { base, slug } = useShop();
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const [more, setMore] = useState(false);
  const [pending, setPending] = useState(false);
  const firstNew = useRef<string | null>(null);
  // The pressed button is switched off while loading, so the keyboard position is lost.
  useEffect(() => {
    if (firstNew.current) document.getElementById(firstNew.current)?.focus();
    firstNew.current = null;
  }, [orders]);
  useEffect(() => {
    let active = true;
    setError('');
    api<{ items: Order[] }>(`${base}/orders`)
      .then((result) => {
        if (!active) return;
        setOrders(result.items);
        setMore(result.items.length === PAGE_SIZE);
      })
      .catch((reason: unknown) => {
        if (active) setError(errorMessage(reason));
      });
    return () => {
      active = false;
    };
  }, [base, retry]);
  async function showOlder(shown: Order[]) {
    setPending(true);
    setError('');
    try {
      const { items } = await api<{ items: Order[] }>(
        `${base}/orders?offset=${shown.length}`,
      );
      // An order placed meanwhile moves the others down, so one can arrive twice.
      const known = new Set(shown.map((order) => order.id));
      const older = items.filter((order) => !known.has(order.id));
      firstNew.current = older.length ? `order-${older[0].id}` : null;
      setOrders([...shown, ...older]);
      setMore(items.length === PAGE_SIZE);
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setPending(false);
    }
  }
  return (
    <section className="container section-space">
      <PageHeading eyebrow="Your shop history" title="Your orders.">
        <p>
          Everyday finds, from checkout to your door. All fulfilment here is
          simulated.
        </p>
      </PageHeading>
      {error && !orders ? (
        <ErrorState
          message={error}
          retry={() => setRetry((value) => value + 1)}
        />
      ) : !orders ? (
        <LoadingState label="Finding your orders…" />
      ) : orders.length ? (
        <div className="order-list">
          {orders.map((order) => (
            <article className="surface order-card" key={order.id}>
              <div>
                <p className="eyebrow">
                  {new Date(order.created_at).toLocaleDateString('en-US', {
                    dateStyle: 'medium',
                  })}
                </p>
                <h2>
                  <Link
                    id={`order-${order.id}`}
                    to={`/${slug}/orders/${order.id}`}
                  >
                    {order.reference}
                  </Link>
                </h2>
                <p>{order.items.map((item) => item.product_name).join(', ')}</p>
                {order.items.some((item) => item.image !== null) && (
                  <div
                    className="order-preview-images"
                    aria-label={`Product images for ${order.reference}`}
                  >
                    {order.items.map(
                      (item) =>
                        item.image && (
                          <ProductVisual
                            key={item.sku}
                            image={item.image}
                            name={item.product_name}
                            className="order-item-visual"
                          />
                        ),
                    )}
                  </div>
                )}
              </div>
              <div className="order-card-right">
                <span className={`status-badge ${order.status}`}>
                  {humanize(order.status)}
                </span>
                <strong>
                  <PriceDisplay
                    amount={order.total_minor}
                    currency={order.currency}
                  />
                </strong>
                <Link className="text-link" to={`/${slug}/orders/${order.id}`}>
                  View order →
                </Link>
              </div>
            </article>
          ))}
          {error && (
            <Attention>
              <ErrorState message={error} />
            </Attention>
          )}
          {more && (
            <button
              className="button secondary"
              disabled={pending}
              onClick={() => showOlder(orders)}
            >
              Show older orders
            </button>
          )}
        </div>
      ) : (
        <EmptyState title="The start of a good collection.">
          <p>
            Your first order will appear here after a successful simulated
            checkout.
          </p>
          <Link className="button" to={`/${slug}/catalogue`}>
            Explore the collection
          </Link>
        </EmptyState>
      )}
    </section>
  );
}

export function OrderDetailsPage() {
  const { base, slug } = useShop();
  const { orderId } = useParams();
  const [order, setOrder] = useState<Order | null>(null);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let active = true;
    setError('');
    api<Order>(`${base}/orders/${encodeURIComponent(orderId ?? '')}`)
      .then((result) => {
        if (active) setOrder(result);
      })
      .catch((reason: unknown) => {
        if (active) setError(errorMessage(reason));
      });
    return () => {
      active = false;
    };
  }, [base, orderId, retry]);
  const stages = ['placed', 'processing', 'shipped', 'delivered'];
  const stage = order ? stages.indexOf(order.status) : -1;
  // Only times that the shop recorded. A step without one says so.
  const recordedAt = (status: string) =>
    status === 'placed'
      ? order?.created_at
      : order?.fulfilment_events.find((event) => event.to_state === status)
          ?.occurred_at;
  return (
    <section className="container section-space">
      <Link className="back-link" to={`/${slug}/orders`}>
        ← Your orders
      </Link>
      {error ? (
        <ErrorState
          message={error}
          retry={() => setRetry((value) => value + 1)}
        />
      ) : !order ? (
        <LoadingState label="Opening your order…" />
      ) : (
        <>
          <PageHeading eyebrow="Your order" title={order.reference}>
            <p>
              Placed {new Date(order.created_at).toLocaleString()} · Simulated
              payment: {humanize(order.payment_status)}
            </p>
            <CopyButton text={order.reference} label="Copy reference" />
          </PageHeading>
          <PolicyApplicability context={order.policy_context} />
          <section className="surface tracking-panel">
            <div className="section-heading">
              <h2>On its way, one step at a time.</h2>
              <button
                className="quiet-button"
                onClick={() => setRetry((value) => value + 1)}
              >
                Refresh status
              </button>
            </div>
            <ol
              className="tracking-stages"
              aria-label="Simulated fulfilment progress"
            >
              {stages.map((status, index) => {
                const time = recordedAt(status);
                return (
                  <li
                    className={index <= stage ? 'reached' : ''}
                    key={status}
                    aria-current={index === stage ? 'step' : undefined}
                  >
                    <span aria-hidden="true">
                      {index < stage ? <Icon name="check" /> : index + 1}
                    </span>
                    <strong>{humanize(status)}</strong>
                    {index <= stage &&
                      (time ? (
                        <time dateTime={time}>
                          {new Date(time).toLocaleString(undefined, {
                            dateStyle: 'medium',
                            timeStyle: 'short',
                          })}
                        </time>
                      ) : (
                        <span className="stage-unknown">No time recorded</span>
                      ))}
                  </li>
                );
              })}
            </ol>
            <p className="small muted">
              Fulfilment is simulated. Customers cannot advance order states.
            </p>
            {order.fulfilment_events.length > 0 && (
              <details>
                <summary>View simulated tracking history</summary>
                <ul className="event-list">
                  {order.fulfilment_events.map((event, index) => (
                    <li key={`${event.occurred_at}-${index}`}>
                      <strong>{humanize(event.to_state)}</strong> ·{' '}
                      {new Date(event.occurred_at).toLocaleString()}
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </section>
          <ItemCancellation
            orderId={order.id}
            currency={order.currency}
            onChanged={() => setRetry((value) => value + 1)}
          />
          <ItemReturn
            orderId={order.id}
            currency={order.currency}
            onChanged={() => setRetry((value) => value + 1)}
          />
          <div className="commerce-grid">
            <section className="surface order-items">
              <h2>Your items</h2>
              {order.items.map((item) => (
                <article className="order-line" key={item.sku}>
                  {item.image && (
                    <ProductVisual
                      image={item.image}
                      name={item.product_name}
                      className="order-item-visual"
                    />
                  )}
                  <div className="order-item-copy">
                    <h3>{item.product_name}</h3>
                    <p className="small muted">
                      {attributesLabel(item.attributes)}
                    </p>
                    <p className="small">
                      {item.quantity} {item.sale_unit}
                      {item.quantity > 1 ? 's' : ''} ·{' '}
                      <PriceDisplay
                        amount={item.unit_price_minor}
                        currency={order.currency}
                      />{' '}
                      each
                    </p>
                    <p className="small muted">SKU: {item.sku}</p>
                    {item.cancelled_at && <p>Cancelled</p>}
                    {item.returned_at && <p>Return approved</p>}
                  </div>
                  <strong>
                    <PriceDisplay
                      amount={item.line_total_minor}
                      currency={order.currency}
                    />
                  </strong>
                </article>
              ))}
            </section>
            <aside className="surface cart-summary">
              <h2>Payment summary</h2>
              <div className="summary-row">
                <span>Payment</span>
                <span>Simulated · {humanize(order.payment_status)}</span>
              </div>
              <div className="summary-row">
                <span>Product subtotal</span>
                <PriceDisplay
                  amount={order.total_minor}
                  currency={order.currency}
                />
              </div>
              <div className="summary-total">
                <strong>Product subtotal</strong>
                <strong>
                  <PriceDisplay
                    amount={order.total_minor}
                    currency={order.currency}
                  />
                </strong>
              </div>
              <p className="small muted">
                Tax and delivery are not assessed in this simulated checkout. No
                real charge. Purchase prices remain attached to this order.
              </p>
            </aside>
          </div>
        </>
      )}
    </section>
  );
}
