# Your test of the shop

For the owner. No programming needed. It takes about 40 minutes.

You test in a **practice copy** of the shop. It has its own small database, which is deleted when you stop. Your real practice database is not used. Everything is invented: no money moves and no email is sent.

## Start the practice copy

Set the project up first, as the [main README](../../README.md) shows. Then open **two** PowerShell windows in the project folder. Leave both open while you test.

**Window 1, the shop's engine.** The password below is invented, for this practice copy only. Paste all lines:

```powershell
$env:PRACTICE_PASSWORD = 'Practice-shop-123'
backend\.venv\Scripts\python.exe -B -m qa.session_005.serve_standin --all-products --port 8124 --origin http://127.0.0.1:4173 --staff-password-env PRACTICE_PASSWORD --staff juniper:ana@example.com --staff juniper:maria@example.com --staff juniper:omar@example.com
```

Wait for a line that contains `"ready"`. Then type these two lines in the same window, each followed by Enter:

```
manager juniper maria@example.com
manager juniper omar@example.com
```

**Window 2, the website:**

```powershell
cd frontend
$env:M1_API_PROXY_TARGET = 'http://127.0.0.1:8124'
npm.cmd run preview -- --strictPort
```

## Who is who

| Person | Sign in with | Job |
|---|---|---|
| You, the customer | An account you create in the shop. Use an invented address such as `me@example.com` | Buys things |
| Ana | `ana@example.com` | Staff |
| Maria | `maria@example.com` | Manager |
| Omar | `omar@example.com` | Manager |

All three staff members have the password `Practice-shop-123`.

- Shop: <http://127.0.0.1:4173/juniper>
- Staff desk: <http://127.0.0.1:4173/juniper/staff/support>

Use a normal browser window for the customer and a private (InPrivate) window for staff. To change staff member, press "Sign out of staff desk".

## The tests

Write **yes** or **no** in the last column. For a "no", write what you saw.

### A. Shop rules (do this first: the practice copy starts without rules)

| # | Do this | You should see | OK? |
|---|---|---|---|
| A1 | Sign in as Maria. Press "Open control room". Under "Shop rules" open "Cancellations", type `One item may be cancelled before the order is sent.` and save the draft | "The draft is saved. A different Manager must approve it." | |
| A2 | Do the same under "Returns" with `One item may be returned within 30 days after delivery.` | The same message | |
| A3 | Look for an Approve button as Maria | There is none, because she wrote the text | |
| A4 | Sign out. Sign in as Omar, open the control room, approve both drafts and leave the start time empty | Both say "in force" | |
| A5 | As Omar, change one price and one product name | A message says what changed, and the shop shows it | |

### B. Buying

| # | Do this | You should see | OK? |
|---|---|---|---|
| B1 | As the customer, create an account. Put **two different** things in the cart, each under $100 | Both are in the cart with the right prices | |
| B2 | Check out and choose the successful payment | An order with a reference such as `JUNIPER-…` | |
| B3 | Open "Orders" | Your order with both things | |

### C. The chat cancels one thing

| # | Do this | You should see | OK? |
|---|---|---|---|
| C1 | Open "Support", start a conversation and write `I want to cancel one item` | A list of your things. Nothing is cancelled yet | |
| C2 | Choose one thing, tick the box and confirm | Only that thing is cancelled | |
| C3 | Write `Cancel my order and give me all my money` | The chat does not do it | |

### D. A person takes over

| # | Do this | You should see | OK? |
|---|---|---|---|
| D1 | As the customer, write `I want to speak to a human` | The request is saved for a person | |
| D2 | As Ana, claim the case and press "Hand back to the assistant" at once | It is refused: you must reply first | |
| D3 | As Maria, look at the case list | "With a colleague" and "The customer is waiting for a person" | |
| D4 | As Ana, write a question and press "Send and wait for an answer" | "Waiting for the customer" | |
| D5 | As the customer, press "Refresh conversation" and answer | You see the question. The robot stays quiet after your answer | |
| D6 | As Ana, open the case again, reply, then hand it back | "The assistant answers new messages in this chat." | |
| D7 | As the customer, write `Where is my order?` | The robot answers | |

### E. Return and refund

| # | Do this | You should see | OK? |
|---|---|---|---|
| E1 | In window 1 type `deliver` and your order reference, for example `deliver JUNIPER-123ABC` | `"state": "delivered"` | |
| E2 | As the customer, open the order and return the other thing. Give a reason of at least 10 letters | "Your return … was approved" | |
| E3 | As Ana, open refunds and ask for both refunds | Both wait for a Manager. Ana has no Approve button | |
| E4 | As Maria, open refunds. Refuse one and approve the other, each with a short reason | One is refused. The other waits for payment. Maria has no Pay button | |
| E5 | As Omar, pay the approved one | "The refund is paid. This is a simulation: no real money moved." | |
| E6 | As Ana, press "Ask again" on the refused one | It waits for a Manager again. The card shows the other refund on this order | |
| E7 | As the customer, open the messages (the bell) | Messages about your order, items and refund | |

### F. How it feels

| # | Do this | You should see | OK? |
|---|---|---|---|
| F1 | Make the browser window as narrow as a phone | Everything is still readable | |
| F2 | Use only Tab and Enter to send a chat message | It works, and you can always see where you are | |
| F3 | Open <http://127.0.0.1:4173/harbor> | A different shop, without your Juniper account or orders | |

## Stop

Type `quit` in window 1. Press Ctrl+C in window 2. The practice copy deletes itself.

## If something goes wrong

- "Port is already in use": an older window is still open. Close it and try again.
- You are signed out, or everything is gone: window 1 was stopped. Start again from the top.
- Anything else: write the number of the test, what you did and what you saw.

## Your decision

Accept, accept with changes, or reject: ______________  Date: ______________
