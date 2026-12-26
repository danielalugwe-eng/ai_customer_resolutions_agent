# How our fictional business data was created

November 21, 2026. Read alongside [the provenance audit](M2_BUSINESS_DATA_PROVENANCE_AUDIT.md) and its [source hashes/checks](evidence/M2_SOURCE_AUDIT.json). No generation command in this document was executed by the PM audit.

## Explain like five

First we wrote recipe cards for two pretend shops. Each recipe gives every pretend customer, product and order a stable label. We added arrows so an order points to its customer and its items. We checked the arrows and counted the pretend money. Later the owner chose ten extra products, so we added their cards without changing the old ones. Finally, the running shop copied only the approved shelves into its own notebook. People create new pretend accounts and purchases by actually using that shop.

The example-customer cards stay in an archive. They do not become somebody's signed-in account. A sample policy card saying “fixture only” stays a sample even if another sample card says a fictional reviewer approved it.

## 1. Establish what is known and what is unknown

The November8 report mentioned by the M2 directive describes four customers and eight orders. Its two suggested `projects/customer-resolution-agent/...` paths are absent here. Its original recipe, bytes and identities are UNKNOWN. The present `data/generate_synthetic.py` establishes a different, verifiable November10 fixture with six customers and six orders. These are historical stages, not a contradiction to solve by editing current data.

The exact person or earlier tool that authored every original constant is not proved by this repository's source alone. Where an owner-approved catalogue proposal exists, that proposal is the decision evidence. Elsewhere the script proves a construction method, not a real-world commercial origin.

## 2. The original recipe

`data/generate_synthetic.py` defines:

- `SEED = 20261110` for a local `random.Random` instance.
- `NOW = "2026-11-10T12:00:00Z"` as the chosen scenario clock.
- UUID namespace `9b9fc150-31bd-45e5-9607-2ec631200e12`.
- `identity(value)`, which returns UUIDv5(namespace, value).
- `build()`, which constructs the linked table arrays.
- `verify(fixture)`, which checks the prepared relationships and amounts.
- `main()`, which writes the original JSON and its manifest.

A seed is a starting value for a pseudorandom sequence, not encryption. The same recipe and draw order reproduce its original inventory quantities. Inserting new random draws into that old loop could change later Harbor quantities. That is why the expansion uses fixed allocations instead.

A UUIDv5 label is derived from the namespace plus a stable key, such as `merchant-0`, `customer-0-0`, or `order-0-0`. Repeating that exact key yields the same source identifier. UUIDv5 predictability does not grant access. Live application IDs/session checks are separate.

`build()` loops over two merchants. For each it creates three customer records, one staff example, a fixture policy/version/approval, four products/variants/inventory rows, a cart, and three order scenarios. The processing order has laptop and headphones; delivered and shipped scenarios have one item each. Fixed events connect placed→processing→shipped→delivered as appropriate. Example complaints, cases, findings, pending refunds, notifications and traces complete the scenario.

Most names, dates, statuses and prices are authored constants. Only the original stock quantity uses the seeded random draw: `50 + rng.randint(0,10)`. Prices/quantities are not measured market facts. Product names are preserved exactly, including unusual cross-name labels. Source purchase prices deliberately differ from current catalogue prices by100 cents to test snapshot semantics; that is not a live discount rule.

The resulting JSON has 162 records across 32 populated logical tables. Its “agent traces” explicitly say `fictional_trace_not_execution`; latency, token and cost fields are null. A captured payment row is simulated money. A pending refund request is not an issued refund.

## 3. Follow one actual linked example

These are selected fields from the original JSON, not a new transaction, active login or private customer record:

| Record | Exact source identity / relationship |
|---|---|
| Merchant | Juniper General Demo: `291b4e27-a340-52de-9ae9-c70fe5213928` |
| Customer | `8cd6e082-447d-5e37-96f9-7f43e6efc658`, display name `Fictional Customer 0-0`, same merchant |
| Order | `ba28618e-e1bb-52a3-a2ef-40317b76daf4`, reference `DEMO-0-0`, customer ID above, same merchant, processing |
| First item | `bab00f07-0e2c-57fb-ae71-d43de022de4a`, order ID above, variant `065fc508-4330-56e6-9b8c-041239db3f3c`, quantity1, purchase price89900 cents |
| Second item | `8d1ce233-fadd-54ef-a96f-5c2bbdb516a2`, same order, variant `63583809-6068-5623-89ef-7149c81cd981`, quantity1, purchase price7900 cents |
| Payment | `2db68f1b-8be4-54a7-a6f0-24f1b14ccd05`, same order/merchant, amount97800 cents, provider `simulation` |

The arithmetic is89900+7900=97800. An order's customer arrow and every item's merchant/order arrow must point to the intended row. JSON arrows are just fields; preparation checks validate them. In PostgreSQL the real schema adds foreign keys/constraints, and the service adds session/owner authorization. Passing a static JSON check cannot prove runtime access control.

## 4. Add the ten approved catalogue products

The frozen reviewed proposal is `collaboration/snapshots/2026-11-12-before-g1-g3-approval/PRODUCT_CATALOGUE_EXPANSION_PROPOSAL.md`. The exact owner approval is `collaboration/handoffs/incoming/OWNER_APPROVAL_CATALOGUE_G1_G3_2026-11-12.md`; the decision addendum is `docs/product/CATALOGUE_G1_G3_APPROVAL_2026-11-12.md`. Later G2 acceptance is reflected in the G3/M1 records; earlier “not yet authorized” paragraphs remain historical rather than retroactively rewritten.

`data/generate_catalogue_expansion.py` imports the existing `identity` and `verify`. Its `PRODUCTS` tuple stores exact approved names, categories, USD-cent prices, descriptions, colours, size choices and stock distributions. `build_additions()` derives the reviewed UUID/SKU keys and creates exactly 10 products,18 variants and 18 inventory rows. Sneaker sizes EU39–EU44 each retain their own variant and stock but sell by matching pair; hoodie S/M/L/XL retain their own variants; towel inventory counts two-towel sets.

`build_outputs()` deep-copies the original and appends only those 46 rows. `validate_combined()` compares canonical JSON against the exact original-plus-approved-additions structure, rejecting numeric type substitutions as well as changed values. The original 162 rows remain byte-equivalent at the canonical-record level. The resulting combined file has 208 rows,18 products and 26 variants/inventory rows. No old customer, order, price snapshot or policy is regenerated.

The separate image mapping connects26 variants to18 product subjects. Same-product sneaker sizes share CATIMG-J01; hoodie sizes share CATIMG-H05. Products/merchants never merge. Mapping and visual appearance do not establish usage-rights approval or product performance claims.

## 5. Load the running application without resetting it

`backend/retail/seed.py:load_approved_sources` verifies the pinned combined-JSON and variant-map hashes, reuses `verify`, and checks catalogue/image relationships. `seed_catalogue` archives all 208 source rows in private `source_records`, then activates only the merchant/catalogue/variant/inventory/image records.

The historical customer, order, support and policy examples are **not** turned into active users/orders/approved policies. Actual M1 registration creates a runtime user with a password hash; checkout creates an owned runtime order, item/payment snapshots and fulfilment/audit facts in a transaction. M2 reads those authorized live records, not the historical archive.

On a repeat seed, the code verifies the existing archive and immutable catalogue fields. It preserves purchased live stock, accounts, orders and previous business state. Partial/conflicting destinations fail instead of silently overwriting. This is idempotent loading: a safe repeat verifies the same initialization rather than creating another copy or restocking the shop.

## 6. Keep the language book separate

`data/acquire_bitext.py` pins the provider GitHub/Hugging Face revisions, obtains the license before the CSV, checks its checksum and writes the local provenance/profile. The saved dataset has 26,872 language examples with `flags`, `instruction`, `category`, `intent`, `response`. It has no real relationship to our merchant/customer/order IDs.

Bitext can help study language or build carefully separated evaluation inputs. Its response text cannot prove an order exists, establish a merchant return window, authorize a refund or be pasted into the runtime as a verified answer. Near-duplicate/template families need grouping before a future split. No reliable event timestamps exist for an invented chronological split. No training, new acquisition or paid call was performed in this audit.

## 7. Reproduction commands and side effects

The following are existing source commands for understanding/review, **not commands run by this PM audit and not instructions to reset the live demo**:

| Command from the indicated directory | What it does / warning |
|---|---|
| Root: `python -B data/generate_synthetic.py` | Rebuilds and writes the original JSON/manifest. It can overwrite historical evidence; do not run casually on the protected project |
| Root: `python -B data/verify_preparation.py` | Rebuilds objects in memory, checks determinism and12 corruptions, and **rewrites** `data/manifests/preparation_checks.json`; it is not a harmless read-only status command |
| Root: `python -B data/generate_catalogue_expansion.py --output-root .` | Uses an exact allowlist and pinned inputs; existing exact candidates remain unchanged, conflicts/partial sets are refused |
| Root: `python -B qa/verify_catalogue_expansion.py --output-root . --compare-root qa/runs/catalogue_18/g2/recovery-final-a` | Existing G2 integrity/reproducibility checker; historical exit0 evidence is under `qa/runs/catalogue_18/g3/g2_final_acceptance_check.json` |
| Root: `python -B data/acquire_bitext.py` | Makes network requests and writes acquisition/profile evidence; not needed to read the existing pinned copy |
| Backend, with approved private migration configuration: `./.venv/Scripts/python.exe -m retail.cli seed` | Writes/verifies the active database; not an audit-only read and not needed to investigate static origins |

The new PM audit instead used inline standard-library read-only JSON/CSV/hash checks. Its evidence JSON records counts, hashes, preserved original records, payment/ownership relationships and limits. It did not run the commands above, query live DB counts or certify agent behavior. Independent M2 QA must validate the actual implemented service and conversation/tool boundaries.
