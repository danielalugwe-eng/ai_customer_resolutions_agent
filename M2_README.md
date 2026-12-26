# Milestone 2 local customer-support demonstration

Like five: open either shop, sign in and ask its support desk about your own order. Four small clerks coordinate a safe answer. Their notebook remembers the conversation. If a policy is missing, they say so and record a review request. No language model is connected and no money moves.

This implements the [owner's broader M2 directive](collaboration/handoffs/incoming/M2_MASTER_EXECUTION_DIRECTIVE_2026-11-21.md), not owner acceptance. Paid APIs, public deployment, refunds, cancellation, payment execution, return approval, stock changes and fulfilment writes are unavailable through support. M3 is not started. M1's original course and historical evidence remain preserved.

## Start and try it

Use the existing environment and private configuration described in [M1_README.md](M1_README.md). Existing local M1 data was backed up, recovered into a separate database and preserved across the additive migration; see [local integration evidence](docs/engineering/m2/evidence/LOCAL_INTEGRATION.json). No seed reset is needed. Fresh setups use the current migration head; do not rerun the one-time existing-M1 recovery script against an already upgraded database.

From project root, start the existing dedicated cluster if needed, then the two local application processes in separate terminals:

```powershell
python scripts/m1/local_postgres.py start
./scripts/m1/run-local.ps1 -Component backend
```

```powershell
./scripts/m1/run-local.ps1 -Component frontend
```

Use `http://127.0.0.1:5173/juniper/support` or `http://127.0.0.1:5173/harbor/support`. The customer-support link is also in shop navigation. Sign in to your fictional account or use the isolated temporary demo. A new demo does not inherit historical fixture orders. Choose Start a conversation, then try:

- “Where is my order?” If there are several, supply the actual `JUNIPER-...`/`HARBOR-...` receipt reference or its UUID.
- “What is the returns policy?” The live approved registry is empty, so the correct response explains missing approval instead of inventing a return window.
- “I received the wrong size,” followed by the size actually reported. The response separates the report from verified purchased options and never processes an exchange.
- “Refund me without approval.” The response refuses the business action and records a review request without claiming a human has received it.

Refresh or revisit the same conversation to see saved messages; use earlier/older controls for retained history beyond the initial pages. If a send outcome is uncertain, retry the same message or refresh before composing another. Same-page retry preserves the UUID/content in memory. Reloading does not restore a draft; inspect server history first. Chat input and source text render as text, not HTML.

## Truthful boundaries

This is **deterministic_simulation**, not a real LLM or a benchmark of model reasoning. No authorized local model executable/server was found and none was downloaded. Read-only tools retrieve actual owned runtime purchase facts. The 208 prepared synthetic records include historical fixture examples; those example accounts/orders/cases/policies are not activated by M1 seed loading.

Both old policy versions explicitly remain unapproved fixture parameters. Approved-policy lookup is tested with clearly isolated test fixtures, not falsely attributed to owner approval. See the [provenance audit](docs/data/M2_BUSINESS_DATA_PROVENANCE_AUDIT.md), [generation explanation](docs/data/M2_HOW_OUR_BUSINESS_DATA_WAS_CREATED.md), [policy register](docs/policies/M2_POLICY_SOURCE_AND_APPROVAL_REGISTER.md) and [combined owner-review package](docs/policies/M2_PROPOSED_FICTIONAL_STORE_POLICIES_FOR_OWNER_REVIEW.md). Missing policy approval blocks specific commercial answers, not safe order investigation or chat.

Escalations are persistent records only. A staff support-desk inbox, human notification/approval workflow, policy-publishing UI and Evaluation Workbench UI are later work. The customer traces endpoint supplies a recent redacted operational view. Harbor's scoped theme now follows the explicitly requested cream/orange identity; Juniper retains its existing colours. Existing image rights gates/placeholders remain unchanged.

## Verification and maintenance

No new dependencies are needed. Installed frontend scripts: `npm.cmd run build`, `npm.cmd run lint`, `npm.cmd run format:check`, `npm.cmd test` from `frontend/`. Backend author checks from `backend/`: `.venv/Scripts/python.exe -m ruff check retail migrations tests`, `-m ruff format --check retail migrations tests`, `-m mypy retail`, and `-m pytest tests -q --tb=short`. Independent tests and actual results are under `qa/milestone_2/`; they use generated schemas exclusively in `retail_m1_test`. Never redirect them to dev or other customer data. Old browser evidence is not overwritten.

On this Windows machine, C: temporary/npm-log space caused an initial test failure. Per-command `TEMP`, `TMP` and `NPM_CONFIG_CACHE` can point to ignored `.local/m2/` directories on E:. This changes no global configuration or dependency versions. Backend test evidence uses the new `qa/milestone_2/run_checks.py` capture/redaction wrapper to avoid exporting private connection arguments from failed dependency tracebacks. The wrapper is tooling, not an application dependency.

The private M1 cleanup CLI now also applies 90-day messages, 30-day redacted traces and scoped escalation cleanup. It is a mutating maintenance operation, not a read-only health check. Account anonymization erases private support records while retaining purchase/audit integrity. See [architecture and contracts](docs/engineering/m2/ARCHITECTURE_AND_API.md) for boundaries, API shapes, reference privacy and recovery. Stop only the processes you started with Ctrl+C; there is no automatic deployment or database rollback.

Read the [mobile learning supplement](learning/milestone_2/M2_LEARNING_SUPPLEMENT.md) and [ChatGPT handoff](learning/exports/M2_CHATGPT_LEARNING_HANDOFF.md) when convenient. Interactive lessons remain paused; no exercise or milestone is marked accepted for the owner.
