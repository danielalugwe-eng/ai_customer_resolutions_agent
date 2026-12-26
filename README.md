# Juniper & Harbor: an AI customer-resolution practice shop

A portfolio project. It is a small online shop with two invented shops, **Juniper** and **Harbor**, and a customer support chat that can look up orders, explain policies, cancel or return one item, and hand the conversation to a person. A staff desk handles those chats, simulated refunds and shop rules.

**Everything here is fictional.** The shops, customers, staff, orders and payments are invented. Payments and emails are simulated. No real money moves and no email is sent. The optional AI helper is off by default and no paid AI service is used.

## What it does

- **Storefront:** browse and search products, choose options, sort by price, cart, simulated checkout, order history.
- **Accounts:** register, sign in, sign out, edit display name, delete account. Each shop keeps its own customers and data.
- **Support chat:** the assistant answers order questions from the shop's records, explains approved policies, and offers to cancel or return one item. Nothing changes until the customer confirms.
- **Human handover:** a customer can ask for a person. Staff claim the case, reply, ask a question, leave private notes and hand the chat back. Each step is recorded.
- **Staff desk:** cases, refunds (one person asks, a Manager checks, a third person pays), private notes and a pretend-email outbox.
- **Managers:** change prices and product names, and draft shop rules that a second Manager must approve.
- **Safety rules tested:** merchant isolation (Juniper cannot see Harbor's data), customer separation, staff permissions, prompt-injection resistance, and no refund without approval.

## Technology

| Part | Used |
|---|---|
| Backend | Python 3.12, FastAPI, SQLAlchemy, Alembic |
| Database | PostgreSQL 17 with row-level security (tests also run on an SQLite stand-in) |
| Website | React 19, TypeScript, Vite, React Router |
| Tests | pytest, Vitest, Testing Library, Playwright (Microsoft Edge) |

## Quick start (Windows, PowerShell)

You need **Python 3.12** and **Node.js 22.12 or newer**.

```powershell
# 1. Backend packages
cd backend
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install fastapi uvicorn sqlalchemy alembic psycopg pytest httpx ruff mypy
cd ..

# 2. Website packages and a build
cd frontend
npm.cmd install
npm.cmd run build
cd ..
```

Then follow the **[owner test guide](docs/product/OWNER_TEST_GUIDE_2026-12-26.md)**. It starts a practice copy of the shop in two windows and walks through every main feature with test accounts. Open <http://127.0.0.1:4173/juniper> to start.

## Running the tests

Run these from the repository root. Each one is a separate command.

```powershell
# Backend and business rules (SQLite stand-in, no database server needed)
$env:M1_ENV_FILE="E:/no-such-file"; $env:OPENAI_API_KEY=""
backend\.venv\Scripts\python.exe -B -X utf8 -m pytest -p no:cacheprovider -q qa\session_024 qa\session_025

# Website unit and page tests
cd frontend
npx.cmd vitest run --maxWorkers=2 --testTimeout=30000
npm.cmd run -s typecheck
npm.cmd run -s lint
cd ..

# Browser check of the staff desk and refunds (needs the website built, and Microsoft Edge)
node qa/session_024/desk_check.mjs .\evidence\desk
```

The PostgreSQL qualification needs a local PostgreSQL 17 server and is described in the test guide. It is not required to run the shop.

Note: the `$env:M1_ENV_FILE` and `$env:OPENAI_API_KEY` lines keep the tests away from any configuration file and from any AI service key.

## Project layout

| Folder | What is in it |
|---|---|
| `backend/retail/` | The shop's server: routes, business rules, support agents, staff desk |
| `backend/migrations/` | Database versions (Alembic) |
| `frontend/src/` | The website: pages, components, styles |
| `data/` | Fictional catalogue and product pictures |
| `qa/` | Automated tests, grouped by session |
| `docs/product/` | Owner decisions, the test guide and product rules |

## Limits

- Not ready for real customers. There is no hosting, no real payment provider, no real email, and no real identity checks.
- The AI helper is deterministic by default. Local model support exists but was only tested on a small sample.
- Some product pictures are still awaiting owner approval. Products without an approved picture show a placeholder.
- Several owner decisions are still open. They are recorded in [docs/product/OWNER_DECISIONS_2026-12-26.md](docs/product/OWNER_DECISIONS_2026-12-26.md).

## Licence

Not chosen yet.
