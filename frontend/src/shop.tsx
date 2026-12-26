import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from 'react';
import type { ReactNode } from 'react';
import { Link, useParams } from 'react-router-dom';
import { api, errorMessage } from './api';
import { ErrorState, LoadingState } from './components';
import type { Merchant, Session, User } from './types';

const RETRY_MS = 3_000;

interface ShopContextValue {
  merchant: Merchant;
  slug: string;
  base: string;
  user: User | null;
  cartRevision: number;
  updateCart: () => void;
  unread: number;
  setUnread: (count: number) => void;
  unsure: boolean;
  setSession: (session: Session | null) => void;
  mutate: <T>(
    path: string,
    method: string,
    body?: unknown,
    headers?: Record<string, string>,
  ) => Promise<T>;
}

const ShopContext = createContext<ShopContextValue | null>(null);

export function ShopProvider({ children }: { children: ReactNode }) {
  const { slug = '' } = useParams();
  const [merchant, setMerchant] = useState<Merchant | null>(null);
  const [session, setCurrentSession] = useState<Session | null>(null);
  const [unsure, setUnsure] = useState(false);
  const unsureNow = useRef(false);
  const latestSession = useRef(0);
  const otherTabs = useRef<BroadcastChannel | null>(null);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const [cartRevision, setCartRevision] = useState(0);
  const [unread, setUnread] = useState(0);
  const base = `/merchants/${encodeURIComponent(slug)}`;

  const setSession = useCallback((next: Session) => {
    latestSession.current += 1;
    unsureNow.current = false;
    setUnsure(false);
    setCurrentSession(next);
  }, []);

  // Only the newest question may change the page. While it is unsure who is signed in,
  // a failed question is asked again; otherwise no answer is not evidence of a change.
  const askSession = useCallback(() => {
    const check = ++latestSession.current;
    api<Session>(`${base}/session`).then(
      (next) => {
        if (check === latestSession.current) setSession(next);
      },
      () => {
        window.setTimeout(() => {
          if (check === latestSession.current && unsureNow.current)
            askSession();
        }, RETRY_MS);
      },
    );
  }, [base, setSession]);

  const doubtSession = useCallback(() => {
    unsureNow.current = true;
    setUnsure(true);
    askSession();
  }, [askSession]);

  // For a sign-in, a sign-out or a new name on this tab. Null means that something
  // changed but the server did not say who is signed in now.
  const changeSession = useCallback(
    (next: Session | null) => {
      if (next) setSession(next);
      else doubtSession();
      otherTabs.current?.postMessage('changed');
    },
    [setSession, doubtSession],
  );

  // The browser shares one sign-in between tabs. This listens before the first question
  // below is asked, so a change in another tab is never missed.
  useEffect(() => {
    const tabs = new BroadcastChannel('customer-session');
    tabs.onmessage = doubtSession;
    otherTabs.current = tabs;
    return () => {
      latestSession.current += 1;
      otherTabs.current = null;
      tabs.close();
    };
  }, [doubtSession]);

  useEffect(() => {
    let active = true;
    const check = ++latestSession.current;
    setError('');
    setMerchant(null);
    setCurrentSession(null);
    Promise.all([
      api<{ items: Merchant[] }>('/merchants'),
      api<Session>(`${base}/session`),
    ])
      .then(([merchants, nextSession]) => {
        if (!active) return;
        const current = merchants.items.find((item) => item.slug === slug);
        if (!current) {
          setError('This shop could not be found.');
          return;
        }
        setMerchant(current);
        if (check === latestSession.current) setSession(nextSession);
      })
      .catch((reason: unknown) => {
        if (active) setError(errorMessage(reason));
      });
    return () => {
      active = false;
    };
  }, [slug, base, retry, setSession]);

  // A session can also end by itself, so ask again when this tab regains attention.
  const loaded = session !== null;
  useEffect(() => {
    if (!loaded) return;
    function recheck() {
      if (document.visibilityState !== 'hidden') askSession();
    }
    window.addEventListener('focus', recheck);
    document.addEventListener('visibilitychange', recheck);
    return () => {
      window.removeEventListener('focus', recheck);
      document.removeEventListener('visibilitychange', recheck);
    };
  }, [askSession, loaded]);

  const updateCart = useCallback(
    () => setCartRevision((revision) => revision + 1),
    [],
  );
  const mutate = useCallback(
    async <T,>(
      path: string,
      method: string,
      body?: unknown,
      headers?: Record<string, string>,
    ): Promise<T> => {
      const current = session ?? (await api<Session>(`${base}/session`));
      return api<T>(`${base}${path}`, {
        method,
        headers: { 'X-CSRF-Token': current.csrf_token, ...headers },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    },
    [base, session],
  );

  if (error)
    return (
      <main className="container">
        <Link to="/" className="back-link">
          ← Choose a shop
        </Link>
        <ErrorState
          message={error}
          retry={() => setRetry((value) => value + 1)}
        />
      </main>
    );
  if (!merchant || !session)
    return (
      <main className="container">
        <LoadingState />
      </main>
    );
  return (
    <ShopContext.Provider
      value={{
        merchant,
        slug,
        base,
        user: session.user,
        cartRevision,
        updateCart,
        unread,
        setUnread,
        unsure,
        setSession: changeSession,
        mutate,
      }}
    >
      {children}
    </ShopContext.Provider>
  );
}

export function useShop() {
  const context = useContext(ShopContext);
  if (!context) throw new Error('Shop components require a ShopProvider.');
  return context;
}

export function RequireAccount({ children }: { children: ReactNode }) {
  const { user, slug, unsure } = useShop();
  if (!user)
    return (
      <div className="empty-panel">
        <h1>A little space of your own</h1>
        <p>Sign in to keep a cart and view your orders at this shop.</p>
        <Link className="button" to={`/${slug}/login`}>
          Sign in
        </Link>
        <Link className="text-link" to={`/${slug}/register`}>
          Create an account
        </Link>
      </div>
    );
  // A new key discards the page, so one customer never sees another customer's data.
  // While it is unsure who is here, the page is hidden and the same person gets it back.
  return (
    <>
      {unsure && <LoadingState label="Checking who is signed in…" />}
      <div key={user.id} hidden={unsure}>
        {children}
      </div>
    </>
  );
}
