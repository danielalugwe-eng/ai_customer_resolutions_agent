# Juniper & Harbor storefront

Like five: this is the shop window. React puts the shelves, basket and account forms on the screen. FastAPI is the shopkeeper who checks the prices, stock and customer before changing anything. PostgreSQL remembers the results.

## Run locally

Use Node 24 LTS (the verified local version is 24.11.1). Start the PostgreSQL and FastAPI services using the project Milestone 1 startup instructions first. From PowerShell:

```powershell
Set-Location E:/ai_customer_resolutions/frontend
npm.cmd ci --ignore-scripts
npm.cmd run dev
```

Open <http://127.0.0.1:5173/>. Development traffic under `/api` is proxied to <http://127.0.0.1:8000/>. Both servers bind to loopback. Nothing is published.

The public `.env.example` contains only the proxy address. Copy it to `.env` if changing that address, or set a PowerShell environment variable:

```powershell
$env:M1_API_PROXY_TARGET = 'http://127.0.0.1:18001'
npm.cmd exec vite -- --host 127.0.0.1 --port 15173 --strictPort
```

That override supports independent QA against its isolated database and backend. No secret belongs in a frontend environment variable. Browser code uses only same-origin `/api/v1` requests with cookie credentials. The production bundle still requires an authorized same-origin reverse proxy; the Vite development proxy is not a deployment configuration.

## Try the shop

1. Choose Juniper or Harbor. The URL selects the merchant; the backend verifies the merchant on every private request.
2. Open **Shop all**, search, filter a category, and open a product.
3. Create a fictional account, using a new password of 12–128 characters. Do not enter actual customer data or reuse a real password.
4. Choose an available variant. Juniper sneakers are sold as one matching pair; towel quantities refer to sets. The UI displays the sale unit provided by the backend.
5. Add to the cart, change the quantity, and continue to checkout.
6. Choose successful or failed simulated payment. No payment-card fields exist.
7. After success, open the order. Its prices are the purchase snapshot. Fulfilment progresses through the separately authorized simulator; customers have no state-change controls.
8. Account details support display-name updates and controlled account anonymization. Sign out remains available on mobile and desktop.

Checkout assesses the product subtotal only. Tax and delivery are not assessed in this simulation. This does not decide future tax or shipping policy.

## Files and flow

| File                                                    | Purpose                                                                               |
| ------------------------------------------------------- | ------------------------------------------------------------------------------------- |
| `src/main.tsx`                                          | React root, browser routing and CSS entry                                             |
| `src/App.tsx`                                           | Merchant selection, shared header/footer, route tree and route focus                  |
| `src/shop.tsx`                                          | Merchant and session context, CSRF-bearing mutations, private-page entry              |
| `src/api.ts`                                            | JSON transport, typed API errors and safe user-facing error text                      |
| `src/types.ts`                                          | Actual backend DTO contracts; prices are integer minor units                          |
| `src/components.tsx`                                    | Reused product cards, accessible placeholders, price, variants, quantity and feedback |
| `src/pages/Catalogue.tsx`                               | Home, catalogue filters/pagination and product details                                |
| `src/pages/Account.tsx`                                 | Registration, login, profile and deletion forms                                       |
| `src/pages/Commerce.tsx`                                | Server-backed cart and simulated checkout with persisted retry identity               |
| `src/pages/Orders.tsx`                                  | Own-order history, immutable purchase details and read-only tracking                  |
| `src/styles.css`                                        | Shared styles and merchant themes, responsive layouts, focus and reduced motion       |
| `src/test/storefront.test.tsx`                          | Fifteen component and page behavior tests with an isolated network fixture            |
| `vite.config.ts`                                        | React build, development API proxy and Vitest setup                                   |
| `eslint.config.js`, `tsconfig.json`, `.prettierrc.json` | Lint, strict typing and formatting                                                    |
| `package.json`, `package-lock.json`                     | Exact dependency versions and resolved integrity hashes                               |

PostgreSQL → API product object → `CataloguePage` state → `ProductGrid` props → `ProductCard` → visible name and `PriceDisplay` is the catalogue data flow. React does not contain the approved catalogue prices or stock.

Mutation requests include the current CSRF token in `X-CSRF-Token`. The opaque authentication cookie is HttpOnly; this UI does not store it in browser storage. A saved checkout contains only the operation key, cart version and simulation outcome. It survives page reloads in `sessionStorage`, is scoped to the customer and merchant, and is removed after a definitive result. An uncertain response is retried with the same request and key. Unreadable saved state blocks a new checkout while the customer checks order history.

No product photograph is selected by filename guessing. The API supplies the eligible image URL or `null`. A null URL produces a neutral, accessible placeholder; its box icon does not purport to show the product. The ten new photographs' visual acceptance does not substitute for a rights review.

## Verify

```powershell
npm.cmd run typecheck
npm.cmd run lint
npm.cmd run format:check
npm.cmd test
npm.cmd run build
npm.cmd audit --json
```

The implementation pass observed 15/15 UI tests passing, successful strict type checking, successful ESLint 10, a successful Vite build, and zero npm audit findings on November 19, 2026. See `GUARD_AUDIT.md` for the command evidence and limitations. Unit tests replace only network transport and exercise rendered React behavior; they are not proof of PostgreSQL, browser layout, authentication cookies or checkout concurrency. The role-separated Milestone 1 QA package covers those separately.

## Sources

- [React Quick Start](https://react.dev/learn): components, props, rendering and state.
- [Vite guide](https://vite.dev/guide/) and [environment configuration](https://vite.dev/config/): development/build separation and config-time environment loading.
- [React Router documentation](https://reactrouter.com/): nested routes and navigation.
- [Testing Library principles](https://testing-library.com/docs/guiding-principles/): tests that use the interface as a customer does.
- [Vitest guide](https://vitest.dev/guide/): isolated component test runner.
- [Playwright documentation](https://playwright.dev/docs/intro): independent browser journeys.

These are original project components. No retail application code was copied from a research repository or book. The separately maintained resource-first lessons connect these files to the owner's selected books and courses; exercises remain for the owner to complete.
