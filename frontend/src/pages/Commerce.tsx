import {
  startTransition,
  useCallback,
  useEffect,
  useState,
  ViewTransition,
} from 'react';
import type { FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { api, ApiError, errorMessage } from '../api';
import {
  Attention,
  attributesLabel,
  EmptyState,
  ErrorState,
  LoadingState,
  Notice,
  PageHeading,
  PolicyApplicability,
  PriceDisplay,
  ProductVisual,
  QuantitySelector,
} from '../components';
import { Icon } from '../icons';
import { useShop } from '../shop';
import type { Cart, CartLine, CheckoutRequest, CheckoutResult } from '../types';

function useCart() {
  const { base, cartRevision } = useShop();
  const [cart, setCart] = useState<Cart | null>(null);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let active = true;
    setError('');
    api<Cart>(`${base}/cart`)
      .then((result) => {
        if (active) setCart(result);
      })
      .catch((reason: unknown) => {
        if (active) setError(errorMessage(reason));
      });
    return () => {
      active = false;
    };
  }, [base, cartRevision, retry]);
  return {
    cart,
    setCart,
    error,
    setError,
    reload: useCallback(() => setRetry((value) => value + 1), []),
  };
}

export function CartSummary({
  cart,
  children,
}: {
  cart: Cart;
  children?: React.ReactNode;
}) {
  return (
    <aside className="surface cart-summary">
      <p className="eyebrow">A little something for you</p>
      <h2>Order summary</h2>
      <div className="summary-row">
        <span>
          Items ({cart.items.reduce((count, item) => count + item.quantity, 0)})
        </span>
        <PriceDisplay amount={cart.subtotal_minor} currency={cart.currency} />
      </div>
      <div className="summary-total">
        <strong>Product subtotal</strong>
        <strong>
          <PriceDisplay amount={cart.total_minor} currency={cart.currency} />
        </strong>
      </div>
      <p className="small muted">
        Tax and delivery are not assessed in this simulated checkout. No card
        details or real money.
      </p>
      {children}
    </aside>
  );
}

function CartItem({
  line,
  currency,
  onUpdate,
  pending,
}: {
  line: CartLine;
  currency: string;
  onUpdate: (variantId: string, quantity: number | null) => void;
  pending: boolean;
}) {
  const { slug } = useShop();
  return (
    <article className="cart-item">
      <Link className="cart-image" to={`/${slug}/products/${line.product_id}`}>
        <ProductVisual image={line.image} name={line.product_name} />
      </Link>
      <div className="cart-item-copy">
        <Link to={`/${slug}/products/${line.product_id}`}>
          <h2>{line.product_name}</h2>
        </Link>
        <p className="small muted">{attributesLabel(line.attributes)}</p>
        <p className="small">
          <PriceDisplay amount={line.unit_price_minor} currency={currency} /> /{' '}
          {line.sale_unit}
        </p>
        <div className="cart-item-actions">
          <QuantitySelector
            label={`Quantity for ${line.product_name}`}
            value={line.quantity}
            onChange={(quantity) => onUpdate(line.variant_id, quantity)}
            max={line.available_quantity}
            saving={pending}
            saveWhenDone
          />
          <button
            className="quiet-button"
            disabled={pending}
            onClick={() => onUpdate(line.variant_id, null)}
            aria-label={`Remove ${line.product_name}`}
          >
            Remove
          </button>
        </div>
        {line.quantity > line.available_quantity && (
          <p className="field-error">
            Only {line.available_quantity} available. Update or remove this
            item.
          </p>
        )}
      </div>
      <strong className="cart-line-total">
        <PriceDisplay amount={line.line_total_minor} currency={currency} />
      </strong>
    </article>
  );
}

/** A ref that keeps its identity, so React calls it once and not on each render. */
function focusOnce(node: HTMLElement | null) {
  node?.focus();
}

export function CartPage() {
  const { slug, mutate, updateCart } = useShop();
  const { cart, setCart, error, setError, reload } = useCart();
  const [pending, setPending] = useState(false);
  async function update(variantId: string, quantity: number | null) {
    setPending(true);
    setError('');
    try {
      const result = await mutate<Cart>(
        `/cart/items/${variantId}`,
        quantity === null ? 'DELETE' : 'PUT',
        quantity === null ? undefined : { quantity },
      );
      const show = () => {
        setCart(result);
        setPending(false);
      };
      // Only a removal moves the list. The buttons stay off until the removed
      // line is gone, because a transition can show the new cart later.
      if (quantity === null) startTransition(show);
      else show();
      updateCart();
    } catch (reason) {
      setError(errorMessage(reason));
      setPending(false);
    }
  }
  return (
    <section className="container section-space">
      <PageHeading eyebrow="Your everyday finds" title="Your cart.">
        <p>A few good choices, all in one place.</p>
      </PageHeading>
      {error && <ErrorState message={error} retry={reload} />}
      {!cart ? (
        !error && <LoadingState label="Opening your cart…" />
      ) : cart.items.length ? (
        <div className="commerce-grid">
          <div className="cart-items">
            {cart.items.map((line) => (
              <ViewTransition
                key={line.variant_id}
                exit="cart-leave"
                update="cart-glide"
                default="none"
              >
                <CartItem
                  line={line}
                  currency={cart.currency}
                  onUpdate={update}
                  pending={pending}
                />
              </ViewTransition>
            ))}
            <Link className="text-link" to={`/${slug}/catalogue`}>
              ← Keep exploring
            </Link>
          </div>
          <CartSummary cart={cart}>
            <Link
              className={`button full-width ${pending ? 'disabled-link' : ''}`}
              aria-disabled={pending}
              tabIndex={pending ? -1 : undefined}
              to={`/${slug}/checkout`}
            >
              Continue to checkout <Icon name="arrow" />
            </Link>
          </CartSummary>
        </div>
      ) : (
        <EmptyState title="Room for something good." icon="bag">
          <p>Your cart is empty. Take a look around the collection.</p>
          <Link className="button" to={`/${slug}/catalogue`}>
            Explore the collection
          </Link>
        </EmptyState>
      )}
    </section>
  );
}

interface CheckoutAttempt {
  key: string;
  request: CheckoutRequest;
}

export function CheckoutPage() {
  const { slug, user, mutate, updateCart } = useShop();
  const { cart, error: cartError, reload } = useCart();
  const [outcome, setOutcome] = useState<'success' | 'failure'>('success');
  const [attempt, setAttempt] = useState<CheckoutAttempt | null>(null);
  const [result, setResult] = useState<CheckoutResult | null>(null);
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);
  const [storageError, setStorageError] = useState(false);
  const storageKey = `checkout:${slug}:${user!.id}`;
  useEffect(() => {
    try {
      const saved = sessionStorage.getItem(storageKey);
      if (saved) {
        const parsed: CheckoutAttempt = JSON.parse(saved);
        if (
          typeof parsed.key !== 'string' ||
          !Number.isInteger(parsed.request?.cart_version) ||
          !['success', 'failure'].includes(parsed.request?.simulation_outcome)
        )
          throw new Error('Invalid saved checkout');
        setAttempt(parsed);
        setOutcome(parsed.request.simulation_outcome);
      }
    } catch {
      setStorageError(true);
      setError(
        'Your saved checkout could not be read. Check your orders before starting another purchase.',
      );
    }
  }, [storageKey]);
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!cart || pending || storageError) return;
    setPending(true);
    setError('');
    try {
      const nextAttempt = attempt ?? {
        key: crypto.randomUUID(),
        request: { cart_version: cart.version, simulation_outcome: outcome },
      };
      // Save before sending so a lost response can be retried with the same operation key.
      sessionStorage.setItem(storageKey, JSON.stringify(nextAttempt));
      setAttempt(nextAttempt);
      const response = await mutate<CheckoutResult>(
        '/checkouts',
        'POST',
        nextAttempt.request,
        { 'Idempotency-Key': nextAttempt.key },
      );
      setResult(response);
      sessionStorage.removeItem(storageKey);
      setAttempt(null);
      updateCart();
    } catch (reason) {
      if (
        reason instanceof ApiError &&
        [400, 403, 404, 409, 422].includes(reason.status)
      ) {
        sessionStorage.removeItem(storageKey);
        setAttempt(null);
        reload();
      }
      setError(
        reason instanceof DOMException && reason.name === 'SecurityError'
          ? 'Your browser could not save a safe checkout retry. Enable site storage before purchasing.'
          : errorMessage(reason),
      );
    } finally {
      setPending(false);
    }
  }
  // The order button is far down the page, so the thank-you needs to come into view.
  // The heading takes the keyboard position, because the whole box can be taller than a phone.
  if (result?.status === 'succeeded')
    return (
      <section className="container section-space">
        <div className="confirmation">
          <span className="confirmation-mark">
            <Icon name="check" />
          </span>
          <p className="eyebrow">Something good is on its way</p>
          <h1 ref={focusOnce} tabIndex={-1}>
            Thank you for your order.
          </h1>
          <p>
            Your simulated payment was successful. No real money was charged.
          </p>
          <p className="order-reference">{result.order_ref}</p>
          <PolicyApplicability context={result.policy_context} />
          <p className="detail-price">
            <PriceDisplay
              amount={result.total_minor}
              currency={result.currency}
            />
          </p>
          <div className="button-row">
            <Link className="button" to={`/${slug}/orders/${result.order_id}`}>
              View your order
            </Link>
            <Link className="button secondary" to={`/${slug}/catalogue`}>
              Keep exploring
            </Link>
          </div>
        </div>
      </section>
    );
  const formShown = cart && (cart.items.length > 0 || attempt);
  // Shown beside the order button, because the top of the page is out of view there.
  const problem = (
    <>
      {error && (
        <Attention>
          <ErrorState message={error} />
        </Attention>
      )}
      {result?.status === 'failed' && (
        <Attention>
          <Notice tone="problem">
            Simulated payment failed. No successful order was created and stock
            was not deducted.{' '}
            <button
              type="button"
              className="quiet-button"
              onClick={() => {
                setResult(null);
                setError('');
                reload();
              }}
            >
              Try another simulated payment
            </button>
          </Notice>
        </Attention>
      )}
    </>
  );
  return (
    <section className="container section-space">
      <PageHeading eyebrow="The last little step" title="Checkout.">
        <p>Review your items and try a simulated payment.</p>
      </PageHeading>
      {cartError && <ErrorState message={cartError} retry={reload} />}
      {!formShown && problem}
      {!cart ? (
        !cartError && <LoadingState />
      ) : !formShown ? (
        <EmptyState title="Your cart is waiting for an idea." icon="bag">
          <Link className="button" to={`/${slug}/catalogue`}>
            Explore the collection
          </Link>
        </EmptyState>
      ) : (
        <div className="commerce-grid">
          <div>
            <section className="surface checkout-panel">
              <p className="step-label">01 / Your account</p>
              <h2>{user!.display_name}</h2>
              <p className="muted">{user!.email}</p>
              <p className="small muted">
                This is a fictional purchase. No delivery address or
                payment-card details are collected.
              </p>
            </section>
            <form className="surface checkout-panel" onSubmit={submit}>
              <p className="step-label">02 / Simulated payment</p>
              <h2>Try the checkout experience</h2>
              <p>
                Choose a result for this demonstration. The server verifies
                prices and stock before recording an order.
              </p>
              <p className="small muted">
                This demo can create an order without an approved commercial
                policy. Policy applicability will require human review.
              </p>
              <fieldset
                className="payment-options"
                disabled={pending || !!attempt || result?.status === 'failed'}
              >
                <legend>Simulation outcome</legend>
                <label>
                  <input
                    type="radio"
                    name="outcome"
                    value="success"
                    checked={outcome === 'success'}
                    onChange={() => setOutcome('success')}
                  />
                  <span>
                    <strong>Successful payment</strong>
                    <small>Create a simulated order.</small>
                  </span>
                </label>
                <label>
                  <input
                    type="radio"
                    name="outcome"
                    value="failure"
                    checked={outcome === 'failure'}
                    onChange={() => setOutcome('failure')}
                  />
                  <span>
                    <strong>Failed payment</strong>
                    <small>Keep your cart. No stock deduction.</small>
                  </span>
                </label>
              </fieldset>
              {attempt && !pending && (
                <Notice>
                  A checkout response may be pending. Retry the same attempt to
                  check its result safely, or{' '}
                  <Link to={`/${slug}/orders`}>view your orders</Link>.
                </Notice>
              )}
              {problem}
              <button
                className="button full-width"
                disabled={
                  pending || storageError || result?.status === 'failed'
                }
              >
                {pending
                  ? 'Checking your simulated payment…'
                  : attempt
                    ? 'Retry the same checkout'
                    : 'Place simulated order'}
              </button>
              <p className="form-hint">
                Always simulated. No real payment is processed.
              </p>
            </form>
            <Link className="text-link" to={`/${slug}/cart`}>
              ← Back to your cart
            </Link>
          </div>
          <div>
            <CartSummary cart={cart} />
            <div className="checkout-lines">
              {cart.items.map((line) => (
                <div key={line.variant_id}>
                  <p>
                    <strong>{line.product_name}</strong>
                    <span>
                      <PriceDisplay
                        amount={line.line_total_minor}
                        currency={cart.currency}
                      />
                    </span>
                  </p>
                  <small>
                    {attributesLabel(line.attributes)} · {line.quantity}{' '}
                    {line.sale_unit}
                    {line.quantity > 1 ? 's' : ''}
                  </small>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
