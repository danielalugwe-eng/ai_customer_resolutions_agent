# Return rules worksheet, 23 December 2026

Plain-English worksheet for the nine return and refund rules (C01 to C09). It turns the owner's decisions into one table, and sets out the open questions as three options each, with one recommendation.

**Nothing here is active.** These are words for the owner to read and decide. No shop policy is published, no rule is switched on, and no system setting changed.

## Words used in this worksheet (each explained once)

- **Policy draft**: the full written return rule book for one shop. Two drafts exist, one for Juniper and one for Harbor.
- **Hash**: a fingerprint of a file. If the file changes by even one letter, the fingerprint changes. We use it to prove a draft is the same document that was reviewed.
- **Inactive / unpublished**: the rule exists on paper but the shop does not use it and customers cannot see it.
- **Decided**: the owner has given a clear answer in their own words.
- **Open**: the owner has not yet given a clear answer, or has said yes in principle but left out exact details.
- **Delivery day**: the day the parcel arrived, as recorded by the shop.
- **Chicago clock**: both shops use Chicago time, including summer time, so "midnight" means midnight in Chicago.
- **Effective date**: the exact moment a rule starts to apply. Written as a UTC timestamp (UTC is the world standard clock, with no summer time), for example `2027-02-01T06:00:00Z`.
- **Named worker**: a specific person, by name, given a specific job in the system. Not a shared login.
- **Separation of duties**: two different people must each do their part, so no one person can approve and pay out alone.
- **Reopening**: a customer asks again about a case that was already closed.
- **Grandfathering**: letting orders placed before a start date keep the old rules.

## 1. The nine rules at a glance

| Code | Subject | Status | Owner's words (23 Dec 2026 unless stated) | Plain meaning |
|---|---|---|---|---|
| C01 | How long a customer has to ask for a return, and when that time ends | **Decided** | "30 days" and "end of the day, same rule for both shops", "Shops clock Chicago" | A customer has 30 days after the delivery day to ask for a return. The window closes at midnight Chicago time on the 30th day. Example from the owner: delivered 1 March at 10:00, last day 31 March until midnight. Drafts still need new wording and new fingerprints before any publication. |
| C02 | What condition returned goods must be in | **Decided** | "yes agree, no special list, both shops" | A customer may try things on or test them, but may not use them. There is no list of items that can never come back. Goods that were broken or wrong do not have to look new. |
| C03 | Fees on a return | **Decided** | "no fee, both shops" | No restocking fee and no handling fee for an approved return. |
| C04 | Who pays to send the goods back, and by when | **Decided** | "If it's our mistake, it should cost us. If it's her mistake, it should cost her or the customer."; "7 days both"; "yes a person looks first" | If the shop made the mistake, the shop pays for the return postage. Otherwise the customer pays. The customer has 7 days after the shop says yes to post the goods, ending at midnight Chicago time. If a parcel is late after a shop mistake, a person looks at it before anyone is refused. |
| C05 | How much money comes back | **Decided** | Same answer for both shops (change of mind: price paid for the goods, not the delivery cost; shop mistake: both) | Change of mind: the customer gets back the price paid for the returned goods, not the delivery charge. Shop mistake: the customer gets back the goods price and the delivery charge. After a discount, the amount actually paid. For part of an order, only that part. If the delivery charge cannot be split fairly, a person decides. |
| C06 | How the money is sent back | **Decided** | "Yes", to four points for both shops | Money goes back the same way it was paid. Nobody is forced to take store credit. If the original way does not work, an authorised person decides. The shop makes no promise about how many days it takes. |
| C07 | Who may approve and pay out refunds | **Decided in principle. Three details open.** | "Yes" (answer to two different people, named workers only) | Only named workers may act. Each refund needs two different people: the first checks the evidence and says yes; a second, different person then makes the payment. The second person acts only after the first has said yes. The AI never decides or approves anything. The rule is built into the system, not left to judgement. **Open:** the exact job names, any money limits, and how long a yes stays valid (see section 2). |
| C08 | When each shop's rules start to apply | **Open** | Not decided | Not yet set. The owner must give a start moment for each shop, and say whether either shop's rules have an end date and what happens to orders placed before the start. |
| C09 | How a customer reaches a real person, and whether a closed case can be reopened | **Open** | Not decided | Not yet set. The owner must name the real contact route and the responsible roles, and say whether closed cases can be reopened and on what terms. |

**Counts:** 6 decided outright (C01, C02, C03, C04, C05, C06). 1 decided in principle with 3 details still open (C07). 2 fully open (C08, C09).

**Important gap, shown here because it matters for C01 and C04:** the November 22 drafts use a different end-of-window rule (same clock time in UTC, with no extra day). The owner's answer replaces that. Both drafts need new wording and new fingerprints before any publication. Nothing in this worksheet changes the drafts.

## 2. The open items, with options

Each item gives three plain options, then one recommendation and why.

### 2.1 C07: job names (exact role names)

The owner has agreed on two different people per refund. Still needed: what the two jobs are called in the system.

- **Option A: two named jobs, "Refund checker" and "Refund payer".** Each person is assigned one job by name. A person holding one job cannot do the other for the same refund.
- **Option B: one general "refund staff" job.** Any two named staff on the list act as checker and payer for each refund. Simpler to set up, but the system has less to tell the two roles apart.
- **Option C: manager checks, finance pays.** The shop manager is the only checker and a finance person is the only payer. Clear for a small shop, but if one person leaves, nobody can act until the job is reassigned.

**Recommendation: Option A.** The two jobs are named, separate, and easy to audit. The owner can also add or remove a named person without changing the rule. Each job must be given to a real named person, never to a shared login.

### 2.2 C07: money limits

The owner has not said whether large refunds need extra sign-off.

- **Option A: no money limit.** Every refund, large or small, needs the same two different people.
- **Option B: a second tier above a set amount.** Refunds below the owner's chosen amount need the two named jobs. Refunds above it also need a named senior person's yes. The owner picks the amount; no number has been suggested here.
- **Option C: a hard limit.** Refunds above a set amount are refused by the system and passed to the owner by hand.

**Recommendation: Option B, once the owner gives the amount.** Two people already protect every refund. A senior check on large sums adds protection where the risk is highest, without slowing small refunds. Option C would stop the business on large but legitimate cases. Until the owner gives an amount, Option A is the safe default.

### 2.3 C07: how long a yes lasts

The owner has not said how long a checker's yes can wait before the payer uses it.

- **Option A: 24 hours.** Simple and easy to remember, but a yes given on Monday evening could still be used on Tuesday morning.
- **Option B: until midnight Chicago time on the day of the yes.** Matches the midnight rule the owner already chose for C01 and C04.
- **Option C: 7 days.** Matches the customer's posting time, but leaves a yes open for a long time.

**Recommendation: Option B.** It uses the same "midnight Chicago" rule the owner already accepted, so staff learn one rule. A yes given on one day cannot quietly be used on a later day, which lowers the risk of a stale approval being paid out.

### 2.4 C08: when each shop's rules start (effective dates)

- **Option A: start both shops on the day the owner signs.** Fast, but the system cannot yet tell which rule applied when an older order was placed, so old orders could be judged by the wrong rule.
- **Option B: one future start moment, the same for both shops.** The owner picks a UTC timestamp, for example `2027-02-01T06:00:00Z`. Gives time for the technical checks. Orders placed before that moment get a person's review, not an automatic answer.
- **Option C: different start moments per shop.** Each shop starts when it is ready. More flexible, but two rules must be tracked and explained to customers.

**Recommendation: Option B, with no scheduled end date for either shop.** A single shared start keeps the two shops consistent, as the owner asked for "the same rule for both shops". Orders placed before the start should be checked by a person, because orders do not yet store which rule version applied when they were placed. No end date is needed, since a later change can be made by a new approved version.

### 2.5 C09: the real human contact route

Customers must be able to reach a real person, but the system does not yet alert anyone when a case is raised.

- **Option A: a named shop email inbox, read by named staff.** Simple and low cost. Staff read it by hand; the system does not alert them.
- **Option B: the staff desk already built into the project.** Uses the existing case screen, which staff open to take over a chat. Staff must open it; it does not send an alert yet.
- **Option C: a phone line with set opening hours.** Familiar for customers, but needs staff on the phone and a cost.

**Recommendation: Option A now, with Option B as the record.** A named inbox is cheap, clear to customers, and works today. Each case should still be recorded in the staff desk so there is one history. No response time should be promised to customers until the owner sets one, because the system cannot yet guarantee one.

### 2.6 C09: reopening terms

- **Option A: no limit on reopening.** A closed case can always be reopened. Simple, but a case could stay open indefinitely.
- **Option B: a set number of reopenings.** For example, up to two. Clear to staff, but the number is arbitrary unless the owner has a reason for it.
- **Option C: reopening allowed only within the same 30-day return window.** Ties reopening to the return period the owner already set in C01.

**Recommendation: Option C.** It uses a time limit the owner has already decided, so no new number is needed. It ends at the same midnight Chicago moment as the return window. The drafts already say there is no numerical cap, and a time limit is a clearer commercial rule than a technical throttle.

## 3. Status note

- **Nothing is activated.** Neither draft is published, neither shop uses these rules, and no system setting, database row or customer message has changed.
- **Draft fingerprints are unchanged.** Checked on 23 December 2026 with `sha256sum`:
  - `docs/policies/JUNIPER_POLICY_V1_0_PENDING_OWNER_APPROVAL_2026-11-22.md`: `4246db4c8ab1b5bce30f0c2a66bba85cad21e532acc52da337aafb2c1ff6bd8d` (matches the November 22 package).
  - `docs/policies/HARBOR_POLICY_V1_0_PENDING_OWNER_APPROVAL_2026-11-22.md`: `cb80a46b45b4e8211dc0e678efd44ab7d688c98e0fb9e205c335733fb87002de` (matches the November 22 package).
- **Still to do before publication (not done here):** write new wording for C01 (Chicago midnight, not UTC), C04 (7 days, Chicago midnight), C05 and C07 into the drafts; then record new fingerprints. Only the owner can approve the final text.
- **No approval is given by this worksheet.** It records the owner's answers and sets out the open questions. It is not an approval, a sign-off or a publication decision.

## 4. Sources

- `docs/product/OWNER_DECISIONS_2026-12-23.md` (owner's decided answers)
- `docs/policies/COMMERCIAL_POLICY_APPROVAL_PACKAGE_2026-11-22.md` (choices C01 to C09 and the November 22 proposals)
