# Product rules

The rules the shop follows, and where the code enforces them. Both shops use the same rules.

## Cancel one item

- Only while the order is still being processed.
- Not the last item on an order. The shop must cancel a whole order.
- Only when approved cancellation rules are in force, and only after the customer confirms.

Code: `backend/retail/item_cancellation.py`

## Return one item

- Within **30 days after delivery**. The last day counts until **midnight in Chicago**, for both shops. Example: delivered 1 March, last day 31 March.
- The customer can do it online when the price times the quantity is up to **$100**. For more, a person decides.
- Only when approved return rules are in force, with a short reason and a confirmation.

Code: `backend/retail/item_return.py`, and `return_dates` in `backend/retail/refund_flow.py`

## Refunds

- Three different people: one asks, a Manager checks and writes down the evidence, and another person pays.
- After a change of mind, the order must be delivered and the 30 days apply. When the shop made the mistake, there is no time limit.
- Orders placed before **23 December 2026**, when these rules started, are an exception. The program does not check delivery or the 30 days for them, and staff see that the order is older. The three people are still needed.
- The shop never promises the money before a Manager decides. The customer gets a message with the decision.
- A refund for one cancelled or returned item is exactly its price, and can be paid only once.
- Refunds on one order never add up to more than the customer paid.
- The support chat cannot ask for, approve or pay a refund. All payments are simulated.

Code: `backend/retail/refund_flow.py`

## Shop rules in the chat

- One Manager writes a rule and a different Manager approves it. Until then the chat says that no approved rule exists.
- Some limits, such as 30 days and $100, are fixed in the program. Changing the text does not change them.

Code: `backend/retail/policy_desk.py`

## Staff and cases

- Staff see only their own shop.
- Taking a case gives the right to read it and reply.
- When the assigned person's account is switched off, a colleague at the same shop can take over. A Manager can also take over from a colleague who is working. Every takeover is recorded.
- The assistant stays silent while a person has the chat.

Code: `backend/retail/support.py`, `backend/retail/staff_access.py`

## How long records are kept

| Record | Kept for |
|---|---|
| Support messages | 90 days |
| Shop messages to customers | 90 days |
| Requests for a person | 90 days after the last message in that chat |
| Records of how the assistant reached an answer | 30 days |
| Audit records | 365 days |

These limits work when the clean-up command runs. Hosting and a schedule for it do not exist yet.
