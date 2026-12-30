# HTTP API

While the server runs, `/docs` shows the same routes interactively and `/openapi.json` gives them in machine-readable form. The two shops are `juniper` and `harbor`. Except for the first table, every path below starts with `/api/v1/merchants/{slug}`. A test (`qa/session_025/test_api_document.py`) fails when this page and the server list different routes.

| Method | Full path | Contract |
|---|---|---|
| GET | `/api/v1/health` | `{status,payments:"simulated"}`; asks the database one question |
| GET | `/api/v1/merchants` | `{items:[{id,slug,name}]}` |

## Shop and customer account

| Method | Scoped path | Contract |
|---|---|---|
| GET | `/categories` | `{items:[{id,slug,name}]}` from that merchant's published catalogue |
| GET | `/products` | `search`, `category`, `sort` (`name`, `price_low` or `price_high`), `limit` 1–100 and `offset` 0–10000; `{items,total,limit,offset}` |
| GET | `/products/{uuid}` | One product belonging to the route merchant; foreign IDs return 404 |
| GET | `/images/{subject_id}` | Only eligible, visually approved, rights-verified bytes with matching SHA-256; otherwise 404 |
| GET | `/auth/csrf` | Issues an HttpOnly CSRF cookie and returns `{csrf_token}` |
| POST | `/auth/register` | `{email,password,display_name}` → 201 `{user,csrf_token}` with rotated session |
| POST | `/auth/login` | `{email,password}` → `{user,csrf_token}`; customer audience only |
| POST | `/auth/demo` | Creates a temporary fictional demo identity, isolated audience and 24-hour session; no client-selected role |
| POST | `/auth/logout` | Revokes the current session and clears cookies; 204 |
| GET | `/session` | `{user:null\|User,csrf_token}`; expired sessions become unauthenticated |
| GET | `/account` | Current shopper's safe account DTO |
| PATCH | `/account` | `{display_name}` → updated DTO; account fields cannot be overposted |
| DELETE | `/account` | `{password}` → 204; reverified password, anonymized profile, revoked sessions, cleared cart, preserved order/audit/recovery integrity |
| GET | `/cart` | Current shopper's DB-persisted cart, authoritative prices and stock |
| PUT | `/cart/items/{variant_uuid}` | `{quantity}` sets absolute quantity; positive strict integer within PostgreSQL int4 range and current stock |
| DELETE | `/cart/items/{variant_uuid}` | Removes only this shopper's matching cart line |
| POST | `/checkouts` | `{cart_version,simulation_outcome:"success"\|"failure"}`, required `Idempotency-Key` 16–100 characters `[A-Za-z0-9_-]` |
| GET | `/orders` | Current shopper's orders; bounded `limit` and `offset` as above |
| GET | `/orders/{uuid}` | Purchase snapshots and fulfilment history, merchant + owner checked |
| GET | `/orders/{uuid}/cancellation` | Which items can be cancelled now, and the reason when one cannot |
| POST | `/orders/{uuid}/items/{uuid}/cancel` | `{confirmed:true}` cancels one item while the order is being processed. It pays nothing: staff open the refund |
| GET | `/orders/{uuid}/returns` | Which items can be returned now, the last day, and the reason when one cannot |
| POST | `/orders/{uuid}/items/{uuid}/return` | `{confirmed:true,reason}` returns one delivered item. It pays nothing: staff open the refund |
| GET | `/messages` | The customer's shop messages, unread first; `has_more` says if there are more |
| GET | `/messages/unread` | `{unread}` |
| POST | `/messages/read` | `{ids}`, 1 to 50 → marks those messages as read and returns `{unread}` |

## Staff sign-in and orders

| Method | Scoped path | Contract |
|---|---|---|
| GET | `/staff/auth/csrf` | Separate staff CSRF cookie/token |
| POST | `/staff/auth/login` | Merchant-scoped provisioned staff credentials only; distinct session cookie and audience |
| GET | `/staff/session` | Staff session validation; customer/demo cookies cannot authenticate here |
| POST | `/staff/auth/logout` | Revokes staff session and clears staff cookies |
| POST | `/staff/orders/{uuid}/transitions` | `{to_state:"shipped"\|"delivered",stable_key,logical_at?:ISO8601}`; authorized local/test staff only, exact transition chain, repeat keys return the original transition |

## Support chat and staff cases

| Method | Scoped path | Contract |
|---|---|---|
| GET | `/support/conversations` | The customer's own chats, 50 at a time from `offset`; `has_more` says if there are more |
| POST | `/support/conversations` | `{subject?}` → 201 and a new chat |
| GET | `/support/conversations/{uuid}` | One own chat with up to 100 messages; `before_sequence` gives older ones |
| POST | `/support/conversations/{uuid}/messages` | `{content,request_id}`. The same `request_id` and text return the saved reply; other text gives 409. At most 20 messages a minute |
| POST | `/support/conversations/{uuid}/reopen` | Opens a closed chat again |
| GET | `/support/conversations/{uuid}/traces` | How the answers were made, for 30 days |
| GET | `/staff/cases` | Unclaimed cases, the person's own, and cases whose staff account is switched off (`needs_takeover`). A Manager also sees the cases of working colleagues (`with_colleague`). 100 at a time from `offset` |
| POST | `/staff/cases/{uuid}/claim` | Takes an unclaimed case, or takes over a case whose staff account is switched off. A Manager can also take over from a working colleague. Every takeover is recorded as `support.case_taken_over`. For other staff, 409 when a working colleague has the case |
| GET | `/staff/cases/{uuid}` | A case claimed by this person, with its private notes; otherwise 404 |
| POST | `/staff/cases/{uuid}/notes` | `{content,request_id}` → a private note that the customer never sees |
| POST | `/staff/cases/{uuid}/replies` | `{content,request_id}` → a message to the customer |
| POST | `/staff/cases/{uuid}/questions` | `{content,request_id}` → a question; the case then waits for the customer |
| POST | `/staff/cases/{uuid}/hand-back` | The assistant answers this chat again; 409 while the customer waits for a person |

Three more addresses under `/support/inspector` exist only in local and test settings with the inspector switched on.

## Refunds and the manager control room

Everyone here must be signed in as staff of that shop. The addresses under `/staff/manager` answer 403 `MANAGER_REQUIRED` to staff who are not Managers.

| Method | Scoped path | Contract |
|---|---|---|
| GET | `/staff/refunds` | Refunds of this shop, and cancelled or returned items that still need one |
| POST | `/staff/refunds` | `{order_reference,amount_minor,cause:"change_of_mind"\|"shop_mistake",reason,request_id,order_item_id?}` → 201 and a request. Nothing is paid |
| POST | `/staff/refunds/{uuid}/check` | `{approve,note}`. Only a Manager, and never the person who asked |
| POST | `/staff/refunds/{uuid}/pay` | `{idempotency_key}`. A third person pays an approved refund, once. Simulated, and only in local and test settings |
| GET | `/staff/outbox` | The shop's pretend emails, with masked addresses. No email is ever sent |
| GET | `/staff/manager/overview` | Counts, low stock and recent audit events |
| GET | `/staff/manager/prices` | Every product option with its price |
| POST | `/staff/manager/prices/{uuid}` | `{price_minor}`, 0 to 1,000,000. Orders already placed keep their price |
| POST | `/staff/manager/products/{uuid}/name` | `{name}` |
| GET | `/staff/manager/policies` | The shop rules and all their versions |
| POST | `/staff/manager/policies` | `{policy_key,content}` → 201 and a draft |
| POST | `/staff/manager/policies/{uuid}/approve` | `{starts_at?}`. The author of the draft gets 403 `AUTHOR_CANNOT_APPROVE` |
| POST | `/staff/manager/policies/{uuid}/withdraw` | Withdraws a draft that is not approved. It stays in the list, marked as withdrawn |

## Details

Every state-changing cookie request requires an exact configured `Origin`, matching `X-CSRF-Token` and HttpOnly CSRF cookie, a valid signed CSRF token and, after authentication, the session's matching stored token hash. `Sec-Fetch-Site: cross-site` is rejected. Registration/login also require CSRF. Anonymous GET requests cannot read private carts or orders.

Customer/demo cookie names: `retail_session`, `retail_csrf`, scoped to the merchant route. Staff names: `retail_staff_session`, `retail_staff_csrf`, scoped to its `/staff` namespace. Cookies are HttpOnly; sessions use SameSite=Lax and CSRF cookies Strict. Secure defaults to true; only explicitly configured local/test HTTP uses false. Staff cannot register through HTTP, and customer login rejects staff identities.

Passwords are 12–128 characters, hashed using Argon2id through `argon2-cffi`. Emails are normalized by trimming and lowercasing; provider-specific alias rules are not guessed. Use a fictional `@example.com` address for demonstration registration; no email is sent. Reserved `.invalid` source customers remain archived fixtures and are not imported as usable login accounts. Failed login uses the same message and an Argon2 dummy comparison when the email is absent. Registration failure uses a generic unavailable message; successful registration necessarily establishes an account/session, so this is not a claim of perfect registration enumeration resistance. Sign-in, registration and account deletion allow 20 tries in five minutes, counted in the database per HMAC-redacted client address and, where there is one, per account and page. This is a technical abuse control, not a business purchasing limit.

`User` contains `id`, `merchant_id`, `email`, `display_name`, `kind`. Password/session hashes never appear in the DTO. Product variants preserve original `attributes`, including numeric values, `price_minor`, `currency`, `sku`, `available_quantity` and `sale_unit`. Images contain `subject_id`, `url`, `alt_text`, `status`; an approved picture has a `url` and `status:"available"`. A picture without approval has `url:null,status:"placeholder"`. All pictures in the practice catalogue are approved for this local demonstration only.

Cart: `{id,version,items,subtotal_minor,total_minor,currency}`. Each line contains `variant_id,product_id,product_name,sku,attributes,quantity,unit_price_minor,line_total_minor,available_quantity,sale_unit,image`. Cart contents do not reserve inventory. J01 quantities count one matching sneaker pair; towels count two-towel sets, as preserved in source attributes. All totals use integer minor units.

Checkout returns `{operation_id,status,order_id,order_ref,total_minor,currency,policy_context,message}`. A simulated failure is a 200 business result with `status:"failed"`, null order IDs, a failed simulated payment attempt, and unchanged cart/inventory. Explicit retry with a new attempt key on the same unchanged cart version belongs to the same checkout operation. No automatic payment retry occurs. Same key + same canonical request returns its saved result; changed payload conflicts with 409. Concurrent duplicate submissions serialize on the owned cart and cannot create a second purchase. Inventory rows lock in a stable variant order before availability validation. Successful order/items/payment/stock/cart/audit/idempotency changes commit together before HTTP success is sent. Interrupted transactions roll back.

The amount is the product subtotal only. No tax, shipping or discount calculation is implemented. Zero adjustment DTO fields do not establish a tax exemption or free-shipping policy. If a stored cart-line reviewed price differs from the authoritative price, checkout returns `PRICE_CHANGED`; explicitly re-add that item to review the new price.

Orders contain `id,reference,status,payment_status,currency,total_minor,created_at,items,fulfilment_events,policy_context,shipping_minor,tax_minor`. Purchase items preserve name/SKU/attributes/unit-price/quantity snapshots. Source-compatible fulfilment is `placed → processing → shipped → delivered`; a captured simulated payment accompanies the processing order. Automatic timing (60 seconds per subsequent step) is a local demonstration setting, never a promised delivery service level. Deterministic tests use manual mode and an explicit offset-aware logical time. A customer cannot advance their order.

Errors are `{error:{code,message,correlation_id}}`: 401 authentication, 403 forbidden/CSRF, 404 unavailable/foreign resource, 409 current-state conflict, 422 invalid input, 429 too many sign-in tries or chat messages, 503 database failure or a chat message still being answered (`CHAT_BUSY`). Validation responses omit raw inputs and error contexts, including passwords. SQLAlchemy hides bound parameters; startup documentation disables HTTP access logs. The server has never been deployed.
