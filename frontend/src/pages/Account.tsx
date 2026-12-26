import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { api, errorMessage } from '../api';
import {
  ErrorState,
  humanize,
  LoadingState,
  Notice,
  PageHeading,
  PriceDisplay,
} from '../components';
import { Avatar, Icon } from '../icons';
import type { IconName } from '../icons';
import { useShop } from '../shop';
import type { Order, Session, User } from '../types';

export function AuthPage({ mode }: { mode: 'login' | 'register' }) {
  const { merchant, slug, user, mutate, setSession, updateCart } = useShop();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);
  const registering = mode === 'register';
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true);
    setError('');
    try {
      const body = registering
        ? { email, password, display_name: displayName }
        : { email, password };
      const result = await mutate<Session>(`/auth/${mode}`, 'POST', body);
      setSession(result);
      updateCart();
      setPassword('');
      const next = params.get('next');
      // Still pending: the next page takes over, so no other page flashes first.
      navigate(
        next?.startsWith(`/${slug}/`) && !next.startsWith('//')
          ? next
          : `/${slug}/account`,
        { replace: true },
      );
    } catch (reason) {
      setError(errorMessage(reason));
      setPending(false);
    }
  }
  if (user && !pending)
    return (
      <section className="container section-space">
        <PageHeading title="You are already signed in." />
        <Notice tone="success">
          You are signed in as {user.display_name}.{' '}
          <Link to={`/${slug}/account`}>Go to your account →</Link>
        </Notice>
      </section>
    );
  return (
    <section className="container auth-section">
      <div className="auth-story">
        <p className="eyebrow">Your own corner of the shop</p>
        <h1>
          {registering ? (
            <>
              Good things
              <br />
              start here.
            </>
          ) : (
            <>
              Welcome
              <br />
              <em>back.</em>
            </>
          )}
        </h1>
        <p>
          Your cart, your choices, your orders. A little space just for you at{' '}
          {merchant.name}.
        </p>
        <p className="small">
          This is a fictional demonstration. Please use fictional account
          details and a password you do not use elsewhere.
        </p>
      </div>
      <div className="auth-card">
        <h2>{registering ? 'Create your account' : 'Sign in'}</h2>
        <p className="muted small">For {merchant.name} only.</p>
        <form
          onSubmit={submit}
          aria-label={registering ? 'Create account' : 'Sign in'}
        >
          {registering && (
            <label>
              Display name
              <input
                autoComplete="nickname"
                value={displayName}
                onChange={(event) => setDisplayName(event.target.value)}
                required
                minLength={1}
                maxLength={80}
              />
            </label>
          )}
          <label>
            Email
            <input
              type="email"
              autoComplete="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
              maxLength={254}
            />
          </label>
          <label>
            Password
            <input
              type="password"
              autoComplete={registering ? 'new-password' : 'current-password'}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
              minLength={registering ? 12 : undefined}
              maxLength={128}
              aria-describedby={registering ? 'password-hint' : undefined}
            />
          </label>
          {registering && (
            <p id="password-hint" className="form-hint">
              Use 12–128 characters. Never reuse a real password here.
            </p>
          )}
          {error && <ErrorState message={error} />}
          <button className="button full-width" disabled={pending}>
            {pending
              ? 'Please wait…'
              : registering
                ? 'Create account'
                : 'Sign in'}
          </button>
        </form>
        <p className="auth-switch">
          {registering ? 'Already have an account?' : 'New around here?'}{' '}
          <Link
            to={`/${slug}/${registering ? 'login' : 'register'}${params.toString() ? `?${params}` : ''}`}
          >
            {registering ? 'Sign in' : 'Create an account'}
          </Link>
        </p>
      </div>
    </section>
  );
}

const PLACES: { page: string; icon: IconName; title: string; text: string }[] =
  [
    {
      page: 'orders',
      icon: 'box',
      title: 'Your orders',
      text: 'View purchases and simulated delivery updates.',
    },
    {
      page: 'cart',
      icon: 'bag',
      title: 'Your cart',
      text: 'Pick up where you left off.',
    },
    {
      page: 'messages',
      icon: 'bell',
      title: 'Your messages',
      text: 'News about your orders and refunds.',
    },
    {
      page: 'support',
      icon: 'chat',
      title: 'Your conversations',
      text: 'Ask the assistant, or ask for a person.',
    },
  ];

const RECENT = 3;

function RecentOrders() {
  const { base, slug } = useShop();
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let active = true;
    setError('');
    api<{ items: Order[] }>(`${base}/orders`)
      .then((result) => {
        if (active) setOrders(result.items.slice(0, RECENT));
      })
      .catch((reason: unknown) => {
        if (active) setError(errorMessage(reason));
      });
    return () => {
      active = false;
    };
  }, [base, retry]);
  return (
    <div className="surface recent-orders">
      <h2>Recent purchases</h2>
      {error ? (
        <ErrorState
          message={error}
          retry={() => setRetry((value) => value + 1)}
        />
      ) : !orders ? (
        <LoadingState label="Finding your purchases…" />
      ) : orders.length ? (
        <ul>
          {orders.map((order) => (
            <li key={order.id}>
              <Link to={`/${slug}/orders/${order.id}`}>{order.reference}</Link>
              <time dateTime={order.created_at} className="small muted">
                {new Date(order.created_at).toLocaleDateString('en-US', {
                  dateStyle: 'medium',
                })}
              </time>
              <span className={`status-badge ${order.status}`}>
                {humanize(order.status)}
              </span>
              <strong>
                <PriceDisplay
                  amount={order.total_minor}
                  currency={order.currency}
                />
              </strong>
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted">Nothing yet. Your purchases will appear here.</p>
      )}
    </div>
  );
}

export function AccountPage() {
  const { user, slug, base, merchant, mutate, setSession } = useShop();
  const navigate = useNavigate();
  const [displayName, setDisplayName] = useState(user!.display_name);
  const [password, setPassword] = useState('');
  const [confirmed, setConfirmed] = useState(false);
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  async function save(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setError('');
    setMessage('');
    try {
      await mutate<User>('/account', 'PATCH', { display_name: displayName });
      setSession(await api<Session>(`${base}/session`));
      setMessage('Your display name has been updated.');
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setPending(false);
    }
  }
  async function remove(event: FormEvent) {
    event.preventDefault();
    if (!confirmed) return;
    setPending(true);
    setError('');
    setMessage('');
    try {
      await mutate('/account', 'DELETE', { password });
      setPassword('');
      setSession(await api<Session>(`${base}/session`).catch(() => null));
      navigate(`/${slug}`, { replace: true });
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setPending(false);
    }
  }
  return (
    <section className="container section-space narrow-container">
      <div className="profile-heading">
        <Avatar name={user!.display_name} />
        <PageHeading
          eyebrow="Your account"
          title={`Hello, ${user!.display_name}.`}
        >
          <p>Your account at {merchant.name}. Other shops cannot see it.</p>
        </PageHeading>
      </div>
      {message && <Notice tone="success">{message}</Notice>}
      {error && <ErrorState message={error} />}
      <div className="surface account-details">
        <h2>Personal details</h2>
        <p className="small muted">Email: {user!.email}</p>
        <form onSubmit={save}>
          <label>
            Display name
            <input
              value={displayName}
              onChange={(event) => setDisplayName(event.target.value)}
              required
              minLength={1}
              maxLength={80}
              autoComplete="nickname"
            />
          </label>
          <button className="button" disabled={pending}>
            {pending ? 'Saving…' : 'Save details'}
          </button>
        </form>
      </div>
      <RecentOrders />
      <div className="account-links">
        {PLACES.map(({ page, icon, title, text }) => (
          <Link className="surface" to={`/${slug}/${page}`} key={page}>
            <Icon name={icon} />
            <h2>{title}</h2>
            <p>{text}</p>
          </Link>
        ))}
      </div>
      <details className="surface privacy-panel">
        <summary>Privacy & account deletion</summary>
        <p>
          Account deletion anonymizes your account, signs out your sessions,
          clears your cart, and deletes your support conversations, messages,
          escalation records and AI traces. Order and audit records are retained
          to preserve the fictional business history.
        </p>
        <form onSubmit={remove}>
          <label>
            Confirm your password
            <input
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
              maxLength={128}
            />
          </label>
          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={confirmed}
              onChange={(event) => setConfirmed(event.target.checked)}
              required
            />
            I understand this account will be anonymized and cannot be used
            again.
          </label>
          <button className="button danger" disabled={pending || !confirmed}>
            Delete my account
          </button>
        </form>
      </details>
    </section>
  );
}
