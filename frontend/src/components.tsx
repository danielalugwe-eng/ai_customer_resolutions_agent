import { useEffect, useRef, useState, ViewTransition } from 'react';
import type { ComponentProps, ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { Icon } from './icons';
import type { IconName } from './icons';
import type {
  OrderPolicyContext,
  Product,
  ProductImage,
  ProductPreview,
  Variant,
} from './types';

export function PriceDisplay({
  amount,
  currency,
}: {
  amount: number;
  currency: string;
}) {
  return (
    <span>
      {new Intl.NumberFormat('en-US', { style: 'currency', currency }).format(
        amount / 100,
      )}
    </span>
  );
}

export function humanize(value: string) {
  return value
    .replaceAll('_', ' ')
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

/** What a customer chooses between. A single item and a pair need no count. */
export function attributesLabel(attributes: Record<string, string | number>) {
  return Object.entries(attributes)
    .filter(
      ([name, value]) =>
        name !== 'sale_unit' &&
        !(
          name === 'pieces_per_sale_unit' &&
          (value === 1 || attributes.sale_unit === 'pair')
        ),
    )
    .map(([name, value]) => `${humanize(name)}: ${value}`)
    .join(' · ');
}

export function ProductVisual({
  image,
  name,
  className = '',
  eager = false,
  labelled = true,
}: {
  image: ProductImage;
  name: string;
  className?: string;
  /** For the main picture of a page, which is always in view. */
  eager?: boolean;
  /** Without a label, the page itself must say that its pictures are AI-generated. */
  labelled?: boolean;
}) {
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  const reviewCandidate = image.status === 'review_candidate';
  const displayable = image.status === 'available' || reviewCandidate;
  const unavailable =
    displayable && image.url !== null && image.url === failedUrl;
  const disclosure = (
    <span
      className="image-disclosure"
      title={
        reviewCandidate
          ? 'Owner-preview candidate: mapping, visual and applicable usage-rights approval pending. AI-generated fictional product.'
          : 'AI-generated illustration from the AI Customer Resolution Platform fictional catalogue'
      }
    >
      {reviewCandidate && (
        <>
          <strong>Pending approval</strong> ·{' '}
        </>
      )}
      AI-generated image
    </span>
  );
  if (displayable && image.url && !unavailable) {
    return (
      <div className={`product-visual available ${className}`}>
        <img
          src={image.url}
          alt={image.alt_text}
          loading={eager ? 'eager' : 'lazy'}
          onError={() => setFailedUrl(image.url)}
        />
        {(labelled || reviewCandidate) && disclosure}
      </div>
    );
  }
  return (
    <div
      className={`product-visual placeholder ${className}`}
      role="img"
      aria-label={`${name}: product photograph ${unavailable ? 'unavailable' : 'pending review'}`}
    >
      <svg viewBox="0 0 96 96" aria-hidden="true" focusable="false">
        <path d="m48 18 28 15v30L48 79 20 63V33zM20 33l28 16 28-16M48 49v30M34 26l28 16" />
      </svg>
      <span>
        {unavailable ? 'Photograph unavailable' : 'Photograph under review'}
      </span>
      {reviewCandidate && disclosure}
    </div>
  );
}

/**
 * A product picture that moves from a card to the product page. The browser needs
 * one name per picture, so show a product only once on a page that uses this.
 */
export function MovingProductVisual({
  productId,
  ...visual
}: { productId: string } & ComponentProps<typeof ProductVisual>) {
  return (
    <ViewTransition
      name={`product-${productId}`}
      share="product-picture"
      default="none"
    >
      <ProductVisual {...visual} />
    </ViewTransition>
  );
}

export function StockIndicator({ available }: { available: number }) {
  return (
    <span className={`stock ${available > 0 ? '' : 'unavailable'}`}>
      <span aria-hidden="true">●</span>{' '}
      {available > 0 ? `${available} available` : 'Out of stock'}
    </span>
  );
}

export function ProductCard({
  product,
  slug,
}: {
  product: Product;
  slug: string;
}) {
  const { name, category, image } = product;
  const preview: ProductPreview = { name, category, image };
  return (
    <article className="product-card">
      <Link
        to={`/${slug}/products/${product.id}`}
        state={{ preview }}
        className="product-card-link"
      >
        <MovingProductVisual
          productId={product.id}
          image={image}
          name={name}
          labelled={false}
        />
        <div className="product-card-copy">
          <p className="eyebrow">{humanize(product.category)}</p>
          <h3>{product.name}</h3>
          <div className="product-card-meta">
            <span className="price">
              {product.variants.length > 1 && 'From '}
              <PriceDisplay
                amount={product.price_from_minor}
                currency={product.currency}
              />
            </span>
            <Icon name="arrow" />
          </div>
          <p className="muted small">
            {product.variants.length > 1
              ? `${product.variants.length} options`
              : 'View details'}
          </p>
        </div>
      </Link>
    </article>
  );
}

export function ProductGrid({
  products,
  slug,
}: {
  products: Product[];
  slug: string;
}) {
  return (
    <div className="product-grid">
      {products.map((product) => (
        <ProductCard key={product.id} product={product} slug={slug} />
      ))}
    </div>
  );
}

const TYPING_PAUSE_MS = 800;

export function QuantitySelector({
  value,
  onChange,
  max,
  label = 'Quantity',
  disabled = false,
  saving = false,
  saveWhenDone = false,
}: {
  value: number;
  onChange: (quantity: number) => void;
  max: number;
  label?: string;
  disabled?: boolean;
  saving?: boolean;
  /** Typed numbers count after a pause, or on leaving the box or pressing Enter. */
  saveWhenDone?: boolean;
}) {
  // Text that is not chosen yet, such as an empty box or the first digit of 12.
  const [draft, setDraft] = useState<string | null>(null);
  const [refused, setRefused] = useState(false);
  const pause = useRef(0);
  useEffect(() => () => window.clearTimeout(pause.current), []);

  function choose(text: string) {
    const next = Number(text);
    const allowed = Number.isInteger(next) && next >= 1 && next <= max;
    if (allowed && next !== value) onChange(next);
    return allowed;
  }

  function finish() {
    window.clearTimeout(pause.current);
    if (!saveWhenDone || draft === null) return;
    setRefused(!choose(draft));
    setDraft(null);
  }

  return (
    <>
      <label className="quantity-label">
        {label}
        <input
          type="number"
          min="1"
          max={Math.max(1, max)}
          step="1"
          required
          value={draft ?? value}
          disabled={disabled}
          readOnly={saving}
          onChange={(event) => {
            const text = event.target.value;
            setRefused(false);
            // The arrows of the box send a plain event; typing says what was typed.
            const typed = Boolean(
              (event.nativeEvent as Partial<InputEvent>).inputType,
            );
            window.clearTimeout(pause.current);
            if (saveWhenDone && typed) {
              setDraft(text);
              // A number that is not possible may be half typed, so it waits.
              pause.current = window.setTimeout(() => {
                if (choose(text)) setDraft(null);
              }, TYPING_PAUSE_MS);
            } else setDraft(choose(text) ? null : text);
          }}
          onBlur={finish}
          onKeyDown={(event) => {
            if (event.key === 'Enter') finish();
          }}
        />
      </label>
      {refused && (
        <p className="field-error" role="alert">
          Not changed. Choose a number from 1 to {Math.max(1, max)}.
        </p>
      )}
    </>
  );
}

export function VariantSelector({
  variants,
  value,
  onChange,
}: {
  variants: Variant[];
  value: string;
  onChange: (id: string) => void;
}) {
  return (
    <fieldset className="variant-selector">
      <legend>Choose an option</legend>
      <div className="variant-options">
        {variants.map((variant) => (
          <label
            key={variant.id}
            className={value === variant.id ? 'selected' : ''}
          >
            <input
              type="radio"
              name="variant"
              value={variant.id}
              checked={value === variant.id}
              onChange={() => onChange(variant.id)}
              disabled={variant.available_quantity === 0}
            />
            <span>
              {attributesLabel(variant.attributes) || 'Standard'}
              {variant.available_quantity === 0 && ' · sold out'}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function LoadingState({
  label = 'Loading the shop…',
}: {
  label?: string;
}) {
  return (
    <div className="state-panel" role="status">
      <span className="spinner" aria-hidden="true" />
      {label}
    </div>
  );
}

/** Grey shapes in the size of the content that is loading. */
export function Skeleton({
  shape,
  rows,
  label,
}: {
  shape: 'conversations' | 'messages' | 'cases' | 'products' | 'details';
  rows: number;
  /** Read aloud. Leave it out when another part of the page already says it. */
  label?: string;
}) {
  return (
    <div className={`skeleton ${shape}`} role={label && 'status'}>
      {Array.from({ length: rows }, (_, row) => (
        <span key={row} className="skeleton-row" aria-hidden="true" />
      ))}
      {label && <span className="sr-only">{label}</span>}
    </div>
  );
}

export function ErrorState({
  message,
  retry,
}: {
  message: string;
  retry?: () => void;
}) {
  return (
    <div className="error-panel" role="alert">
      <p>{message}</p>
      {retry && (
        <button className="button secondary" onClick={retry}>
          Try again
        </button>
      )}
    </div>
  );
}

/** Takes the keyboard position, so the page also moves to a message that is out of view. */
export function Attention({ children }: { children: ReactNode }) {
  const panel = useRef<HTMLDivElement>(null);
  useEffect(() => panel.current?.focus(), []);
  return (
    <div ref={panel} tabIndex={-1} className="attention">
      {children}
    </div>
  );
}

export function CopyButton({ text, label }: { text: string; label: string }) {
  const [result, setResult] = useState('');
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setResult('Copied');
    } catch {
      setResult('Could not copy. Select the text instead.');
    }
  }
  return (
    <span className="copy-action">
      <button type="button" className="quiet-button" onClick={copy}>
        {label}
      </button>{' '}
      <span role="status" className="small muted">
        {result}
      </span>
    </span>
  );
}

export function EmptyState({
  title,
  icon = 'box',
  children,
}: {
  title: string;
  icon?: IconName;
  children?: ReactNode;
}) {
  return (
    <div className="empty-panel">
      <div className="empty-icon" aria-hidden="true">
        <Icon name={icon} />
      </div>
      <h2>{title}</h2>
      {children}
    </div>
  );
}

export function Notice({
  children,
  tone = 'info',
}: {
  children: ReactNode;
  tone?: 'info' | 'success' | 'problem';
}) {
  return (
    <div className={`notice ${tone}`} role="status">
      {children}
    </div>
  );
}

export function PolicyApplicability({
  context,
}: {
  context: OrderPolicyContext | null | undefined;
}) {
  const unbound =
    context?.binding_state === 'UNBOUND_DEMO' &&
    context.policy_bundle_id === null &&
    context.policy_version === null &&
    context.policy_content_sha256 === null &&
    context.human_review_required === true;
  return (
    <section className="notice info" aria-label="Order policy applicability">
      <h2>Order policy applicability</h2>
      <p>
        {unbound
          ? 'This is a simulated purchase. No approved commercial policy was attached to this order.'
          : 'Policy applicability for this order is not recorded.'}
      </p>
      <p>Policy applicability requires human review.</p>
    </section>
  );
}

export function PageHeading({
  eyebrow,
  title,
  children,
}: {
  eyebrow?: string;
  title: string;
  children?: ReactNode;
}) {
  return (
    <div className="page-heading">
      {eyebrow && <p className="eyebrow">{eyebrow}</p>}
      <h1>{title}</h1>
      {children}
    </div>
  );
}
