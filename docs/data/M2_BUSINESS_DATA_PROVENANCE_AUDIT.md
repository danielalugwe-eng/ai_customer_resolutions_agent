# Milestone 2 business-data provenance audit

November 21, 2026. Product Discovery → Product Manager handoff. This is a static, read-only source audit; independent application QA and owner acceptance are separate. [Recorded hashes, counts and actual static checks](evidence/M2_SOURCE_AUDIT.json).

## Explain like five

We made pretend shop cards so we could practise safely. Some cards describe products the owner chose. Other cards tell example stories about pretend customers, purchases and complaints. A separate book contains examples of how people ask for help. The example stories and language book cannot tell the real running demo that a customer owns an order or has a right to a refund. Its own guarded records must answer those questions.

The analogy stops at trust: a record saying “approved” is not enough. We must know who approved it, for what purpose, and whether it belongs to the signed-in customer and merchant.

## Audit boundary and historical reconciliation

The attached M2 directive refers to a November 8 report with 2 merchants, 4 customers, 8 orders and 2 draft policies. Its suggested paths `projects/customer-resolution-agent/data/fixtures/retail.json` and `projects/customer-resolution-agent/research/datasets-and-provenance.md` do **not** exist in this repository. No matching original November 8 artifact was established. Its exact creation method, file hash and customer/order identities are **UNKNOWN** here. Do not rewrite current records to fit those old counts.

The independently verifiable repository stages are:

| Stage | Exact source | Measured prepared counts | Meaning |
|---|---|---|---|
| November 10 preparation | `data/synthetic/retail_seed.json` | 162 rows across 32 populated logical tables; 2 merchants, 6 customers, 8 products, 8 variants, 8 inventory rows, 6 orders, 8 items, 6 payments | Deterministic fictional scenarios, not application execution |
| Owner-reviewed catalogue extension / CAT-G2 | `data/synthetic/catalogue_expansion_preview.json` | Exactly 10 products +18 variants +18 inventory rows =46 additions | No new customers, orders, payments or policy versions |
| Combined accepted catalogue source | `data/synthetic/retail_catalogue_18.json` | 208 rows; 2 merchants, 18 products, 26 variants, 26 inventory rows; historical 6 customers and 6 orders remain | All original 162 records preserved canonically |
| Milestone 1 runtime loading | `backend/retail/seed.py:load_approved_sources`, `seed_catalogue` | Contract loads 2 merchants, 18 products, 26 variants, 26 inventory rows and 18 image subjects; archives all 208 source rows | These are loader-contract counts, **not a fresh live database query** |
| Running M1/M2 demonstration | Guarded PostgreSQL services | Current users/orders/payments/conversations: **NOT QUERIED by this PM audit** | Created by actual registration, checkout and authorized support interactions; counts may grow |

The original and combined JSON retain `source_kind="synthetic"`, seed `20261110`, logical clock `2026-11-10T12:00:00Z`, `policy_values="unapproved_fixture_parameters"` and `not_application_execution=true`. Dates inside these fixtures are chosen scenario dates, not real trading evidence.

## Significant source categories

The following tables together supply the requested source, purpose, origin, creation method, script, manual/generated/imported distinction, version/count/approval, quality limits and agent-authority decision for each category. “Runtime authority” always means an authorized query bound to the verified session; source-file existence is not permission.

| Category / logical table | Exact prepared source and counts: original → combined | Purpose and creation method |
|---|---|---|
| Merchants / `merchants` | Both JSON files, 2 →2 | `data/generate_synthetic.py:build` contains the two names and derives UUIDv5 IDs from `merchant-0/1`; generated from authored constants |
| Products / `products` | Both JSON files, 8 →18; preview contains 10 additions | Original four product tuples repeated per merchant; `data/generate_catalogue_expansion.py:PRODUCTS/build_additions` transforms exact owner-reviewed catalogue constants into records |
| Variants / `product_variants` | Both JSON files, 8 →26; preview adds18 | Original SKU/attributes/price formula; expansion preserves approved size-specific IDs/SKUs/prices and sale units. Original catalogue price is the tuple purchase price plus100 cents, deliberately unlike historical snapshots |
| Inventory / `inventory` | Both JSON files, 8 →26; preview adds18 | Original `50 + random.Random(20261110).randint(0,10)` draws; expansion uses fixed owner-reviewed quantities and reserved0, not additional random draws |
| Customers / `customers` | Both JSON files, 6 →6 | Three generated fictional display names/reserved-domain addresses per merchant; deterministic keys. These are not active M1 login accounts |
| Orders / `orders` | Both JSON files, 6 →6 | Three authored scenario statuses per merchant: processing, delivered, shipped; fixed placement date, owner FK and fixture-policy FK; generated from loops |
| Order items / `order_items` | Both JSON files, 8 →8 | Processing order has laptop and headphones; other orders each have one item. Quantity1 and immutable example purchase prices; generated linked records |
| Payments / `payments` | Both JSON files, 6 →6 | Amount calculated from chosen item prices; fixed captured state/time and `provider="simulation"`; no actual funds or card records |
| Fulfilment / `fulfilment_events`, `shipments`, `delivery_events` | Both: 18 events, 4 shipments, 2 delivery events | Fixed state chains and dates conditional on each scenario; generated history, not carrier evidence |
| Support / `conversations`, `messages`, `support_cases`, `case_evidence`, `agent_findings` | Both: 6 rows in each named table | Authored complaint templates, references and linked findings. They describe scenarios; they are not proof an agent verified an actual case |
| Agent execution examples / `agent_traces`, `agent_actions` | Both: 6 in each table | Generator explicitly uses `fictional_trace_not_execution`/`fictional_record`; latency/tokens/cost are null, not measured |
| Policies / `policies`, `policy_versions`, `policy_approvals` | Both: 2 in each table | Authored fixture-only parameter objects and fictional approval records; every version has `owner_approved=false`. See [exact register](../policies/M2_POLICY_SOURCE_AND_APPROVAL_REGISTER.md) |
| Other identity/cart examples / `staff`, `carts`, `cart_items` | Both: 2 in each table | Generated from the same merchant/customer loop and authored role/cart constants; no active staff credential or actual saved M1 cart is established |
| Return/refund examples / `return_requests`, `return_items`, `refund_requests`, `action_approvals` | Both: 2 in each table | Each delivered damaged-item scenario gets a fixture-approved return and a pending refund/approval bound to its item/payment. No `refund_events` row or real issuance exists |
| Notifications/audit/demo examples / `notifications`, `email_outbox`, `audit_events`, `simulation_events` | Both: 6 in each table | Authored fixed-time case-update/audit/clock records. Outbox says `simulated_delivered`; this is not an outbound email, human action or executed simulation |
| Customer-language examples | `data/external/bitext/Bitext_Sample_Customer_Support_Training_Dataset_27K_responses-v11.csv`: 26,872 rows | Imported public Bitext language examples via `data/acquire_bitext.py`; no merchant/order/customer FK relationship to our synthetic records |
| Evaluation scenarios | `evaluation/PLAN.md`: E01–E20 designs; `docs/product/PRODUCT_CATALOGUE_EXPANSION_PROPOSAL.md`: E-CAT-01–10 designs | Authored expected-behavior specifications. M1 tests construct separate isolated runtime fixtures; M2 tests/evaluations must report their own actual execution |

The exact person/tool authoring the original source constants is not established by the source alone; **UNKNOWN** where no owner record identifies the decision. The script establishes how records are constructed, not a real-world source for invented business facts.

## Approval and permitted agent use

| Category | Approval/evidence status | Quality findings and limitations | May an M2 runtime agent treat it as authoritative? |
|---|---|---|---|
| Merchant/catalogue/variants | CAT-G1 exact business values and CAT-G3 mapping design approved; later G2 acceptance and M1 loading source are recorded | Source identities/merchant links preserved; original unusual cross-name product labels remain exact. Appearance descriptions do not establish unrecorded warranty/performance specifications | Only the appropriate session-scoped runtime catalogue/tool result, within fictional-demo scope |
| Inventory | Approved **initial** fixture quantities | Source stock is not current stock after real demo checkout; never refill or promise current availability from static JSON | Only current authorized runtime inventory; support tools remain read-only |
| Historical customers | Fictional scenario preparation; not an identity/security approval | Reserved `example.invalid` addresses; no registration/password evidence; no entitlement to the running demo | No. The authenticated runtime `users` identity is authoritative |
| Historical orders/items/payments/fulfilment | Fixture preparation, not actual M1 purchases | Relationships and totals checked; dates/states intentionally authored. Source customer identity must not be transplanted into a current session | No direct fixture/archive access. Use current owned runtime order services |
| Historical support/agent records | Simulated examples only | No actual agent execution, paid call, delivery confirmation or human case action occurred because a fixture says so | No. M2 must persist its own actual conversation/findings/escalation/trace records |
| Other historical staff/cart/return/refund/outbox/audit/simulation records | Scenario preparation only, not active roles or executed workflow | Fixture-approved returns and pending approvals do not authorize a runtime actor; simulated mail/audit entries are authored examples | No direct runtime authority; no sensitive operation or notification success may be inferred from these archived examples |
| Store commercial policies | **No owner-approved merchant return/exchange/shipping/cancellation terms found** | Two versions explicitly reject owner approval; fixture-only approval scope cannot override that flag | No. Missing/draft/conflicting policy returns uncertainty; proposals stay inactive |
| Approved platform principles | D04 separate refund approval; D17 evidence; D20 versioning; O07 defaults in M1 owner addendum and current M2 directive | These are platform rules, not a complete merchant returns/refund/shipping contract or a promised response deadline | Applicable approved principles may constrain behavior; they do not fill missing commercial terms |
| Bitext | Local pinned copy with CDLA-Sharing-1.0 license evidence | Generic placeholder responses, duplicate instructions, no real event timestamps. No fine-tuning or current merchant policy authority | No business-fact/policy authority. Optional isolated language/evaluation study only |
| Evaluator expected outcomes | Test-only specifications | Some older cases concern later milestones and unresolved policy choices. No hidden holdout is proved merely by a gitignored path | Never retrieve evaluator-only expected answers into runtime context |

## Provenance, versions and licensing

| Source | SHA-256 / version |
|---|---|
| Original JSON | `6c69a67a738f35e045d34c8c25327fa767724ebe55b690d1ea0d8ba7582fff27` |
| Combined JSON | `153a2949b85c205d046f8d896992aaab995df4eccf87f8d70f99929e410bb8bf` |
| Expansion preview | `dfb39b53e0245a7bac8cedc58000bf8a363980cf98b8ac8c1ee9c255cde728db` |
| Original generator | `1f349031d699b39482ed7f7e447ffb08bdb7a904472c42bfdc3b51deb453c9da` |
| Bitext raw CSV | `6f81102b0100b97b8468eb04368033a23206bf1fde9d53500d5806ec1001a434`, 19,202,474 bytes |
| Bitext GitHub revision | `72ea2203180d14a416b579c657033ecd21e59a11` |
| Bitext Hugging Face revision | `430d1a89bd93bd1fa23c16f29dd53e73f0087443` |

All other inspected script/manifest/approval/license hashes are in the audit JSON. The combined loader pins both source and variant-image-map hashes, validates them and refuses conflicting/partial archives rather than silently replacing records.

Bitext source: [pinned CSV](https://raw.githubusercontent.com/bitext/customer-support-llm-chatbot-training-dataset/72ea2203180d14a416b579c657033ecd21e59a11/data/Bitext_Sample_Customer_Support_Training_Dataset_27K_responses-v11.csv). License evidence: local `data/external/bitext/LICENSE.txt` and [pinned provider license](https://raw.githubusercontent.com/bitext/customer-support-llm-chatbot-training-dataset/72ea2203180d14a416b579c657033ecd21e59a11/LICENSE.txt). `data/manifests/bitext.json` records acquisition November 10, 2026 and CDLA-Sharing-1.0. Preserve provider attribution, license and change notices when sharing covered data; this report is evidence of the recorded license, not legal clearance for every future distribution. No data redistribution or fresh acquisition was performed here.

The synthetic records come from local authored code and owner catalogue decisions, not Olist/UCI transactions. Those external datasets appear as research options; no imported transaction file or linked real-world customer/order origin was established. Product-image rights are separately gated and do not become approved through catalogue-data acceptance.

## Actual checks and limits

The PM audit ran read-only standard-library Python via PowerShell `python -B -X utf8 -`. It inspected JSON/CSV/source text, counted records, computed SHA-256, checked canonical retention of all 162 original records, checked the six order/customer/merchant relationships and item/payment totals, and confirmed every source payment uses simulation. It freshly confirmed Bitext's26,872 rows, category counts and 2,237 exact repeated instructions against the saved profile. Result: PASS for those static checks; zero owner-approved source policy versions.

Saved November10 profiling additionally reports 0 exact duplicate rows,2,800 normalized repeated instructions,6,670 placeholder instructions, no empty cells and no replacement-character rows. Those additional profile checks are historical evidence, not all rerun here. `data/manifests/preparation_checks.json` records12 intentionally corrupted source fixtures rejected; `qa/runs/catalogue_18/g3/g2_final_acceptance_check.json` records the later G2 exact-value, reproducibility, corruption and preservation checks. Neither is a fresh application authorization or agent benchmark.

One exploratory reader initially treated a manifest's integer count map as a list-of-record table and stopped with `TypeError`; inspection was corrected to distinguish metadata counts from actual table arrays. No file or application data was changed by that failed read. No generation/acquisition CLI, database query, application test, network request, paid call or application write was performed by this PM audit. M2 implementation/tests are the engineer's separate authorized work.

Compact guard audit: the adopted code-humanizer snapshot was read; searches reused existing generators, validators, manifests and owner records before writing documentation. Ephemeral inspection used standard-library `pathlib`, `json`, `csv`, `hashlib` and collections rather than adding another permanent data tool. No application cleanup or persistent code path was authored. The PM's source/Markdown checks are self-verification; independent QA must review them separately. Runtime authorization, real-LLM performance and live database totals are intentionally uncovered by this static audit.

## Integration handoff

1. Keep the original and combined sources and all owner decisions unchanged.
2. Expose only session/merchant/owner-bound live order DTOs to agents, never the private `source_records` archive or raw fixture customer lists.
3. Start merchant commercial-policy retrieval with no falsely approved source entries. Return a structured missing/draft result until a real owner approval is supplied.
4. Use the [one owner-review package](../policies/M2_PROPOSED_FICTIONAL_STORE_POLICIES_FOR_OWNER_REVIEW.md) to settle remaining material rules together; independently safe order/chat/history/escalation work continues.
5. Keep deterministic demonstration mode and actual M2 trace records visibly separate from real-LLM reasoning or historical synthetic trace examples.

## Later engineer runtime-count addendum

The static PM pass above deliberately made no database queries. A later authorized engineer pass read only aggregate counts from the local development database at **2026-11-21 18:30:35 UTC**. The exact receipt is `docs/data/evidence/M2_RUNTIME_COUNTS.json`; no personal fields were selected and no business row was changed. Earlier NOT QUERIED statements describe the initial static pass, not a claim that these later aggregate observations are unavailable.

| Live table/category at that observation | Count |
|---|---:|
| Merchants | 2 |
| Products / variants / inventory records | 18 / 26 / 26 |
| Product-image mappings / privately archived source rows | 18 / 208 |
| Users | 2, both staff; zero customer/demo users |
| Orders / order items / payments / fulfilment events | 0 / 0 / 0 / 0 |
| Support conversations / messages / escalations / agent runs | 0 / 0 / 0 / 0 |
| Runtime policy versions | 0 |

These are current local snapshot counts, not permanent targets or the six historical fixture customers/orders. The exact individual creation events for the two staff identities were not reconstructed by this aggregate query: the staff-provisioning and simulation-operator CLI paths exist, but the query alone does not prove which path created each row. That individual origin remains UNKNOWN here; fixture customers were not activated. Actual M2 test accounts, purchases and conversations were created only in isolated test schemas and removed by their fixtures. The live demonstration begins without fabricated customer purchases or support history. Future legitimate owner interaction can change these runtime counts without changing the preserved source datasets.

The private backup and independently checked separate restore preserve every one of the 19 pre-M2 tables. The additive migration creates five empty support/policy tables. This proves preservation at the recorded integration checkpoints; it does not assert that an actively used database will remain unchanged forever. See `docs/engineering/m2/evidence/LOCAL_INTEGRATION.json` and `qa/milestone_2/evidence/INDEPENDENT_LOCAL_INTEGRATION.json`.
