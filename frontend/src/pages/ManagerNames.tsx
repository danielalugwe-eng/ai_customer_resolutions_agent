import { useEffect, useRef, useState } from 'react';
import { ApiError, api, errorMessage } from '../api';
import { Notice } from '../components';
import { useShop } from '../shop';

interface NameRow {
  product_id: string;
  product: string;
}

const MAX_NAME = 80;

// One line per product, although a product can have several options in the price list.
export function ManagerNames({
  csrfToken,
  rows,
  onRenamed,
  onSessionEnded,
}: {
  csrfToken: string;
  rows: NameRow[];
  onRenamed: (saved: NameRow) => void;
  onSessionEnded: () => void;
}) {
  const { base } = useShop();
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [notice, setNotice] = useState('');
  const [saving, setSaving] = useState(false);
  const live = useRef(true);
  const products = [
    ...new Map(rows.map((row) => [row.product_id, row])).values(),
  ];

  // An answer for a person who has signed out must not reach the next one.
  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
    };
  }, []);

  async function save(row: NameRow) {
    const name = (drafts[row.product_id] ?? '').trim();
    if (!name) {
      setNotice(`Type a new name for ${row.product}.`);
      return;
    }
    setNotice('');
    setSaving(true);
    try {
      const saved = await api<NameRow>(
        `${base}/staff/manager/products/${encodeURIComponent(row.product_id)}/name`,
        {
          method: 'POST',
          headers: { 'X-CSRF-Token': csrfToken },
          body: JSON.stringify({ name }),
        },
      );
      if (!live.current) return;
      onRenamed(saved);
      setDrafts((current) => ({ ...current, [row.product_id]: '' }));
      setNotice(`${row.product} is now called ${saved.product}.`);
    } catch (reason) {
      if (!live.current) return;
      if (reason instanceof ApiError && reason.status === 401) onSessionEnded();
      else setNotice(errorMessage(reason));
    } finally {
      if (live.current) setSaving(false);
    }
  }

  return (
    <>
      <h3>Product names</h3>
      <p className="small muted">
        Orders already placed keep the name they were sold under.
      </p>
      <ul>
        {products.map((row) => (
          <li key={row.product_id}>
            <label>
              New name for {row.product}{' '}
              <input
                maxLength={MAX_NAME}
                value={drafts[row.product_id] ?? ''}
                onChange={(event) =>
                  setDrafts((current) => ({
                    ...current,
                    [row.product_id]: event.target.value,
                  }))
                }
              />
            </label>{' '}
            <button
              className="button secondary"
              disabled={saving}
              onClick={() => save(row)}
            >
              Rename {row.product}
            </button>
          </li>
        ))}
      </ul>
      {notice && <Notice>{notice}</Notice>}
    </>
  );
}
