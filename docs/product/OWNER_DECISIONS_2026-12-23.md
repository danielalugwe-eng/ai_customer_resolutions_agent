# Owner decisions, December 23, 2026

Recorded from the owner's messages in the session of 2026-12-23. The questions were explained in simple words first.

| Subject | Owner's words | Decision |
|---|---|---|
| Session 014: shops stay apart, staff takeover, one PostgreSQL run | "yes happy with both jobs" | **Accepted**, within the limits in `SESSION_015/INDEPENDENT_REVIEW.md` |
| Session 015: local AI waits up to 60 seconds and stays loaded for 300 | "yes happy with both jobs" | **Accepted.** The owner was told that nobody has rechecked the fixes for the reviewer's three conditions |
| Local AI waiting line (`model_queue_size`) | "ok" | Two places instead of three |
| Staff typing and online dots | "1 no" | Declined |
| Model copy on `E:` | "Remove old one on E" | Deleted, after the copy on `C:` was verified |
| Return period, change of mind | "30 days" | **30 days** after delivery to ask for a return |
| When the 30 days end | "end of the day, same rule for both shops" | At the **end of the 30th day after the delivery day**, in both shops. Example given to the owner: delivered 1 March at 10:00, last day 31 March until midnight |
| Whose midnight | "Shops clock Chicago" | Midnight in **Chicago** (`America/Chicago`, including summer time), for both shops |
| C02: condition of returned goods, change of mind | "yes agree, no special list, both shops" | **Trying is fine, using is not**: the recommended C02 conditions, shown to the owner as a table per category. **No list of things that can never come back.** Broken or wrong goods do not have to look new |
| C03: fees | "no fee, both shops" | **No restocking or handling fee** for an approved return |
| C04: who pays for return transport (asked for both shops) | "If it's our mistake, it should cost us. If it's her mistake, it should cost her or the customer." | **The shop pays when the shop made the mistake; the customer pays otherwise**, including a change of mind, as explained in the question |
| C04: days to post the goods | "7 days both" | **7 days** after the shop says yes to the return, in both shops. This replaces the package's proposal of no fixed deadline |
| C04: late parcel after a shop mistake | "yes a person looks first, agree with the table, both shops" | **A person looks first** before anyone is refused for being late |
| C05: how much comes back | the same answer | **Change of mind: the price paid for the returned goods, not the original delivery cost. Shop mistake: both.** After a discount, the amount really paid. For part of an order, only that part; a person decides when the delivery cost cannot be split |
| C06: how the money goes back | "Yes", to four points for both shops | **the same way it was paid.** Nobody is forced to take store credit. If the original way does not work, an authorised person decides. No promise about the number of days |
| C07: who may approve and pay out money back | "Yes" (answer to two different people, named workers only) | **Only named workers may act.** Two different people per refund. The first checks the evidence and says yes. The second, a different person, then makes the payment. The second person acts only after the first has said yes. The AI never decides or approves anything. The rule is fixed in the system, not left to judgement |

## Shop policies: what is still open

The policies stay **inactive and unpublished**. The answers so far settle the length of the return period (P02) and that it ends at the end of a day in Chicago (C01).

- C01: decided. The delivery day is also read on the Chicago clock. The end-of-day choice replaces the package's proposal (same clock time in UTC), so both drafts and the boundary example need new wording, and new hashes, before publication.
- C02 and C03: decided as recommended.
- C04: decided. The owner was told that the 7 days would end at midnight in Chicago, like C01, unless they said no. They did not object.
- C05: decided as recommended, with the shop paying the original delivery cost back after its own mistake.
- C06: decided as recommended.
- C07: decided in principle. Still open: the exact names of the roles, any amount limits, and how long a yes stays valid.
- C08 and C09: not decided.

The approval package and both drafts were not edited, so their recorded hashes stay valid.

## Session 019 answers (owner: "Yes, the five answers", 2026-12-23)

| Item | Owner's answer | Recorded as |
|---|---|---|
| 1. Session 010 | Yes to my suggestion | Accepted with three conditions: (a) save the database test output; (b) save the tidiness check output; (c) correct the held-file wording in the record |
| 2. Session 012 | Yes to my suggestion | Sent back. The record must match the evidence; code is not to be changed. Saved checks to be re-run |
| 3. Return rules | Yes to my suggestions | Recorded: one start date for both shops, with old orders reviewed by a person; customers reach a person by a shop inbox; reopening only within 30 days of delivery. **Still open:** the amount above which a second senior person must also say yes; the start date itself; the job names; how long a yes lasts |
| 4. Hosting trial | Yes to my suggestion | Half-day trial approved on Render with Neon, nothing bought. Before any sign-up that asks for a card or starts a paid plan, I must ask first |
| 5. Phone and screen-reader test | Yes to my suggestion | Test to be arranged within a week. **Still open:** who the tester is, and the date |

Done 2026-12-23 (after the five answers): Session 012 counts and wrong quote corrected, its checks re-run and saved in `SESSION_012/evidence/run_session_012.txt` (48 passed, 7 skipped). Session 010 record clarified; its database result cannot be re-run without a new run id and the owner's yes, so its saved files are described as they are. Both still wait for the owner's acceptance.

## Owner answers, after the records were corrected (2026-12-23)

| Item | Owner's words | Recorded as |
|---|---|---|
| Session 010 | "accept" | **Accepted**, with the corrected records (conditions met as far as possible; the database run cannot be repeated without a new run id and a yes) |
| Session 012 | "accept" | **Accepted**, with the corrected record and the re-run output in `SESSION_012/evidence/run_session_012.txt` |
| Second senior person: amount | "the senior person can set this amount" | The amount is **not fixed in the rules**. A senior person sets it. Not yet written down by the owner |
| Start date of the new rules | "start date is jan 1, 2" | **1 January, year to be confirmed** (the words read "Jan 1, 2"; most likely 1 January 2027). Orders placed before it get a person's review |
| Orders before the start date | "an agent and review to check" | An agent may check the order, and **a person reviews and decides**. The AI never approves or refuses a refund |

## Owner answers on the limit and the agents (2026-12-23)

| Item | Owner's words | Recorded as |
|---|---|---|
| Start date | "1, 2026 from today" | **Not yet clear.** Read as 1 January 2026, which is in the past, or as a start counted from today. Owner to confirm the exact date |
| Limit | "the ai should put 1000 but senior has right and a feature to increase limit" | **Default limit 1000** (currency to confirm). Refunds above it need a senior person's decision. A senior person can raise the limit through a feature. **The AI only shows the limit; it never sets it, approves or refuses a refund** |
| Agents | "setup agents for that" | Planning agents set up for the limit feature and for the checking of older orders. **Planning and design only.** No code is changed until the owner gives a separate yes to build |

## Owner answers on currency, roles and evidence (2026-12-23)

| Item | Owner's words | Recorded as |
|---|---|---|
| Currency | "$" | Limit is **1000 US dollars** |
| Senior person and staff | "Manager and staff" | The senior person is the **Manager**. A refund takes two different people: a **Manager** and a **staff** member. Which one checks and which one pays is **not yet stated** |
| Evidence | "Evidence with record proof" | Every decision must be backed by evidence saved as a record that can be shown later |

**Still open:** the start date (year and time); whether raising the limit needs a second manager's yes; how long a yes stays valid; what counts as an older order; the exact job names beyond "Manager" and "staff".

## Owner answers on dates, limit raises and older orders (2026-12-23)

| Item | Owner's words | Recorded as |
|---|---|---|
| Start date | "12/23/2026" | Start date **23 December 2026** (today). **This differs from the earlier "1 January" answer; owner to confirm.** Time not given: midnight Chicago time assumed |
| Raising the limit | "Yes" | A **second manager's yes** is needed to raise the limit |
| How long a yes stays valid | "no limit" | Read as **a yes does not expire**. Owner to confirm, since "no limit" could also mean the amount |
| Older orders | "do recommended" | An older order is one **placed** before the start date, by the Chicago date of purchase. An order placed before the start and delivered after it **keeps the rules from the day it was bought**, and a person reviews it. Nothing is decided by the AI |

## Confirmed (2026-12-23, owner: "Yes to all")

- Start date of the new return rules: **23 December 2026**, midnight Chicago time (the start is today).
- A manager's yes **does not expire**.
- Older orders: placed before 23 December 2026 (Chicago date).

Not yet decided: which of the two people checks and which one pays; the exact job names beyond "Manager" and "staff"; any building work, which needs a separate yes.

## Confirmed (2026-12-23, owner: "Manager check staff pays")

- A refund is checked by a **Manager** and paid by a **staff** member. They must be two different people.

## Owner answers on the refund-limit build (2026-12-24)

| Item | Owner's words | Recorded as |
|---|---|---|
| Ceiling | "100,000" | Owner-set maximum limit is **100,000** (dollars, as the limit is in USD). Replaces the builder's 20,000,000 |
| Making a Manager | "A command on our system that gives Manager capabilities" | A **command-line tool that only the owner runs** grants or removes the Manager capability. Not a screen. Not built yet |
| Safety checks that flag the new limit routes | Asked for an explanation | Not decided yet (see the explanation given in chat) |

## Owner correction: ceiling (2026-12-24)

The ceiling is **1,000 dollars** (100000 minor units), not 100,000. The default limit stays 1,000, so it sits at the ceiling. A limit above the ceiling is refused. This replaces the earlier "100,000" answer.
