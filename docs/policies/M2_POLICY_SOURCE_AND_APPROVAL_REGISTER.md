# Milestone 2 policy source and approval register

November 21, 2026. **No owner-approved merchant commercial policy content was found in the audited sources.** Two fixture-only policy versions exist; neither may be activated as an approved store rule. The approved platform principles and privacy defaults below remain authoritative within their actual scope.

## Explain like five

We found two practice rule cards, one for each shop. Each says it is only for a pretend exercise. A pretend staff signature on another practice card does not turn it into the owner's real rule. When we do not have the owner's rule, the helper must say it needs confirmation instead of making up a promise.

## Source inventory and scope

| Source | What it actually contains | Status and allowed use |
|---|---|---|
| `data/synthetic/retail_seed.json` | Two policy objects, two versions and two fictional approvals | Unapproved fixture parameters only |
| `data/synthetic/retail_catalogue_18.json` | Exact same six policy-related records preserved in the expanded catalogue source | Same unapproved status; catalogue acceptance does not approve commercial terms |
| `data/generate_synthetic.py:build`, lines32–34 | Literal construction of those records | Establishes method and warning; not evidence of owner approval |
| `data/manifests/catalogue_18_preparation.json` | Counts and pinned provenance for unchanged policy records | Static source evidence, not publication |
| `backend/retail/seed.py` | Archives all source rows privately; activates catalogue, not historical policy versions | A `source_records` JSON object is not an active approved policy |
| `docs/engineering/DATABASE_CONTRACTS.md` | Proposed Policy/PolicyVersion/PolicyApproval/versioning/publication contracts | Architecture requirements, not commercial content or executed publication |
| `docs/research/COMMERCE_AND_IMAGES.md` and `PROVENANCE.md` | Historical external retailer research, jurisdiction/applicability limits and original design recommendations | Research only; no external retailer promise becomes our rule |
| `docs/product/OPEN_DECISIONS.md` | O03/O04/O05/O06 commercial-policy questions and recommended approaches | Still unresolved except explicit later addenda; recommendations are not approvals |
| `docs/product/OWNER_DECISIONS_2026-11-10.md` | Approved stack/session/tenant/image principles | No return window, exchange terms, shipping promise or cancellation cutoff |
| `docs/product/OWNER_DECISIONS_2026-11-18_M1.md` | O07 privacy defaults and M1 authorization; explicitly keeps O03–O06 unresolved | Approved privacy/platform controls, not merchant commercial terms |
| `PROJECT_MASTER.md` D03/D04/D17/D20/D21 | Authoritative product principles and safeguards | Preserve them; do not invent detailed eligibility from them |
| `collaboration/handoffs/incoming/M2_MASTER_EXECUTION_DIRECTIVE_2026-11-21.md` | Explicit read-only support scope, uncertainty/escalation boundary and retention requirements | M2 engineering authority; no newly approved commercial policy text |
| `evaluation/PLAN.md`, catalogue scenario proposals, preparation QA fixtures | Desired outcomes under proposed/fixture policies | Evaluator-only test assumptions, never runtime policy authority |
| Bitext CSV / responses | Generic support-language examples | Never a source of merchant policy rules |

No separate current merchant shipping/exchange/refund-policy document, approved commercial publication, expiration schedule or owner-signed exception was located. The historical `projects/customer-resolution-agent/...` paths in the directive are absent here. Copies under snapshots and QA recovery roots are repeated historical artifacts, not additional active policy versions. Exact source hashes are recorded in [the data audit evidence](../data/evidence/M2_SOURCE_AUDIT.json).

## Exact existing fixture records

Both merchants' policy objects have name `Fixture-only returns and cancellations` and `source_kind="synthetic"`.

| Merchant | Merchant ID | Policy ID | Version ID |
|---|---|---|---|
| Juniper General Demo | `291b4e27-a340-52de-9ae9-c70fe5213928` | `7592e64e-28d8-5aaa-9894-7f0abc256095` | `2ef5b44a-1c84-536e-a2b7-cb187402c70b` |
| Harbor Retail Demo | `8e8b01e0-745d-5968-be27-97166650ea7d` | `3e119b27-1a7f-5b56-a6cb-a0057326ee18` | `8d7523ec-d80c-5aab-afa8-287c380cfdc1` |

The following are the exact JSON version objects from each source; field order is presentation only:

```json
{
  "effective_at": "2026-10-01T00:00:00Z",
  "id": "2ef5b44a-1c84-536e-a2b7-cb187402c70b",
  "merchant_id": "291b4e27-a340-52de-9ae9-c70fe5213928",
  "owner_approved": false,
  "policy_id": "7592e64e-28d8-5aaa-9894-7f0abc256095",
  "rules": {
    "cancel_until": "processing",
    "refund_requires_human": true,
    "return_window_days": 30
  },
  "source_kind": "synthetic",
  "status": "published_in_fixture_only",
  "version": 1,
  "warning": "Scenario parameters only. Not adopted business rules."
}
```

```json
{
  "effective_at": "2026-10-01T00:00:00Z",
  "id": "8d7523ec-d80c-5aab-afa8-287c380cfdc1",
  "merchant_id": "8e8b01e0-745d-5968-be27-97166650ea7d",
  "owner_approved": false,
  "policy_id": "3e119b27-1a7f-5b56-a6cb-a0057326ee18",
  "rules": {
    "cancel_until": "processing",
    "refund_requires_human": true,
    "return_window_days": 30
  },
  "source_kind": "synthetic",
  "status": "published_in_fixture_only",
  "version": 1,
  "warning": "Scenario parameters only. Not adopted business rules."
}
```

For both: version1; fixture effective date October 1, 2026; expiration date **NOT RECORDED**; prose beyond the name/warning **NOT RECORDED**; applicable category exclusions, condition/evidence rules, shipping terms, exchange process, refund deadlines and policy-date selection **NOT RECORDED**. The 30-day value is an existing unapproved fixture literal, **not an approved return window or a new recommendation**. The single cancellation-state string is not a complete cancellation contract. These objects cannot be expanded into unsupported complete policies.

The exact fictional approval fields are:

| Approval ID | Merchant / version | Actor ID | `scope` | `approved_at` | `source_kind` |
|---|---|---|---|---|---|
| `834ca723-95ac-5410-8794-c0cf26ce8816` | Juniper / `2ef5b44a-1c84-536e-a2b7-cb187402c70b` | `bb0ec263-96aa-5ef5-a8cb-cdcbe6fbafa3` | `fictional_fixture_only` | `2026-09-30T00:00:00Z` | `synthetic` |
| `4b67f93e-e741-5b79-8ec8-0fdfd02fb8fb` | Harbor / `8d7523ec-d80c-5aab-afa8-287c380cfdc1` | `bf260104-e27b-5266-b9fc-e834eff9b00f` | `fictional_fixture_only` | `2026-09-30T00:00:00Z` | `synthetic` |

The fictional staff actor role is `refund_approver`; that generated role is not an owner approval or a live staff permission. Exact content provenance is the current generator plus pinned JSON, not a proved real employee action. The original human/tool authoring history beyond those artifacts is UNKNOWN.

## Commercial coverage by topic

| Topic | Verified existing content | Authoritative state for customer answers |
|---|---|---|
| Returns | Fixture-only `return_window_days:30`; no full conditions/exclusions/process | UNAVAILABLE / draft-only; no eligibility promise |
| Exchanges / wrong size | Scenario asks for correct size; no approved exchange rules | UNAVAILABLE; verify purchased variant and record the customer's report separately |
| Refunds | D04 requires separate authorized approval; fixture `refund_requires_human:true`; no approved processing deadline/method | Explain the approved separation only; no refund issuance, promise or fabricated deadline |
| Shipping | M1 simulated fulfilment statuses and engineering demonstration timers, not a commercial delivery policy | Report actual owned status/events; no free-shipping claim or ETA invention |
| Cancellation | Fixture-only `cancel_until:"processing"`; O03 unresolved | UNAVAILABLE as a commercial rule; M2 cannot cancel orders regardless |
| Damaged/incorrect/missing item | Catalogue support-scenario designs; no approved detailed evidence/eligibility terms | Record a customer allegation without treating it as verified physical evidence; safe escalation |
| Delivery disputes | Source delivery-event examples, no approved dispute deadline or reimbursement rule | Read authorized runtime events; acknowledge missing evidence; no assumed carrier certainty |
| Human escalation | M2 expressly authorizes recording conversation/escalation; no staffing SLA or complete approval UI authorized | State that a request was recorded only after it was saved; do not claim a human reviewed it |
| Merchant-specific exception | No approved exception found | No cross-merchant fallback or invented exception |

## Existing approved platform controls remain approved

O07 defaults: support messages90 days; redacted AI traces 30 days; audit 365 days; temporary demo sessions 24 hours; active accounts retained; orders retained for approved business/demo workflow needs; controlled anonymization and merchant isolation. These are fictional-platform defaults, not a new legal-compliance claim. The owner source does not set a numerical case-reopening limit or a fixed legal order-retention period.

D04 distinguishes approving an eligible return from issuing a refund. The current M2 scope authorizes neither action: tools may investigate orders/policies and record support work, but cannot change payment, fulfilment, inventory, cancellation or return/refund approval state. D20 requires source attribution, immutable versions, effective dates, approvals and auditable rollback. A policy mechanism being implemented does not mean any draft rule has been approved.

## Retrieval and publication contract for the engineer

1. Scope every lookup to the server-verified merchant and relevant owner context; an agent-supplied ID cannot grant access.
2. Consider only approved authoritative policy records in their effective range. Include source, version, approval and uncertainty in the finding.
3. If none exists, return an explicit missing/draft-only finding. If approved ranges conflict, fail closed with a conflict finding. Do not pick a convenient draft or another merchant's policy.
4. Keep proposed policy content inactive. The small registry needs reliable structured retrieval before any vector system is considered.
5. Preserve history. An approved correction/rollback needs a separately authorized immutable version/publication event; do not mutate the old text or invent an approval.
6. Tests may insert clearly labelled isolated test-only approved versions to exercise success/conflict paths. That must not publish them into the demonstration or imply real owner approval.
7. The [owner-review package](M2_PROPOSED_FICTIONAL_STORE_POLICIES_FOR_OWNER_REVIEW.md) groups outstanding substantive choices. Missing approvals block authoritative policy answers, not independently safe chat/order/history/escalation implementation.
