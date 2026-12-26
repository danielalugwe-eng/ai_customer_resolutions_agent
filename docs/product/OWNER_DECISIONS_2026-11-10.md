# Owner architecture decision record — November 10, 2026

Like five: the owner chose our building materials, keys and picture rules. Choosing them does not tell the builders to start.

The owner explicitly instructed that these decisions be recorded as APPROVED. Exact decision wording:

- O01: Vite + React + TypeScript.
- O02: Python + FastAPI + Pydantic + PostgreSQL, using a modular monolith.
- O09: Secure server-managed sessions, with separate staff and demo access.
- O10: Merchant-scoped business records with deny-by-default authorization.
- O17: Product imagery with verified usage rights, recorded provenance and required attribution.

Exact scope limitation: “These are owner-approved architecture decisions. They do not authorize application feature implementation.”

Approved work in this turn: record decisions, update architecture, investigate/document a reproducible human-reviewed ChatGPT Images workflow and prepare the M1 Implementation Authorization Pack. No generation was requested for execution. No application features, third-party application imports, paid APIs, mass generation or deployment authorized. D01–D24 remain authoritative and unchanged; other thirteen O decisions remain OPEN, including O07 and O18.

| Decision | Approved consequence | Related D decisions | Still proposed / not implied |
|---|---|---|---|
| O01 | Vite React/TypeScript frontend | D07,D22,D24 | Router/state/form libraries, dependency versions and installation |
| O02 | FastAPI/Pydantic/PostgreSQL modular backend | D01,D07,D17,D21,D24 | ORM/migration/worker libraries, schema details and imports |
| O09 | Server-managed sessions, separate staff/demo access | D10,D21 | Timeout durations, token rotation, staff grants, concrete credential provisioning |
| O10 | Merchant-scoped records, deny-by-default | D01,D16,D21,D22 | Shared-table RLS mechanics and full permission catalogue |
| O17 | Verify rights/provenance/required attribution | D05,D06 | Any asset clearance, exact image prompt, dimensions/style guide, generation budget/execution |

Product-image requirements from this message: fictional unbranded clothing/electronics/home/accessories; consistent catalogue photography; main/optional alternative views; product mapping; prompt/date/provenance; applicable usage-rights check; human visual approval; optimization/storage; no real logos or misleading representations. These are recorded requirements for the workflow, not proof of rights or approved assets.

The exact previously approved product-image prompt was not located in available conversation/workspace evidence. An owner clarification is pending. Proposed templates must not be labeled that approved prompt. See [image workflow](../research/PRODUCT_IMAGE_WORKFLOW.md).

Current status register: [OPEN_DECISIONS.md](OPEN_DECISIONS.md). Proposed scope and unresolved decisions: [M1 Authorization Pack](../engineering/MILESTONE_1_AUTHORIZATION_PACK.md). Owner signature for O18: PENDING.

Subsequent same-day inventory assignment: the owner supplied the operative image style and requested complete catalogue exports, prompts, manifest and QA. The earlier historical prompt was not recovered; current supplied instructions now support [the owner handoff](../../data/exports/CHATGPT_IMAGES_HANDOFF.md). Missing product visual facts still block generation. The five exact architectural approvals above are unchanged; no other O decision is approved by this data-preparation assignment.
