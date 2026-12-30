# Server

FastAPI, SQLAlchemy and PostgreSQL. Start with the [main README](../README.md); [API.md](API.md) lists the routes and rules. While the server runs, `/docs` shows the same routes interactively.

| Module in `retail/` | What it does |
|---|---|
| `app.py` | Routes, request limits, safe error messages and security headers |
| `auth.py`, `staff_access.py` | Accounts, sessions, forgery protection and staff rights |
| `catalogue.py`, `commerce.py`, `orders.py` | Products, cart, checkout and orders |
| `support.py`, `agents.py` | Support conversations and the read-only support workflow |
| `model_providers.py` | Optional AI model: time limits, checks and failures |
| `item_cancellation.py`, `item_return.py`, `refund_flow.py` | Cancel or return one item, and the three-person refund |
| `manager.py`, `policy_desk.py` | Prices, names and shop rules with two-person approval |
| `messages.py` | Customer messages and pretend emails |
| `seed.py` | Loads the invented catalogue and checks its fingerprint |

The server connects to PostgreSQL with a limited account and refuses to start with one that can skip row rules. With a prepared PostgreSQL database and a private settings file named by `M1_ENV_FILE`, start it from this folder with:

```powershell
.venv\Scripts\python.exe -m uvicorn retail.app:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
```

`--no-proxy-headers` matters: without it a visitor could fake an address and avoid the sign-in limit.

Checks, from this folder:

```powershell
.venv\Scripts\python.exe -m ruff check retail
.venv\Scripts\python.exe -m mypy retail
```
