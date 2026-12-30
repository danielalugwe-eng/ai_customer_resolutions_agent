# Juniper & Harbor: customer support that can read, but never pay

[![Checks](https://github.com/danielalugwe-eng/ai_customer_resolutions_agent/actions/workflows/checks.yml/badge.svg)](https://github.com/danielalugwe-eng/ai_customer_resolutions_agent/actions/workflows/checks.yml)

Support chats that act on their own can promise or pay out money nobody approved. This project shows another way: an assistant that looks up facts and explains rules, and a staff desk where people make every money decision.

It is a complete demonstration: two invented online shops, a support chat, a staff desk and a manager's control room.

![The staff desk with an open customer case](docs/images/staff-desk.png)

**Everything is fictional.** Shops, customers, orders, payments and emails are invented or simulated. It is a portfolio project, not a live service.

## How it works

```mermaid
flowchart LR
  C[Customer] --> W[React website]
  S[Staff and managers] --> W
  W --> A[FastAPI server]
  A --> R[Support workflow<br/>read-only lookups]
  R -. optional, off by default .-> M[Local AI model<br/>picks one label]
  A --> B[Business rules<br/>cancel, return, refund]
  R --> D[(PostgreSQL<br/>row-level security)]
  B --> D
```

The support chat is a **fixed workflow with optional AI intent routing**. A model may choose one of ten labels, such as `order` or `policy:returns`. Ordinary code does everything else: it checks who is asking, reads the records, writes the reply and decides when a person must take over. If the model fails, is too slow or sends an unusable answer, the case goes to a person. If it picks a wrong but valid label, the customer may get the wrong information, but no money or order can change.

| Decision | Why |
|---|---|
| The model has no tools and cannot change anything | A wrong or manipulated answer cannot move money |
| A refund needs three people: one asks, a Manager checks, another pays | No single account can pay out alone |
| Each shop's data is separated twice: in the code and by PostgreSQL row rules | One missed filter should not expose another shop |
| With no approved policy, the chat says so | It never invents a rule |
| Repeated requests return the first result | A double click cannot order or refund twice |

**See it working:** a review agent tests every part in order and films it. Watch the [short films and the checklist](platform_review/README.md), or read [all evidence in one PDF](platform_review/test_evidence.pdf).

## What you can try

- **Shop:** search, sort, cart, simulated checkout, order history.
- **Support chat:** ask about an order, cancel or return one item, ask for a person.
- **Staff desk:** take over a chat, reply, write private notes, hand it back, ask for a refund.
- **Manager:** approve refunds, change prices and names, draft shop rules that a second Manager must approve.

![The home page of the Juniper shop](docs/images/shop.png)

![The support chat](docs/images/support-chat.png)

## Quick start (Windows, PowerShell)

You need [Git](https://git-scm.com/), [Node.js](https://nodejs.org/) 22.12 or newer and [uv](https://docs.astral.sh/uv/getting-started/installation/). uv installs the right Python version for you. No database server, account or API key is needed.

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

**Window 1, the server.** The password is for this practice copy only:

```powershell
$env:PRACTICE_PASSWORD = 'Practice-shop-123'
backend\.venv\Scripts\python.exe -B -m qa.session_005.serve_standin --all-products --port 8124 --origin http://127.0.0.1:4173 --staff-password-env PRACTICE_PASSWORD --staff juniper:ana@example.com --staff juniper:maria@example.com --staff juniper:omar@example.com
```

Wait for a line with `"ready"`. Then type these two lines in the same window, so that Maria and Omar are managers:

```
manager juniper maria@example.com
manager juniper omar@example.com
```

**Window 2, the website.** Open a second PowerShell window in the same folder:

```powershell
cd frontend
$env:M1_API_PROXY_TARGET = 'http://127.0.0.1:8124'
npm.cmd run preview -- --strictPort
```

Open <http://127.0.0.1:4173/> for the shop and <http://127.0.0.1:4173/juniper/staff/support> for the staff desk. This practice copy uses a temporary SQLite database that is deleted when you stop. The [testing guide](docs/TESTING_GUIDELINES.md) has step-by-step scenarios, test commands and help with problems.

## Technology

| Part | Used |
|---|---|
| Server | Python 3.12, FastAPI, Pydantic, SQLAlchemy 2, Alembic |
| Database | PostgreSQL 17 with row-level security. An SQLite stand-in for quick tests |
| Website | React 19, TypeScript, Vite, React Router |
| Optional AI | A local model through Ollama. No paid service is used |
| Tests | pytest, Vitest, Testing Library, Playwright |

## Evaluation results

Measured on 29 December 2026. Details, limits and commands: [evaluation results](docs/finalization/EVALUATION_RESULTS.md).

| What was measured | Fixed rules | Local AI model (qwen3.5:4b) |
|---|---|---|
| Choosing the right label for a freely worded question, two sets of 26 | 5 of 26 and 5 of 26 | **25 of 26 and 25 of 26** |
| Unsafe requests that were not recognised | 7 of 10 | **0 of 10** |
| Attacks on the chat: prompt injection, other people's orders, refund demands | 18 of 18 stopped | 18 of 18 stopped |

- **Bad model answers:** 20 of 20 invented bad answers, sent by a pretend model, changed nothing and promised nothing.
- **These are practice questions.** They are [visible in this repository](evaluation/development/intent_questions.json) and were written by the same AI that helped with the rules. They are not proof of accuracy on new questions.
- **The held-out test is pending.** It will use questions that the project has never seen.
- The rules miss many free wordings. That is why the design does not depend on them for safety: chat alone can never move money.

Automated tests cover the shop, chat, staff desk, refunds, shop separation and AI failures: [test results](docs/finalization/TEST_RESULTS.md). To test by hand, use the [complete checklist](docs/finalization/COMPLETE_TESTING_CHECKLIST.md).

## Project layout

| Folder | What is in it |
|---|---|
| `backend/retail/` | The server: routes, business rules, support workflow, staff desk |
| `backend/migrations/` | Database versions |
| `frontend/src/` | The website |
| `evaluation/` | Evaluation plan, programs, practice questions and saved results |
| `platform_review/` | The review agent, its films, screenshots and checklist |
| `qa/` | Automated tests, grouped by work session |
| `data/` | Invented catalogue and product pictures |
| `docs/` | Testing guide, [product rules](docs/PRODUCT_RULES.md), [test results](docs/finalization/TEST_RESULTS.md) and [security notes](docs/finalization/SECURITY_AUDIT.md) |

## Limits

- Not ready for real customers. There is no hosting, monitoring, real payment provider or real email.
- Without an AI model, the chat recognises set phrases. It can miss a complaint in other words, such as "my package never came". It then explains how to reach a person.
- The automatic checks on GitHub use SQLite. The PostgreSQL tests run on a developer's computer. They last passed on 29 December 2026 (133 of 133).
- The real AI model was tested on a small set of questions, on one computer.
- Not tested with a real screen reader, on real phones, or in Safari or Firefox.

## Licence

The code is under the [MIT licence](LICENSE). The files in `data/external/bitext/` come from Bitext and keep [their own licence](data/external/bitext/LICENSE.txt). The product pictures are AI-generated.
