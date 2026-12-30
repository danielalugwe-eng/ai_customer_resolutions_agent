# Platform review

A review agent that goes through the whole platform in order, tests it in a real browser, and records what it sees. Use this folder to see the platform working without installing anything, or to repeat the review yourself.

| Open this | What it is |
|---|---|
| [videos/full_review.webm](videos/full_review.webm) | The whole review in one film |
| [test_evidence.pdf](test_evidence.pdf) | All pictures in one PDF, each with the test it belongs to |
| [CHECKLIST.md](CHECKLIST.md) | Every test in order, with its result, video and screenshots |
| [videos/](videos/) | One short film for each part |
| [screenshots/](screenshots/) | Proof for each test, and a picture of every section. Each has a cropped version of the important part and the whole page |
| [results.json](results.json) | Exactly what was checked and seen |

## The order

1. Accounts
2. Shopping and orders
3. Support chat
4. Prompt injection and unsafe requests
5. A person takes over
6. Cancel and refund
7. Manager
8. Shops stay separate
9. Server protection
10. When the AI model fails
11. Screen sizes and keyboard
12. Every section in pictures

## How to watch

- The picture zooms in to where something happens. An orange frame marks the control that is used next.
- The bar at the bottom shows the test, what is expected and who is signed in. It turns green when the test passes and red when it fails.
- Waiting and loading times are left out, so the films are faster than the real shop. They do not show its speed.

## Run it yourself

Do the [set-up](../docs/TESTING_GUIDELINES.md#2-set-up-once) once, including `npm.cmd run build`. You also need Microsoft Edge, and the small video encoder of Playwright:

```powershell
cd frontend
npx.cmd playwright install ffmpeg
cd ..
```

Then run this from the main folder. It replaces the files in this folder:

```powershell
node platform_review/review_platform.mjs
```

To review only some parts, name their letters from the checklist, for example `node platform_review/review_platform.mjs CD`. To save somewhere else, add a folder at the end.

The agent starts its own copy of the shop with a temporary database and stops it at the end. It ends with an error if a test fails.

## What this does not prove

- **No AI model answers in these films.** The chat follows its fixed rules. Results with a real model are in the [evaluation results](../docs/finalization/EVALUATION_RESULTS.md).
- Part 10 shows a saved test in which a pretend model gave bad answers on purpose.
- The database is SQLite. The PostgreSQL tests are separate: see the [test results](../docs/finalization/TEST_RESULTS.md).
- The only browser is Microsoft Edge. Phone and tablet views are windows of that size, not real devices.
- Everything is invented: people, orders, payments and emails.
