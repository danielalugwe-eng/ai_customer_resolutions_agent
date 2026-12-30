import { useEffect, useLayoutEffect, useMemo, useState } from 'react';
import type { FormEvent } from 'react';
import {
  Link,
  useLocation,
  useNavigationType,
  useParams,
  useSearchParams,
} from 'react-router-dom';
import { api, errorMessage } from '../api';
import {
  EmptyState,
  ErrorState,
  humanize,
  LoadingState,
  MovingProductVisual,
  Notice,
  PageHeading,
  PriceDisplay,
  ProductGrid,
  QuantitySelector,
  Skeleton,
  StockIndicator,
  VariantSelector,
} from '../components';
import { Icon, ShopMark } from '../icons';
import { ProductSlider } from '../ProductSlider';
import { useShop } from '../shop';
import { slidesFor } from '../slides';
import type {
  Cart,
  Category,
  Product,
  ProductPage as ProductPageResult,
  ProductPreview,
} from '../types';

const EDIT_SIZE = 4;

export function HomePage() {
  const { slug, base } = useShop();
  const [products, setProducts] = useState<Product[] | null>(null);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let active = true;
    setError('');
    api<ProductPageResult>(`${base}/products?limit=100`)
      .then((result) => {
        if (active) setProducts(result.items);
      })
      .catch((reason: unknown) => {
        if (active) setError(errorMessage(reason));
      });
    return () => {
      active = false;
    };
  }, [base, retry]);
  const slides = useMemo(
    () => slidesFor(slug, products ?? []),
    [slug, products],
  );
  const pictures = (products ?? [])
    .flatMap(({ image }) =>
      image.status === 'available' && image.url ? [image.url] : [],
    )
    .slice(0, 3);
  return (
    <>
      {slides.length === 3 || (!products && !error) ? (
        <>
          <h1 className="sr-only">Made for your kind of day.</h1>
          {products ? (
            <ProductSlider key={slug} slides={slides} slug={slug} />
          ) : (
            <div className="slider waiting" />
          )}
        </>
      ) : (
        <section className="hero container">
          <div className="hero-copy">
            <p className="eyebrow">Good things for everyday living</p>
            <h1>
              Made for
              <br />
              <em>your kind of day.</em>
            </h1>
            <p>
              Find a little something for your wardrobe, your home, and the
              moments in between.
            </p>
            <Link className="button" to={`/${slug}/catalogue`}>
              Explore the collection <Icon name="arrow" />
            </Link>
            <span className="hero-note">
              A fictional collection, thoughtfully put together.
            </span>
          </div>
          <div className="hero-art" aria-hidden="true">
            <span className="art-ring ring-one" />
            <span className="art-ring ring-two" />
            <span className="art-leaf leaf-one" />
            <span className="art-leaf leaf-two" />
            <span className="art-line" />
            {pictures.length === 3 ? (
              <>
                {pictures.map((url) => (
                  <img key={url} src={url} alt="" />
                ))}
                <span className="image-disclosure">AI-generated images</span>
              </>
            ) : (
              (products || error) && <ShopMark slug={slug} />
            )}
          </div>
        </section>
      )}
      <section className="container collection-section">
        <div className="section-heading">
          <div>
            <p className="eyebrow">A few things to discover</p>
            <h2>The everyday edit</h2>
          </div>
          <Link className="text-link" to={`/${slug}/catalogue`}>
            Shop all <Icon name="arrow" />
          </Link>
        </div>
        {error ? (
          <ErrorState
            message={error}
            retry={() => setRetry((value) => value + 1)}
          />
        ) : products ? (
          <ProductGrid products={products.slice(0, EDIT_SIZE)} slug={slug} />
        ) : (
          <Skeleton
            shape="products"
            rows={4}
            label="Finding your everyday favourites…"
          />
        )}
      </section>
      <section className="editorial-banner container">
        <span className="editorial-symbol">
          <ShopMark slug={slug} />
        </span>
        <div>
          <p className="eyebrow">Room for a little intention</p>
          <h2>
            Good choices start
            <br />
            with a closer look.
          </h2>
        </div>
        <p>
          Explore the details, choose your option, and try a safe simulated
          checkout. Your shop keeps your cart and orders in one place.
        </p>
      </section>
    </>
  );
}

export function CataloguePage() {
  const { base, slug } = useShop();
  const [params, setParams] = useSearchParams();
  const search = params.get('search') ?? '';
  const category = params.get('category') ?? '';
  const sort = params.get('sort') ?? '';
  const offset = Math.max(0, Number(params.get('offset')) || 0);
  const [input, setInput] = useState(search);
  const [result, setResult] = useState<ProductPageResult | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    setInput(search);
  }, [search]);
  useEffect(() => {
    let active = true;
    setError('');
    setResult(null);
    const query = new URLSearchParams({
      search,
      category,
      limit: '24',
      offset: String(offset),
    });
    if (sort) query.set('sort', sort);
    Promise.all([
      api<ProductPageResult>(`${base}/products?${query}`),
      api<{ items: Category[] }>(`${base}/categories`),
    ])
      .then(([products, filters]) => {
        if (active) {
          setResult(products);
          setCategories(filters.items);
        }
      })
      .catch((reason: unknown) => {
        if (active) setError(errorMessage(reason));
      });
    return () => {
      active = false;
    };
  }, [base, search, category, sort, offset, retry]);
  function updateFilters(
    nextSearch: string,
    nextCategory: string,
    nextOffset = 0,
    nextSort = sort,
  ) {
    const next = new URLSearchParams();
    if (nextSearch) next.set('search', nextSearch);
    if (nextCategory) next.set('category', nextCategory);
    if (nextSort) next.set('sort', nextSort);
    if (nextOffset) next.set('offset', String(nextOffset));
    setParams(next);
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    updateFilters(input.trim(), category);
  }
  return (
    <section className="container section-space">
      <PageHeading eyebrow="The collection" title="Everyday essentials.">
        <p>Take your time. Find something that fits your day.</p>
      </PageHeading>
      <div className="catalogue-toolbar">
        <form className="search-form" role="search" onSubmit={submit}>
          <label htmlFor="catalogue-search" className="sr-only">
            Search products
          </label>
          <input
            id="catalogue-search"
            type="search"
            value={input}
            onChange={(event) => setInput(event.target.value)}
            placeholder="Find your next favourite…"
            maxLength={100}
          />
          <button className="button" type="submit">
            Search
          </button>
        </form>
        <label className="category-filter">
          Category
          <select
            value={category}
            onChange={(event) => updateFilters(search, event.target.value)}
          >
            <option value="">All categories</option>
            {categories.map((item) => (
              <option value={item.slug} key={item.id}>
                {item.name}
              </option>
            ))}
          </select>
        </label>
        <label className="category-filter">
          Sort by
          <select
            value={sort}
            onChange={(event) =>
              updateFilters(search, category, 0, event.target.value)
            }
          >
            <option value="">Name</option>
            <option value="price_low">Price, lowest first</option>
            <option value="price_high">Price, highest first</option>
          </select>
        </label>
      </div>
      <div className="results-meta">
        <p className="muted small" role="status">
          {result
            ? `${result.total} ${result.total === 1 ? 'product' : 'products'}${search ? ` matching “${search}”` : ''}`
            : 'Loading products…'}
        </p>
        {(search || category) && (
          <button
            className="quiet-button"
            onClick={() => updateFilters('', '')}
          >
            Clear filters
          </button>
        )}
      </div>
      {error ? (
        <ErrorState
          message={error}
          retry={() => setRetry((value) => value + 1)}
        />
      ) : !result ? (
        <Skeleton shape="products" rows={8} />
      ) : result.items.length ? (
        <>
          <h2 className="sr-only">Products</h2>
          <ProductGrid products={result.items} slug={slug} />
          {result.total > 24 && (
            <nav className="pagination" aria-label="Catalogue pages">
              <button
                className="button secondary"
                disabled={offset === 0}
                onClick={() =>
                  updateFilters(search, category, Math.max(0, offset - 24))
                }
              >
                Previous
              </button>
              <button
                className="button secondary"
                disabled={offset + result.items.length >= result.total}
                onClick={() => updateFilters(search, category, offset + 24)}
              >
                Next
              </button>
            </nav>
          )}
        </>
      ) : (
        <EmptyState title="No matches just yet." icon="search">
          <p>Try another search or choose a different category.</p>
          <button
            className="button secondary"
            onClick={() => updateFilters('', '')}
          >
            Show all products
          </button>
        </EmptyState>
      )}
    </section>
  );
}

export function ProductPage() {
  const { productId = '' } = useParams();
  // Only right after a click on a product card. The browser also keeps it for a reload
  // and for Back, when the name or the approval of the picture may have changed.
  const { state } = useLocation();
  const clicked = useNavigationType() === 'PUSH';
  const preview: ProductPreview | undefined = clicked
    ? state?.preview
    : undefined;
  const { base, slug } = useShop();
  const [product, setProduct] = useState<Product | null>(null);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  // Not useEffect: React would ask the server only after the picture has moved.
  useLayoutEffect(() => {
    let active = true;
    setProduct(null);
    setError('');
    api<Product>(`${base}/products/${encodeURIComponent(productId)}`)
      .then((result) => {
        if (active) setProduct(result);
      })
      .catch((reason: unknown) => {
        if (active) setError(errorMessage(reason));
      });
    return () => {
      active = false;
    };
  }, [base, productId, retry]);
  const shown = product ?? preview;
  return (
    <section className="container section-space">
      <Link className="back-link" to={`/${slug}/catalogue`}>
        ← Back to the collection
      </Link>
      {error ? (
        <ErrorState
          message={error}
          retry={() => setRetry((value) => value + 1)}
        />
      ) : shown ? (
        <div className="product-detail-grid">
          <MovingProductVisual
            productId={productId}
            image={shown.image}
            name={shown.name}
            className="detail-visual"
            eager
          />
          <div className="product-details">
            <p className="eyebrow">{humanize(shown.category)}</p>
            <h1>{shown.name}</h1>
            {product ? (
              <ProductDetails key={product.id} product={product} />
            ) : (
              <Skeleton
                shape="details"
                rows={3}
                label="Taking a closer look…"
              />
            )}
          </div>
        </div>
      ) : (
        <LoadingState label="Taking a closer look…" />
      )}
    </section>
  );
}

function ProductDetails({ product }: { product: Product }) {
  const { slug, base, user, mutate, updateCart } = useShop();
  const [variantId, setVariantId] = useState(
    product.variants.find((item) => item.available_quantity > 0)?.id ??
      product.variants[0].id,
  );
  const [quantity, setQuantity] = useState(1);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const [added, setAdded] = useState(false);
  const variant = product.variants.find((item) => item.id === variantId)!;
  async function add() {
    setPending(true);
    setError('');
    setAdded(false);
    try {
      const cart = await api<Cart>(`${base}/cart`);
      const existing =
        cart.items.find((item) => item.variant_id === variant.id)?.quantity ??
        0;
      await mutate<Cart>(`/cart/items/${variant.id}`, 'PUT', {
        quantity: existing + quantity,
      });
      updateCart();
      setAdded(true);
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setPending(false);
    }
  }
  return (
    <>
      <p className="detail-price">
        <PriceDisplay
          amount={variant.price_minor}
          currency={variant.currency}
        />
        <span className="small muted"> / {variant.sale_unit}</span>
      </p>
      {product.description && (
        <p className="product-description">{product.description}</p>
      )}
      <StockIndicator available={variant.available_quantity} />
      <hr />
      <VariantSelector
        variants={product.variants}
        value={variant.id}
        onChange={(id) => {
          setVariantId(id);
          setQuantity(1);
          setAdded(false);
          setError('');
        }}
      />
      <form
        className="add-to-cart"
        onSubmit={(event) => {
          event.preventDefault();
          add();
        }}
      >
        <QuantitySelector
          key={variant.id}
          value={quantity}
          onChange={setQuantity}
          max={variant.available_quantity}
          disabled={pending || variant.available_quantity === 0}
        />
        {user ? (
          <button
            className="button"
            disabled={pending || variant.available_quantity === 0}
          >
            {pending ? 'Adding…' : 'Add to cart'}
            <Icon name="plus" />
          </button>
        ) : (
          <Link
            className="button"
            to={`/${slug}/login?next=${encodeURIComponent(`/${slug}/products/${product.id}`)}`}
          >
            Sign in to add to cart
          </Link>
        )}
      </form>
      {error && <ErrorState message={error} />}
      {added && (
        <Notice tone="success">
          Added to your cart. <Link to={`/${slug}/cart`}>View cart →</Link>
        </Notice>
      )}
      <div className="product-notes">
        <p>
          <strong>Sale unit</strong>
          <span>{variant.sale_unit}</span>
        </p>
        <p>
          <strong>Checkout</strong>
          <span>Simulated payments only</span>
        </p>
      </div>
      <p className="small muted">
        {product.image.status === 'review_candidate'
          ? 'Owner-preview image. Final mapping, visual and usage-rights approval is pending.'
          : product.image.status === 'available'
            ? 'AI-generated product photograph for this fictional catalogue.'
            : 'Product photographs appear after the required visual and usage-rights reviews. This neutral placeholder does not represent the product.'}
      </p>
    </>
  );
}
