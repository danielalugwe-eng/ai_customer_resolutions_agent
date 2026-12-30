# Security notes

Last checked: 29 December 2026. This is a practice shop with invented people and simulated payments. It has never been hosted, and these checks do not replace a professional penetration test.

## Summary

No critical or high problem is open. The checks were code reading, automated tests, small attack attempts against a running copy, and scans of the installed packages. Test results are in [TEST_RESULTS.md](TEST_RESULTS.md).

## How the main risks are handled

| Risk | Protection | Where |
|---|---|---|
| One shop sees another shop's data | Every query is limited to one shop. PostgreSQL row rules limit it a second time on 25 of 27 tables. The server refuses to start with a database account that can skip those rules | `backend/retail/`, `backend/migrations/` |
| A customer reads another customer's orders or chats | Each request checks the shop and the owner. Another person's record gives "not found" | `orders.py`, `support.py` |
| A customer acts as staff | Staff have separate sign-in, cookies and sessions. Nobody can register as staff on the website | `auth.py`, `staff_access.py` |
| One person pays out money alone | A refund needs three different people. The code and the database both check this | `refund_flow.py`, migration 0011 |
| A refund is paid twice or is too large | The order is locked, the total is capped, and each payment has a key that works once | `refund_flow.py` |
| The assistant promises or moves money | It has no tools. It returns one label from a fixed list, and the program does the rest. It has no route to refunds | `agents.py`, `model_providers.py` |
| A message tries to give the assistant orders | Known phrases go to a person and are not sent to a model. Other phrases can reach the model, but it can only return a label, so nothing is shown or changed that the customer may not see or do | `agents.py` |
| The AI model fails or answers nonsense | The answer is refused and a person takes over | `model_providers.py` |
| Stolen passwords | Argon2id hashes, and 20 tries in five minutes | `auth.py` |
| Forged requests from another website | A signed token, an exact origin check and cookies that other websites cannot send with a change (`SameSite`) | `auth.py` |
| Unsafe text on a page | React escapes it. No page inserts raw HTML | `frontend/src/` |

The two tables without row rules are `merchants`, which holds the public shop names, and `source_records`, which the server's account cannot read.

## Packages and secrets

- `npm audit`: no known vulnerabilities on 29 December 2026.
- The 45 Python packages were compared with the public OSV vulnerability list on 29 December 2026: no known vulnerabilities.
- The files and their history were searched for passwords and keys. Only invented test values were found.

## Known limits

| Limit | Effect |
|---|---|
| The time limit for the optional local AI model applies to each network read, not to the whole answer | A very slow model on the same computer could keep one chat waiting. It is off by default |
| Without an AI model, the chat recognises set phrases | It can miss a complaint in other words. It then explains how to reach a person |
| The old-data clean-up has no schedule | It runs only when someone starts the command |
| The automatic checks on GitHub use SQLite | Row rules and database locks are tested only on a developer's computer with PostgreSQL |
| Hosting, encrypted connections, backups on a server and monitoring do not exist | The project is not ready for real customers |
