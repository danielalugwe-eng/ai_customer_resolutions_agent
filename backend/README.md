# Local retail backend

Like five: PostgreSQL is the shop's notebook. FastAPI is the cashier who checks a shopper's badge, the shelf price and the number of items left. A transaction writes the entire purchase together. Repeating a checkout receipt key returns the same answer.

Use the complete Windows startup guide in [M1_README.md](../M1_README.md). These backend commands assume the root PostgreSQL setup created private `.local/m1.env` and the two isolated databases. No public hosting, real payments, paid model APIs or AI agents are involved.

```powershell
Set-Location E:\ai_customer_resolutions\backend
uv sync --locked --link-mode=copy
$env:M1_ENV_FILE='E:\ai_customer_resolutions\.local\m1.env'
uv run alembic upgrade head
uv run python -m retail.cli seed
```

Run the HTTP process using the root-generated runtime-only configuration:

```powershell
$env:M1_ENV_FILE='E:\ai_customer_resolutions\.local\m1-runtime.env'
uv run uvicorn retail.app:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
```

API: `http://127.0.0.1:8000/api/v1/health`. Interactive API documentation: `http://127.0.0.1:8000/docs`. The frontend's local Vite proxy uses these routes and cookies from a single browser origin. [API.md](API.md) gives exact fields and authorization rules.

The runtime process connects as `m1_runtime`, a non-owner, non-superuser, non-BYPASSRLS role. The application refuses to start with any other kind of account. Administrative CLI and migrations use the separate private migration configuration; never copy its URLs into frontend configuration. Local processes run as the same Windows owner, who can read both private files. This is not a claim of OS-level secret separation. Production security defaults require HTTPS origins and Secure cookies; explicit local HTTP sets `ENVIRONMENT=local,COOKIE_SECURE=false` only for this demonstration.

| Module | Responsibility |
|---|---|
| `retail/settings.py`, `database.py` | Validated settings, masked secrets, engine and transaction-local merchant context |
| `retail/models.py`, `migrations/` | Twenty-four PostgreSQL tables, tenant FKs/checks/indexes/policies/grants; nine forward schema revisions |
| `retail/seed.py` | Pinned accepted source + variant-image mapping, reused original fixture validator, idempotent loading and non-resetting verification |
| `retail/catalogue.py` | Bounded merchant catalogue, categories/search, exact variants/stock, eligible-image or placeholder DTOs |
| `retail/auth.py` | Argon2id, hashed opaque sessions, signed synchronizer CSRF, separate staff namespace and demo audience |
| `retail/commerce.py` | Owned persisted cart, authoritative money, locked transactional simulated checkout and durable attempt replay |
| `retail/orders.py` | Purchase snapshots, ownership and source-compatible deterministic fulfilment |
| `retail/privacy.py` | Controlled anonymization, 24-hour temporary demo cleanup and 365-day audit retention |
| `retail/app.py`, `schemas.py`, `errors.py` | Typed HTTP boundary, strict inputs, sanitized errors, authorization and commit-before-success dependencies |
| `retail/cli.py` | Private seed, staff provisioning, scoped manual/automatic simulation and retention maintenance |

All 208 accepted synthetic source records are preserved in an admin-only `source_records` archive and in their unchanged source file. Runtime tables load the approved two merchants, 18 products, 26 variants, 26 inventory rows and 18 image subjects. Historical fixture customers, passwords, orders, cases and hidden evaluation material are not turned into live login accounts or application support features. Register a new fictional shopper using an `@example.com` address. The repeat seed verifies exact immutable identities/attributes/prices/mapping and source archive, preserves purchased live stock, and refuses partial/conflicting destinations. It never resets inventory to its initial amount.

Staff can be provisioned only from the private local CLI. This prompts for a password without exposing it in arguments or output:

```powershell
$env:M1_ENV_FILE='E:\ai_customer_resolutions\.local\m1.env'
uv run python -m retail.cli provision-staff --merchant juniper --email staff@example.com
```

When a staff member leaves, switch the account off. Their sign-in stops at once and stays ended, colleagues of the same shop can take over their cases, and the change is recorded. The record has no name of who ran the command, because the command line has no signed-in person. `--state on` reverses it; cases that a colleague took over stay with the colleague.

```powershell
uv run python -m retail.cli staff-access --merchant juniper --email staff@example.com --state off
```

The narrow staff HTTP namespace supports login/session/logout and fulfilment advancement, not an administrator dashboard. The private CLI also provisions a separate password-inaccessible simulation operator and can advance an order with an idempotent event key:

```powershell
uv run python -m retail.cli simulate --merchant juniper --order ORDER_UUID --to-state shipped --key owner-demo-ship-0001
uv run python -m retail.cli simulate --merchant juniper --order ORDER_UUID --to-state delivered --key owner-demo-deliver-0001
```

Use the exact UUID from your order confirmation. A manual `--at 2026-11-19T18:00:00+00:00` clock must be offset-aware and no earlier than the existing event. A repeated key cannot advance a second time; a key reused for another target conflicts. These are simulated statuses, never actual shipping promises.

For the hybrid local demonstration, configure `SIMULATION_MODE=automatic` in the private configuration **before starting the API**, then run one scoped worker per merchant:

```powershell
uv run python -m retail.cli simulate-due --merchant juniper --worker
```

Run the corresponding Harbor command in another process. The worker polls every five seconds; new automatic orders become due for shipping after 60 seconds, then delivery after another 60 seconds. These are engineering demonstration timings, not an approved commercial service level. Manual mode freezes due dates for repeatable tests. Controlled one-shot `simulate-due --merchant juniper --at OFFSET_ISO` supports deterministic checkpoints. Customers cannot call the worker or grant themselves staff rights.

Retention maintenance is a separate private administrative process:

```powershell
uv run python -m retail.cli cleanup --merchant juniper --worker
```

Run Harbor separately. It checks once per minute, deletes expired temporary session rows, anonymizes demo identities/cart data after 24 hours, and removes audit records strictly older than 365 days within the selected merchant. One-shot `cleanup --merchant juniper [--at OFFSET_ISO]` is available for controlled maintenance. Accounts remain while active; account deletion rechecks the password, revokes all sessions and anonymizes the identity while preserving orders, payment snapshots, audit integrity and minimal idempotency outcomes. Orders have no invented mandatory legal expiration. The same process deletes chat messages and review requests after 90 days and AI traces after 30 days, and closes chats that nobody used for 90 days.

Verification uses generated schemas only in `retail_m1_test`, with real PostgreSQL; SQLite and mocked business state are not substitutes:

```powershell
$env:M1_ENV_FILE='E:\ai_customer_resolutions\.local\m1.env'
uv run ruff check retail migrations tests
uv run ruff format --check retail migrations tests
uv run mypy retail
uv run pytest -q
```

Tests create `author_m1_<uuid>` schemas, apply the actual migrations and seed, then drop only their own generated schema. An explicit test-database-name check prevents accidentally selecting the development database. Backend author results are separate from the independent review under `qa/milestone_1/`.

Database downgrades intentionally refuse destructive changes. Use reviewed forward migrations or restore a verified backup into a separate database; the root backup rehearsal never replaces the live development database. Original source JSON, images, manifests and governing decisions remain historical evidence, not runtime reset targets.

Dependency versions and wheel hashes are in `uv.lock`; installed distribution license metadata is in [DEPENDENCY_LICENSES.json](DEPENDENCY_LICENSES.json). Psycopg and its binary distribution declare LGPL-3.0-only; retain their license notices. No dependency was modified or published. Metadata inspection is not a full source security audit or legal clearance for future redistribution.
