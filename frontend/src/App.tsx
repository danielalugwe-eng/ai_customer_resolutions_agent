import {
  lazy,
  Suspense,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from 'react';
import {
  Link,
  NavLink,
  Outlet,
  Route,
  Routes,
  useLocation,
} from 'react-router-dom';
import { api, errorMessage } from './api';
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeading,
} from './components';
import { Avatar, Icon, ShopMark } from './icons';
import { AccountPage, AuthPage } from './pages/Account';
import { CartPage, CheckoutPage } from './pages/Commerce';
import { CataloguePage, HomePage, ProductPage } from './pages/Catalogue';
import { MessagesPage } from './pages/Messages';
import { OrderDetailsPage, OrdersPage } from './pages/Orders';
import { SupportPage } from './pages/Support';
import { StaffSupportPage } from './pages/StaffSupport';
import { RequireAccount, ShopProvider, useShop } from './shop';
import type { Cart, Merchant, Session } from './types';

// The development inspector exists only in dev builds; production bundles leave it out.
const SupportInspectorPage = import.meta.env.DEV
  ? lazy(() => import('./pages/SupportInspector'))
  : null;

const PAGE_NAMES: Record<string, string> = {
  catalogue: 'Shop all',
  products: 'Product',
  login: 'Sign in',
  register: 'Create an account',
  account: 'Your account',
  cart: 'Cart',
  checkout: 'Checkout',
  orders: 'Orders',
  messages: 'Messages',
  support: 'Support',
  staff: 'Staff desk',
};

function RouteFocus() {
  const { pathname } = useLocation();
  const { merchant } = useShop();
  const page = PAGE_NAMES[pathname.split('/')[2]];
  const shownPath = useRef(pathname);
  useLayoutEffect(() => {
    document.title = page ? `${page} · ${merchant.name}` : merchant.name;
  }, [page, merchant.name]);
  // Not useEffect: React holds that back until a moving product picture has arrived.
  // The fade is not a <ViewTransition> for the same reason. It would hold back the
  // useEffect that loads each page: 306 ms instead of 25 ms after a click (Session 020).
  useLayoutEffect(() => {
    window.scrollTo(0, 0);
    const main = document.getElementById('main-content');
    main?.focus({ preventScroll: true });
    if (shownPath.current === pathname) return;
    shownPath.current = pathname;
    if (window.matchMedia?.('(prefers-reduced-motion: no-preference)').matches)
      main?.animate({ opacity: [0, 1] }, { duration: 180, easing: 'ease-out' });
  }, [pathname]);
  return null;
}

function MerchantSelection() {
  const [merchants, setMerchants] = useState<Merchant[] | null>(null);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    document.title = 'Juniper & Harbor';
  }, []);
  useEffect(() => {
    let active = true;
    api<{ items: Merchant[] }>('/merchants')
      .then((result) => {
        if (active) setMerchants(result.items);
      })
      .catch((reason: unknown) => {
        if (active) setError(errorMessage(reason));
      });
    return () => {
      active = false;
    };
  }, [retry]);
  return (
    <div className="selection-page">
      <header className="selection-header">
        <span className="wordmark">
          J<span className="wordmark-amp">&</span>H
        </span>
        <span className="demo-pill">Fictional shops · Simulated payments</span>
      </header>
      <main id="main-content" tabIndex={-1} className="selection-main">
        <p className="eyebrow">Two shops. A thoughtful everyday.</p>
        <h1>
          Find your
          <br />
          <em>everyday favourites.</em>
        </h1>
        <p className="selection-intro">
          A small collection of useful things. Choose a shop and make yourself
          at home.
        </p>
        {error ? (
          <ErrorState
            message={error}
            retry={() => {
              setError('');
              setRetry((value) => value + 1);
            }}
          />
        ) : !merchants ? (
          <LoadingState />
        ) : (
          <div className="merchant-grid">
            {merchants.map((merchant) => (
              <Link
                className={`merchant-card ${merchant.slug}`}
                to={`/${merchant.slug}`}
                key={merchant.id}
              >
                <span className="merchant-symbol">
                  <ShopMark slug={merchant.slug} />
                </span>
                <p className="eyebrow">The collection</p>
                <h2>{merchant.name}</h2>
                <span className="merchant-cta">
                  Explore the shop <Icon name="arrow" />
                </span>
              </Link>
            ))}
          </div>
        )}
        <p className="small muted">
          A fictional retail demonstration. Accounts, carts and orders stay
          within their own shop. No real charges.
        </p>
      </main>
      <footer className="selection-footer">
        Juniper & Harbor <span>Thoughtful choices, from the ground up.</span>
      </footer>
    </div>
  );
}

const BELL_MS = 60_000;

function MessageBell({ customerId }: { customerId: string }) {
  const { base, slug, unsure, unread, setUnread } = useShop();
  const { pathname } = useLocation();
  const onMessages = pathname === `/${slug}/messages`;
  // A new customer starts without the count of the one before.
  useEffect(() => setUnread(0), [customerId, setUnread]);
  useEffect(() => {
    let active = true;
    function count() {
      if (document.visibilityState === 'hidden') return;
      api<{ unread: number }>(`${base}/messages/unread`).then(
        (found) => {
          if (active) setUnread(found.unread);
        },
        // The bell keeps its last number. The messages page itself shows errors.
        () => undefined,
      );
    }
    // The messages page sets the number itself, once it has shown the new ones.
    if (!onMessages) count();
    const timer = window.setInterval(count, BELL_MS);
    window.addEventListener('focus', count);
    return () => {
      active = false;
      window.clearInterval(timer);
      window.removeEventListener('focus', count);
    };
  }, [base, customerId, pathname, onMessages, setUnread]);
  const shown = unsure ? 0 : unread;
  return (
    <NavLink
      className="cart-link message-bell"
      to={`/${slug}/messages`}
      aria-label={shown ? `Messages, ${shown} new` : 'Messages'}
    >
      <Icon name="bell" />
      <span className="message-bell-word">Messages</span>
      {shown > 0 && (
        <span className="message-count">{shown > 99 ? '99+' : shown}</span>
      )}
    </NavLink>
  );
}

function Brand() {
  const { merchant, slug } = useShop();
  return (
    <Link
      to={`/${slug}`}
      className="brand"
      aria-label={`${merchant.name} home`}
    >
      <span className="brand-mark">
        <ShopMark slug={slug} />
      </span>
      <span>
        {slug === 'juniper' ? 'Juniper' : 'Harbor'}
        <small>{merchant.name}</small>
      </span>
    </Link>
  );
}

function CartLink() {
  const { base, slug, user, unsure, cartRevision } = useShop();
  const [count, setCount] = useState(0);
  const signedIn = user !== null;
  useEffect(() => {
    if (!signedIn) return;
    let active = true;
    api<Cart>(`${base}/cart`).then(
      (cart) => {
        if (active)
          setCount(cart.items.reduce((sum, item) => sum + item.quantity, 0));
      },
      // The count keeps its last number. The cart page itself shows errors.
      () => undefined,
    );
    return () => {
      active = false;
    };
  }, [base, signedIn, cartRevision]);
  const shown = unsure ? 0 : count;
  return (
    <NavLink
      className="cart-link"
      to={`/${slug}/cart`}
      aria-describedby={shown ? 'cart-count' : undefined}
    >
      <Icon name="bag" />
      Cart
      {shown > 0 && (
        <span className="message-count" aria-hidden="true" key={shown}>
          {shown > 99 ? '99+' : shown}
        </span>
      )}
      {shown > 0 && (
        <span id="cart-count" hidden>
          {shown === 1 ? '1 item' : `${shown} items`}
        </span>
      )}
    </NavLink>
  );
}

function StaffHeader() {
  const { slug } = useShop();
  return (
    <header className="site-header">
      <div className="container header-inner">
        <Brand />
        <span className="staff-tag">
          <Icon name="staff" /> Staff only
        </span>
        <Link className="cart-link" to={`/${slug}`}>
          <Icon name="shop" /> View the shop
        </Link>
      </div>
    </header>
  );
}

function Header() {
  const { slug, user, mutate, setSession, updateCart, base } = useShop();
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);
  async function logout() {
    setPending(true);
    setError('');
    try {
      await mutate('/auth/logout', 'POST');
      setSession(await api<Session>(`${base}/session`).catch(() => null));
      updateCart();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setPending(false);
    }
  }
  return (
    <>
      <div className="announcement">
        A fictional store, a real learning journey. Payments are always
        simulated.
      </div>
      <header className="site-header">
        <div className="container header-inner">
          <Brand />
          <nav aria-label="Main navigation">
            <NavLink to={`/${slug}`} end>
              Home
            </NavLink>
            <NavLink to={`/${slug}/catalogue`}>Shop all</NavLink>
            <NavLink to={`/${slug}/orders`}>Orders</NavLink>
            <NavLink to={`/${slug}/support`}>Support</NavLink>
          </nav>
          <div className="header-actions">
            <NavLink className="account-link" to={`/${slug}/account`}>
              {user ? (
                <Avatar name={user.display_name} />
              ) : (
                <Icon name="person" />
              )}
              {user ? 'Account' : 'Sign in'}
            </NavLink>
            {user && <MessageBell customerId={user.id} />}
            <CartLink key={user?.id} />
            {user && (
              <button
                className="quiet-button logout"
                disabled={pending}
                onClick={logout}
              >
                {pending ? 'Signing out…' : 'Sign out'}
              </button>
            )}
          </div>
        </div>
      </header>
      {error && (
        <div className="container">
          <ErrorState message={error} />
        </div>
      )}
    </>
  );
}

function ShopLayout() {
  const { slug, merchant } = useShop();
  const { pathname } = useLocation();
  if (pathname.split('/')[2] === 'staff')
    return (
      <div className={`storefront staff-shell ${slug}`}>
        <a className="skip-link" href="#main-content">
          Skip to content
        </a>
        <RouteFocus />
        <StaffHeader />
        <main id="main-content" tabIndex={-1}>
          <Outlet />
        </main>
        <footer className="site-footer">
          <p className="container small">
            Fictional demonstration. Payments and emails are simulated.
          </p>
        </footer>
      </div>
    );
  return (
    <div className={`storefront ${slug}`}>
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>
      <RouteFocus />
      <Header />
      <main id="main-content" tabIndex={-1}>
        <Outlet />
      </main>
      <section
        className="values-strip container"
        aria-label="About this demonstration"
      >
        <div>
          <Icon name="box" />
          <strong>Thoughtfully selected</strong>
          <p>A small, fictional everyday collection.</p>
        </div>
        <div>
          <Icon name="shield" />
          <strong>Safe to explore</strong>
          <p>Simulated checkout. No real charges.</p>
        </div>
        <div>
          <Icon name="person" />
          <strong>Your own space</strong>
          <p>Shop-specific accounts and orders.</p>
        </div>
      </section>
      <footer className="site-footer">
        <div className="container footer-inner">
          <div>
            <Link to={`/${slug}`} className="footer-brand">
              {merchant.name}
            </Link>
            <p>Everyday, thoughtfully chosen.</p>
          </div>
          <nav aria-label="Footer navigation">
            <Link to={`/${slug}/catalogue`}>Explore collection</Link>
            <Link to={`/${slug}/account`}>Your account</Link>
            <Link to={`/${slug}/support`}>Customer support</Link>
            <Link to="/">Change shop</Link>
          </nav>
          <p className="small">
            Fictional demonstration
            <br />
            Payments and fulfilment are simulated.
            <br />
            AI-generated product illustrations from the AI Customer Resolution
            Platform fictional catalogue.
          </p>
        </div>
      </footer>
    </div>
  );
}

function NotFound() {
  return (
    <div className="container section-space">
      <EmptyState title="This page has wandered off.">
        <Link className="button" to="/">
          Choose a shop
        </Link>
      </EmptyState>
    </div>
  );
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<MerchantSelection />} />
      <Route
        path=":slug"
        element={
          <ShopProvider>
            <ShopLayout />
          </ShopProvider>
        }
      >
        <Route index element={<HomePage />} />
        <Route path="catalogue" element={<CataloguePage />} />
        <Route path="products/:productId" element={<ProductPage />} />
        <Route path="login" element={<AuthPage mode="login" />} />
        <Route path="register" element={<AuthPage mode="register" />} />
        <Route
          path="account"
          element={
            <RequireAccount>
              <AccountPage />
            </RequireAccount>
          }
        />
        <Route
          path="cart"
          element={
            <RequireAccount>
              <CartPage />
            </RequireAccount>
          }
        />
        <Route
          path="checkout"
          element={
            <RequireAccount>
              <CheckoutPage />
            </RequireAccount>
          }
        />
        <Route
          path="orders"
          element={
            <RequireAccount>
              <OrdersPage />
            </RequireAccount>
          }
        />
        <Route
          path="messages"
          element={
            <RequireAccount>
              <MessagesPage />
            </RequireAccount>
          }
        />
        <Route
          path="support"
          element={
            <RequireAccount>
              <SupportPage />
            </RequireAccount>
          }
        />
        {SupportInspectorPage && (
          <Route
            path="support/inspector"
            element={
              <RequireAccount>
                <Suspense
                  fallback={<LoadingState label="Opening the inspector…" />}
                >
                  <SupportInspectorPage />
                </Suspense>
              </RequireAccount>
            }
          />
        )}
        <Route path="staff/support" element={<StaffSupportPage />} />
        <Route
          path="orders/:orderId"
          element={
            <RequireAccount>
              <OrderDetailsPage />
            </RequireAccount>
          }
        />
        <Route
          path="*"
          element={
            <div className="container">
              <PageHeading title="Page not found" />
              <Link to="../catalogue">Browse the collection</Link>
            </div>
          }
        />
      </Route>
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}
