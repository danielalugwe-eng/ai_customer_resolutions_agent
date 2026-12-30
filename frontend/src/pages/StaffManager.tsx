import { useEffect, useRef, useState } from 'react';
import { ApiError, api, errorMessage } from '../api';
import {
  attributesLabel,
  ErrorState,
  humanize,
  Notice,
  Skeleton,
} from '../components';
import { useShop } from '../shop';
import { ManagerNames } from './ManagerNames';
import { ManagerPolicies } from './ManagerPolicies';

interface Option {
  sku: string;
  product: string;
  attributes: Record<string, string | number>;
}

interface Overview {
  generated_at: string;
  catalogue: { products: number; variants: number };
  stock: {
    low_stock_level: number;
    low: (Option & { available: number })[];
  };
  orders: Record<string, number>;
  refunds: Record<string, number>;
  support_cases: Record<string, number>;
  customer_messages: number;
  ai: { support_model_mode: string; environment: string };
  recent_events: { event: string; target: string; at: string }[];
}

const ANSWERS: Record<string, string> = {
  deterministic: 'Written rules',
  ollama: 'A language model on this computer reads the question',
  openai: 'An online language model, when it is switched on',
};

function optionName({ product, attributes }: Option) {
  const choice = attributesLabel(attributes);
  return choice ? `${product} (${choice})` : product;
}

const NOT_A_MANAGER = 'MANAGER_REQUIRED';

// Lists a state count as "name: n", or says there are none.
function countLine(label: string, counts: Record<string, number>) {
  const parts = Object.entries(counts).map(
    ([state, total]) => `${state}: ${total}`,
  );
  return `${label}: ${parts.length ? parts.join(', ') : 'none yet'}`;
}

interface PriceRow extends Option {
  id: string;
  product_id: string;
  price_minor: number;
}

interface PriceList {
  currency: string;
  variants: PriceRow[];
}

// A price is typed in dollars and cents, and sent in cents. Anything the server would refuse is
// caught here first, so the Manager sees the reason at once.
function parseDollarsToCents(text: string): number | null {
  const cleaned = text.trim().replace(/^\$/, '').replace(/,/g, '');
  if (!/^\d{1,7}(\.\d{1,2})?$/.test(cleaned)) return null;
  const cents = Math.round(Number(cleaned) * 100);
  return cents >= 0 && cents <= 1_000_000 ? cents : null;
}

export function StaffManager({
  csrfToken,
  sameAccount,
  onSessionEnded,
}: {
  csrfToken: string;
  sameAccount: () => Promise<boolean>;
  onSessionEnded: () => void;
}) {
  const { base } = useShop();
  const [open, setOpen] = useState(false);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [prices, setPrices] = useState<PriceList | null>(null);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [priceNotice, setPriceNotice] = useState('');
  const [notManager, setNotManager] = useState(false);
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);
  const live = useRef(true);

  async function loadPrices() {
    const found = await api<PriceList>(`${base}/staff/manager/prices`);
    if (live.current) setPrices(found);
  }

  async function savePrice(row: PriceRow) {
    const cents = parseDollarsToCents(drafts[row.id] ?? '');
    if (cents === null) {
      setPriceNotice(
        `Type a price for ${optionName(row)} between 0 and 10000.00 dollars, with at most two decimals.`,
      );
      return;
    }
    setPriceNotice('');
    try {
      const saved = await api<PriceRow>(
        `${base}/staff/manager/prices/${encodeURIComponent(row.id)}`,
        {
          method: 'POST',
          headers: { 'X-CSRF-Token': csrfToken },
          body: JSON.stringify({ price_minor: cents }),
        },
      );
      if (!live.current) return;
      setPrices((current) =>
        current
          ? {
              ...current,
              variants: current.variants.map((item) =>
                item.id === saved.id
                  ? { ...item, price_minor: saved.price_minor }
                  : item,
              ),
            }
          : current,
      );
      setDrafts((current) => ({ ...current, [row.id]: '' }));
      setPriceNotice(
        `${optionName(row)} now costs ${(saved.price_minor / 100).toFixed(2)} dollars. The change is in the record list.`,
      );
    } catch (reason) {
      if (!live.current) return;
      if (reason instanceof ApiError && reason.status === 401) onSessionEnded();
      else setPriceNotice(errorMessage(reason));
    }
  }

  // An answer for a person who has signed out must not reach the next one.
  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
    };
  }, []);

  async function load() {
    setOpen(true);
    setPending(true);
    setError('');
    setNotManager(false);
    try {
      const found = await api<Overview>(`${base}/staff/manager/overview`);
      const same = await sameAccount();
      if (!live.current) return;
      if (same) {
        setOverview(found);
        await loadPrices();
      } else setError('We could not check who is signed in. Try again.');
    } catch (reason) {
      if (!live.current) return;
      if (reason instanceof ApiError && reason.status === 401) onSessionEnded();
      else if (reason instanceof ApiError && reason.code === NOT_A_MANAGER)
        setNotManager(true);
      else setError(errorMessage(reason));
    } finally {
      if (live.current) setPending(false);
    }
  }

  return (
    <section className="staff-refunds" aria-labelledby="staff-manager-heading">
      <h2 id="staff-manager-heading">Manager control room</h2>
      <p className="muted">
        A view of this shop: stock, orders, refunds, support cases and recent
        records. A Manager can also change prices, product names and shop rules.
        Each change is written to the records.
      </p>
      <button className="button secondary" disabled={pending} onClick={load}>
        {open ? 'Refresh control room' : 'Open control room'}
      </button>
      {open &&
        (notManager ? (
          <Notice>Only this shop's Manager can open the control room.</Notice>
        ) : error ? (
          <ErrorState message={error} />
        ) : !overview ? (
          <Skeleton shape="cases" rows={3} label="Loading the control room…" />
        ) : (
          <div className="manager-overview">
            <ul className="message-list">
              <li>
                <h3>Catalogue</h3>
                <p>
                  {overview.catalogue.products} products,{' '}
                  {overview.catalogue.variants} variants.
                </p>
              </li>
              <li>
                <h3>Low stock</h3>
                {overview.stock.low.length === 0 ? (
                  <p>
                    Nothing at or below {overview.stock.low_stock_level}{' '}
                    available.
                  </p>
                ) : (
                  <ul>
                    {overview.stock.low.map((row) => (
                      <li key={row.sku}>
                        {optionName(row)}: {row.available} available
                      </li>
                    ))}
                  </ul>
                )}
              </li>
              <li>
                <h3>Orders, refunds and cases</h3>
                <p>{countLine('Orders', overview.orders)}</p>
                <p>{countLine('Refunds', overview.refunds)}</p>
                <p>{countLine('Support cases', overview.support_cases)}</p>
                <p>Customer messages sent: {overview.customer_messages}</p>
              </li>
              <li>
                <h3>Support chat</h3>
                <p>
                  Reads messages with:{' '}
                  {ANSWERS[overview.ai.support_model_mode] ??
                    overview.ai.support_model_mode}
                </p>
              </li>
              <li>
                <h3>Prices</h3>
                {!prices ? (
                  <p>Loading prices…</p>
                ) : (
                  <table>
                    <caption className="small muted">
                      Prices in US dollars. Orders already placed keep the price
                      they were sold at.
                    </caption>
                    <thead>
                      <tr>
                        <th scope="col">Option</th>
                        <th scope="col">Now</th>
                        <th scope="col">New price</th>
                        <th scope="col">
                          <span className="sr-only">Save</span>
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {prices.variants.map((row) => (
                        <tr key={row.id}>
                          <td>{optionName(row)}</td>
                          <td>${(row.price_minor / 100).toFixed(2)}</td>
                          <td>
                            <label>
                              <span className="sr-only">
                                New price for {optionName(row)}
                              </span>
                              <input
                                inputMode="decimal"
                                value={drafts[row.id] ?? ''}
                                placeholder="e.g. 49.00"
                                onChange={(event) =>
                                  setDrafts((current) => ({
                                    ...current,
                                    [row.id]: event.target.value,
                                  }))
                                }
                              />
                            </label>
                          </td>
                          <td>
                            <button
                              className="button secondary"
                              onClick={() => savePrice(row)}
                            >
                              Save{' '}
                              <span className="sr-only">
                                price for {optionName(row)}
                              </span>
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
                {priceNotice && <Notice>{priceNotice}</Notice>}
              </li>
              {prices && (
                <li>
                  <ManagerNames
                    csrfToken={csrfToken}
                    rows={prices.variants}
                    onSessionEnded={onSessionEnded}
                    onRenamed={(saved) =>
                      setPrices((current) =>
                        current
                          ? {
                              ...current,
                              variants: current.variants.map((item) =>
                                item.product_id === saved.product_id
                                  ? { ...item, product: saved.product }
                                  : item,
                              ),
                            }
                          : current,
                      )
                    }
                  />
                </li>
              )}
              <li>
                <ManagerPolicies
                  csrfToken={csrfToken}
                  onSessionEnded={onSessionEnded}
                />
              </li>
              <li>
                <h3>Recent records</h3>
                {overview.recent_events.length === 0 ? (
                  <p>No records yet.</p>
                ) : (
                  <ul>
                    {overview.recent_events.map((item, index) => (
                      <li key={`${item.at}-${index}`} title={item.target}>
                        {humanize(
                          item.event
                            .replace('simulation.', '')
                            .replace('.', ' '),
                        )}{' '}
                        ·{' '}
                        {new Date(item.at).toLocaleString('en-US', {
                          dateStyle: 'medium',
                          timeStyle: 'short',
                        })}
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            </ul>
          </div>
        ))}
    </section>
  );
}
