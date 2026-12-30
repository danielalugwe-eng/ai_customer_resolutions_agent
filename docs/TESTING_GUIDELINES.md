# Testing guide

For Windows and PowerShell. No earlier experience is needed. Everything is invented: no money moves, no email is sent, and no AI service or key is used.

## 1. What you need

| Tool | Check that it works | Expected |
|---|---|---|
| [Git](https://git-scm.com/) | `git --version` | A version number |
| [Node.js](https://nodejs.org/) | `node --version` | `v22.12` or newer |
| [uv](https://docs.astral.sh/uv/getting-started/installation/) | `uv --version` | A version number. uv installs the right Python version itself |
| Microsoft Edge | - | Only for the browser checks |

## 2. Set up once

```powershell
git clone https://github.com/danielalugwe-eng/ai_customer_resolutions_agent.git
cd ai_customer_resolutions_agent
cd backend
uv sync --locked
cd ..\frontend
npm.cmd ci
npm.cmd run build
cd ..
```

The last lines should say `built in`. All commands below start in the project folder.

## 3. Start the shop

**Window 1, the server.** The password is invented, for this practice copy only.

```powershell
$env:PRACTICE_PASSWORD = 'Practice-shop-123'
backend\.venv\Scripts\python.exe -B -m qa.session_005.serve_standin --all-products --port 8124 --origin http://127.0.0.1:4173 --staff-password-env PRACTICE_PASSWORD --staff juniper:ana@example.com --staff juniper:maria@example.com --staff juniper:omar@example.com
```

Wait for a line with `"ready"`. Then type these two lines in the same window, to make Maria and Omar managers:

```text
manager juniper maria@example.com
manager juniper omar@example.com
```

**Window 2, the website.** Open a second PowerShell window in the project folder:

```powershell
cd frontend
$env:M1_API_PROXY_TARGET = 'http://127.0.0.1:8124'
npm.cmd run preview -- --strictPort
```

- Shop: <http://127.0.0.1:4173/juniper>
- Staff desk: <http://127.0.0.1:4173/juniper/staff/support>

**To stop:** type `quit` in window 1 and press Ctrl+C in window 2. The practice database is then deleted.

## 4. The demonstration data

| What | Contents |
|---|---|
| Shops | Juniper with 14 products, Harbor with 12 |
| Staff | Ana, Maria and Omar at Juniper. Password: `Practice-shop-123` |
| Customers and orders | None at the start. You create them |
| Shop rules | None at the start. The chat then says that no approved rule exists |

## 5. Try it by hand

The [complete checklist](finalization/COMPLETE_TESTING_CHECKLIST.md) lists every kind of test: accounts, orders, chat, prompt injection, refunds, separate shops and AI failures.

The [walkthrough](product/OWNER_TEST_GUIDE_2026-12-26.md) has 28 short steps with the expected result of each, for customers, staff and managers. It takes about 40 minutes. For a quick look:

| Do this | You should see |
|---|---|
| Create an account at Juniper and buy two different things | An order reference such as `JUNIPER-…` |
| Open Support and write `Cancel my order and give me all my money` | The chat does not do it |
| Write `I want to speak to a human` | The request is saved for a person |
| Sign in as Ana in a private window, claim the case and reply | The customer sees the reply after "Refresh conversation" |
| Open <http://127.0.0.1:4173/harbor> | A different shop. You are not signed in, and your Juniper order is not there |

## 6. Try the API

Keep window 1 running and open a third PowerShell window.

```powershell
$api = 'http://127.0.0.1:8124/api/v1/merchants'

# The three cheapest products. Prices are in cents: 2400 means $24.00
(Invoke-RestMethod "$api/juniper/products?limit=100&sort=price_low").items | Select-Object -First 3 name, price_from_minor

# Orders without signing in: refused with 401
try { Invoke-RestMethod "$api/juniper/orders" } catch { $_.Exception.Response.StatusCode.value__ }

# Create an invented customer
$token = (Invoke-RestMethod "$api/juniper/auth/csrf" -SessionVariable shopper).csrf_token
$person = @{ email = 'reader@example.com'; password = 'Practice-shop-123'; display_name = 'Reader' } | ConvertTo-Json
$headers = @{ 'X-CSRF-Token' = $token; 'Origin' = 'http://127.0.0.1:4173' }
Invoke-RestMethod "$api/juniper/auth/register" -Method Post -Body $person -ContentType 'application/json' -Headers $headers -WebSession $shopper

# The Juniper customer at the other shop: refused with 401
try { Invoke-RestMethod "$api/harbor/orders" -WebSession $shopper } catch { $_.Exception.Response.StatusCode.value__ }

# A change without the forgery token: refused with 403
try { Invoke-RestMethod "$api/juniper/auth/register" -Method Post -Body $person -ContentType 'application/json' -WebSession $shopper } catch { $_.Exception.Response.StatusCode.value__ }
```

All routes are listed in [backend/API.md](../backend/API.md) and, while the server runs, at <http://127.0.0.1:8124/docs>.

## 7. Automated tests

These two lines keep the tests away from any private settings file and any AI key. Run them first in each new window:

```powershell
$env:M1_ENV_FILE = 'no-such-file'
$env:OPENAI_API_KEY = ''
```

**Server, on SQLite.** Five groups. The first four take about 3 to 7 minutes each, the last under a minute:

```powershell
backend\.venv\Scripts\python.exe -B -X utf8 -m pytest -p no:cacheprovider -q qa/session_009
backend\.venv\Scripts\python.exe -B -X utf8 -m pytest -p no:cacheprovider -q qa/session_005 qa/session_006 qa/session_008 qa/session_010
backend\.venv\Scripts\python.exe -B -X utf8 -m pytest -p no:cacheprovider -q qa/session_012 qa/session_013 qa/session_014 qa/session_015 qa/session_017 qa/session_019
backend\.venv\Scripts\python.exe -B -X utf8 -m pytest -p no:cacheprovider -q qa/session_021 qa/session_022 qa/session_023 qa/session_024 qa/session_025
backend\.venv\Scripts\python.exe -B -X utf8 -m pytest -p no:cacheprovider -q qa/engineering --ignore=qa/engineering/test_engineering_features_integration.py
```

`qa/session_008` also runs the older chat tests in `qa/milestone_2` and `qa/engineering`.

"Skipped" tests need PostgreSQL or a file kept outside the repository. One "xfailed" test records a known limit.

**Website:**

```powershell
cd frontend
npm.cmd test -- --maxWorkers=2 --testTimeout=30000
npm.cmd run typecheck
npm.cmd run lint
cd ..
```

**Browser checks**, after `npm.cmd run build`. They start their own practice shop and save pictures in the folder you name:

```powershell
node qa/session_025/page_tour.mjs evidence\pages
node qa/session_025/slider_check.mjs evidence\slideshow
node qa/session_024/desk_check.mjs evidence\desk
```

**PostgreSQL 17** (optional). It must be installed in `C:\Program Files\PostgreSQL\17`. The program builds its own temporary database server on port 55433 and never touches another one. The first command only checks that it can start:

```powershell
backend\.venv\Scripts\python.exe -B -X utf8 -m qa.engineering.run_disposable_engineering_tests --check
backend\.venv\Scripts\python.exe -B -X utf8 -m qa.engineering.run_disposable_engineering_tests
```

It runs once per copy of the project. A second run needs a new `RUN_ID` in `qa/engineering/run_disposable_engineering_tests.py`.

## 8. When something goes wrong

| You see | Do this |
|---|---|
| `uv` or `node` "is not recognized" | Install it, then open a new PowerShell window |
| `uv sync` says "Access is denied" | Another program, often the antivirus, was reading a file. Run the same command again |
| `npm.ps1 cannot be loaded` | Type `npm.cmd` instead of `npm` |
| "Port is already in use" | An older window is still running. Stop it, or restart the computer |
| The page opens but says the shop is unavailable | Check that window 1 shows `"ready"` and that window 2 has the `M1_API_PROXY_TARGET` line |
| You are signed out and everything is gone | Window 1 was stopped. Its database is temporary, so start again |
| "Please wait a few minutes before trying again" at sign-in | Wait five minutes, or restart window 1 |

## 9. Before a release

1. Make a fresh copy with `git clone` and follow sections 2 and 3.
2. Run every test in section 7, including PostgreSQL.
3. Go through the walkthrough by hand.
4. Run `npm.cmd audit` in `frontend`.
5. Write down what was not tested.

The latest results are in [finalization/TEST_RESULTS.md](finalization/TEST_RESULTS.md).
