# Milestone 1 local shop

Like five: start the notebook, start the guarded clerk, then open the shop window. Choose Juniper or Harbor, make a fictional account, pick an item and try a pretend purchase. No card details are collected and no real money moves.

The [November 18 owner directive](collaboration/handoffs/incoming/M1_MASTER_EXECUTION_DIRECTIVE_2026-11-18.md) authorizes this implementation. Historical readiness documents remain verbatim; [the new O07/O18 approval addendum](docs/product/OWNER_DECISIONS_2026-11-18_M1.md) records the superseding decisions. Owner acceptance of the resulting milestone remains pending.

## Requirements and first setup

Tested environment: Windows; Python 3.12.4 for standard-library preparation helpers and uv-managed Python 3.12.11 in the backend virtual environment; Node 24.11.1; npm 11.6.2; installed PostgreSQL 17.4 binaries at `C:\Program Files\PostgreSQL\17\bin`; and `uv`. Use the locked dependency files. PostgreSQL must be installed separately on another machine; the helper accepts `--pg-bin` for the selected installed 17 binary directory. It never reads the existing Windows PostgreSQL service's credentials or modifies that service.

From PowerShell at `E:\ai_customer_resolutions`:

```powershell
python scripts/m1/local_postgres.py setup
$env:M1_ENV_FILE = 'E:\ai_customer_resolutions\.local\m1.env'
Set-Location backend
uv sync --frozen --link-mode=copy
uv run alembic upgrade head
uv run python -m retail.cli seed
Set-Location ../frontend
npm.cmd ci
Set-Location ..
```

The helper creates a loopback-only cluster on port 55432, dev database `retail_m1_dev`, test database `retail_m1_test`, migration-owner role and limited runtime role. Credentials are randomly generated into ignored `.local/m1.env` for CLI/migrations; `.local/m1-runtime.env` gives the API only its runtime configuration, without migration or test credentials. Never paste these files into chat or commit them. Windows ACLs restrict `.local` to the current user, SYSTEM and Administrators. This is local process/configuration separation; the same trusted Windows user can still read both files. `backend/.env.example` contains placeholders only. No Docker service is needed for this tested local workflow.

The migration upgrade and source-hash-checked seed are repeatable. Seed reruns preserve purchased stock, accounts, orders and prior source records; they do not refill the shop. All 208 source rows are preserved in a private archive; only approved catalogue entities become active runtime catalogue records. The original JSON, preparation tools and images stay unchanged.

## Start the application

Use two PowerShell terminals at the project root. If these ports are already serving the current Codex demonstration, use those running URLs rather than starting another copy.

Terminal A:

```powershell
$env:SIMULATION_MODE = 'automatic'
./scripts/m1/run-local.ps1 -Component backend
```

Terminal B:

```powershell
./scripts/m1/run-local.ps1 -Component frontend
```

The helper runs the selected process in the current terminal. Stop it with Ctrl+C. If local script execution is restricted, invoke the underlying commands directly instead of changing global policy:

```powershell
$env:M1_ENV_FILE = 'E:\ai_customer_resolutions\.local\m1-runtime.env'
Set-Location backend
./.venv/Scripts/python.exe -m uvicorn retail.app:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
```

In the other terminal, `Set-Location E:\ai_customer_resolutions\frontend` then `npm.cmd run dev`.

| Service | Local address |
|---|---|
| Storefront | http://127.0.0.1:5173/ |
| Juniper | http://127.0.0.1:5173/juniper |
| Harbor | http://127.0.0.1:5173/harbor |
| API health | http://127.0.0.1:8000/api/v1/health |
| API documentation | http://127.0.0.1:8000/docs |
| OpenAPI contract | http://127.0.0.1:8000/openapi.json |

Use one host spelling consistently. Development HTTP explicitly uses `COOKIE_SECURE=false`; production settings require Secure cookies and HTTPS trusted origins. CSRF, HttpOnly, SameSite, server-side expiry, merchant and ownership checks remain enabled locally. The Vite proxy sends `/api` to port 8000. Independent browser QA can set `M1_API_PROXY_TARGET` to its isolated API; this is not a browser-exposed secret.

## Try the shop

Choose Juniper, then create a fictional account using the visible account link. Use an email such as `learner@example.com`, a display name and your own fictional test passphrase of at least 12 characters. No shared privileged credentials are shipped. Merchant accounts are separate; a Juniper registration is not a Harbor login.

Browse/search “sneakers,” choose EU42, and add **one matching pair**. Review the cart, change/remove/re-add quantities if desired, and continue to checkout. Select successful simulated payment. The confirmation and order page show a reference, price snapshot, SKU/size and fulfilment timeline. Checkout purchases the **catalogue subtotal only**; shipping/tax/discount calculations are not implemented or assessed.

For a failed-payment demonstration, put another valid item in the cart and choose failed simulated payment. The failed attempt creates no successful order or stock deduction. Use the explicit retry control to start a new deliberate attempt. An uncertain network response retains the same attempt key for safe replay; check your orders rather than manually inventing another purchase.

Switch to Harbor and browse its separate nine products. A towel inventory unit is one two-towel set. All 26 variants retain their approved IDs, SKU, attributes, initial price/stock and relationships. The 18 image subjects remain separate across products and merchants; all currently show accessible neutral placeholders while rights clearance is pending. [Image closeout](docs/engineering/m1/IMAGE_CLOSEOUT.md) explains the ten visual approvals and eight original issues.

## Fulfilment simulation

To observe automatic progression, start an authorized local worker for the selected merchant in a third terminal:

```powershell
$env:M1_ENV_FILE = 'E:\ai_customer_resolutions\.local\m1.env'
$env:SIMULATION_MODE = 'automatic'
Set-Location E:\ai_customer_resolutions\backend
./.venv/Scripts/python.exe -m retail.cli simulate-due --merchant juniper --worker
```

Use `--merchant harbor` in another terminal for Harbor. Orders created in automatic mode schedule processing → shipped → delivered at short 60-second demonstration intervals; the worker polls every five seconds. These are simulation timings, not delivery promises. Refresh the order page to see committed progress. Customer GET requests never advance state.

For a deterministic local checkpoint instead, use the actual order UUID from your own order URL and a unique event key:

```powershell
./.venv/Scripts/python.exe -m retail.cli simulate --merchant juniper --order REPLACE_WITH_ORDER_UUID --to-state shipped --key owner-review-shipped-1
./.venv/Scripts/python.exe -m retail.cli simulate --merchant juniper --order REPLACE_WITH_ORDER_UUID --to-state delivered --key owner-review-delivered-1
```

These commands require the private local migration configuration and create/use a scoped simulation operator. Production execution is disabled. Optional staff API testing starts with `python -m retail.cli provision-staff --merchant juniper --email operator@example.com`; it prompts without echo for a new fictional password and never upgrades an existing customer. Staff cookies/namespace are separate; no full admin dashboard is implemented.

For automatic physical retention cleanup, run `python -m retail.cli cleanup --merchant juniper --worker` in a private CLI-configured terminal, and the equivalent Harbor worker separately. These admin processes check once per minute for approved session/demo/audit expiry. They do not put migration credentials in the API process. Session authentication rejects expired tokens even between maintenance ticks. Stop workers with Ctrl+C. Order retention remains business/demo need; no unsupported fixed duration or future support/AI cleanup is claimed.

## Checks and recovery

From `backend/`: `uv run pytest -q`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy retail`. From `frontend/`: `npm.cmd run build`, `npm.cmd run lint`, `npm.cmd run format:check`, `npm.cmd test`. From root: `backend/.venv/Scripts/python.exe -m pytest qa/milestone_1/test_independent_api.py -q`, `python qa/milestone_1/verify_protected_catalogue.py`, and `python scripts/m1/image_review.py --check`. See [independent QA](qa/milestone_1/QA_REPORT.md) for its exact browser command, results and limits.

All mutating tests use generated schemas or isolated test services; no test rewrites approved JSON or runs a stock reset on the live demo. Do not point test settings at a real/customer database.

`python scripts/m1/local_postgres.py status` reports this repository's cluster. `start` resumes it; `stop` cleanly stops this cluster only. Stop application/worker terminals first when finished.

The [backup/restore receipt](docs/engineering/m1/evidence/BACKUP_RESTORE.json) records a real custom-format dump and restore into a **new** database with verified catalogue counts. It never overwrites the demo. The private dump remains under `.local/backups/`; orders, audit/recovery facts and session material in backups are private recovery data, not public assets. No fixed legal retention period is asserted. The rehearsal helper refuses to overwrite an existing receipt. For recovery, inspect the restored copy before deliberately switching configuration; do not drop/reset the live database as routine troubleshooting.

Read [ordered lessons](learning/milestone_1/00_LEARNING_INDEX.md), the [engineering decisions](docs/engineering/m1/IMPLEMENTATION_DECISIONS.md), and the final [execution report](docs/engineering/m1/M1_EXECUTION_REPORT.md) before owner acceptance. The owner can record acceptance after hands-on review; this implementation does not grant it.
