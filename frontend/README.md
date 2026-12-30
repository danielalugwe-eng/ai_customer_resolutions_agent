# Website

React 19, TypeScript and Vite. Start with the [main README](../README.md).

| File in `src/` | What it does |
|---|---|
| `App.tsx` | Shop choice, header, footer and routes |
| `shop.tsx` | Shop and session state, private pages |
| `api.ts`, `types.ts` | Requests, typed errors and server data types |
| `components.tsx`, `icons.tsx`, `chat.tsx` | Shared parts, icons and the chat display |
| `pages/` | One file for each page or staff section |
| `test/` | Page tests with an invented network |

Prices, stock and rights are decided by the server; the website only shows them. The sign-in cookie cannot be read by scripts. Checks, from this folder:

```powershell
npm.cmd run typecheck
npm.cmd run lint
npm.cmd test -- --maxWorkers=2 --testTimeout=30000
npm.cmd run build
```
