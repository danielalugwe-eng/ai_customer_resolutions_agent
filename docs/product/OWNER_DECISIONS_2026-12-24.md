# Owner decisions, 24 December 2026

The newest answer about the limit is the last section: "leave it", so 1,000 dollars for both numbers. Earlier sections are kept as history.

## Owner decision: ceiling (2026-12-24)

- The ceiling is **1,000 dollars**. This is confirmed.
- Open: the default limit must sit **below** the ceiling so that a Manager can raise it. The owner has not yet chosen the default. It is not 1,000 any more.

## Owner decision: ceiling and default (2026-12-24, latest answer)

- **Ceiling: 5,000 dollars** (500000 minor units). This replaces the earlier 1,000 choice.
- **Default limit: 500 dollars** (50000 minor units).
- A Manager can raise the limit up to the ceiling, with a second Manager's yes.

## Owner decision: ceiling (2026-12-24, latest answer)

- **Ceiling: 10,000 dollars** (1000000 minor units). This replaces the 5,000 choice.
- **Default limit: 500 dollars** (50000 minor units), unchanged.
- A Manager can raise the limit to any amount up to the ceiling, with a second Manager's yes.

## Owner decision: ceiling left as it is (2026-12-24)

- "Leave it": the ceiling stays at **1,000 dollars** in the code for now. The default limit stays at 1,000, so a Manager cannot raise the limit until the owner changes one of the two numbers. This is recorded as an open conflict in `BUILD_REFUND_LIMIT_PHASE1.md`.
- Earlier answers of $5,000 and $10,000 are not applied. The owner may revisit this later.

## Owner decisions: route list, old checklists, refunds above the limit (2026-12-24)

Owner's words: "yes to all, two Managers above $1,000".

- The two limit routes (`POST /staff/limits/changes` and `POST /staff/limits/proposals/{proposal_id}/approve`) may be added to the allowed list of the route guard in `qa/session_009/test_security_guardrails.py`. This covers these two routes only. Later refund routes need their own yes.
- The PostgreSQL runner's source list and the DB01 revision pin may be updated for migrations 0010 and 0011 and the new modules. This is not a yes to run either one on a database.
- A refund above the limit needs a yes from **two different Managers** before it can be paid. At or below the limit, one Manager's yes is enough. The payer is a different person from the Managers who checked.
- Owner's words, same day: "an form of refund goes through the manager". Read as: **every kind of refund, whatever its amount or reason, needs a Manager's yes.** There is no path around the Manager.

## Owner decisions: three refund confirmations (2026-12-24)

Owner's words: "yes to your suggestions". The suggestions were:

- The person who asks for a refund **may not pay it**. Someone else must.
- A Manager's yes **still counts** if that Manager later loses the role.
- Switching a Manager's account off **removes the Manager role**. Switching it on again does not give it back; the owner must grant it again.

## Owner decision: a lower limit and waiting refunds (2026-12-24)

Question: should a lower limit count straight away for refunds that are still waiting? Owner: "Yes".

- A refund still waiting for its **first** yes follows the limit in force when a Manager checks it, if that limit is lower than the one at the time of asking.
- Raising the limit never makes a waiting refund easier.
- A refund that already has every yes it needed keeps them.

## Owner request: new interface and React features (2026-12-24)

Owner's words: "refresh our latest 2026 UI features and React features we can use for our system. If there are repos for that on GitHub, clone them and implement. If there are techniques, implement them where necessary." Later: "Including animations ui".

- Read as a yes to build these screen changes in this session (Session 020). Not a yes to install packages, commit or push.
- **Session 020 accepted** by the owner the same day. Owner's words: "Accepted. Give an independent review to test". Read as: the screens are accepted, and an independent reviewer tests them, including the last repairs. Not a yes to commit or push.

## Owner decision: no refund limit (2026-12-24)

Owner's words: "remove the limit and the second-Manager rule".

- There is no refund limit. The $1,000 default, the highest allowed limit, the limit-change and raise features, and the second-Manager rule are removed from the design.
- Every refund needs one Manager's yes with a note. A different active staff member pays. The person who asked cannot pay.
- Refunds on one order still cannot add up to more than the customer paid.
- Still to build, as the next step: the return-window check (within 30 days of delivery, midnight Chicago time) and the reason check (change of mind or our mistake).

## OpenAI for controlled testing

Owner's words: "Enable OpenAI as an optional model for controlled testing using GPT-6 Luna. Keep the local model as the default. Set the application spending limit to $1 per month, and keep each comparison test below $1. Never route every chat message to OpenAI automatically. Preserve all existing safety restrictions. Do not access or expose my API key; I'll add it to the private settings file myself. No live API calls until I confirm the key is configured." Later the same day: "the key is in the file.env file."

This replaces the earlier message that OpenAI is in charge of the live chat.

## Refund doors

The owner said yes to adding the staff refund routes to the route guard list. The routes do not exist yet, so the list changes together with them.
