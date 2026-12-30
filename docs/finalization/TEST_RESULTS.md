# Test results

Run on 30 December 2026 on one Windows 11 computer, on the code of this release. The PostgreSQL run is one day older: see [below](#postgresql). All data is invented. The commands are in the [testing guide, section 7](../TESTING_GUIDELINES.md#7-automated-tests).

## Summary

| Area | Result |
|---|---|
| Server tests, on SQLite | **1,115 passed, 0 failed**, 27 skipped, 1 known limit (`xfailed`) |
| Engineering and security tests, on SQLite | **293 passed, 0 failed**, 77 skipped |
| Website tests | **291 of 291 passed**, in 25 files |
| Browser: every page at three widths | 70 of 70 checks passed |
| Browser: slideshow by mouse and keyboard | 20 of 20 checks passed |
| Browser: staff desk, from customer request to paid refund | 31 of 31 checks passed |
| Browser: a refund by three people, with the keyboard and on a phone-size screen | 11 of 11 checks passed |
| Browser: [the manual checklist](COMPLETE_TESTING_CHECKLIST.md), filmed by the [review agent](../../platform_review/README.md) | 33 of 33 items passed |
| Types and code style, server and website | No errors |
| Known weaknesses in packages | None found |
| PostgreSQL 17, on 29 December, before the last changes | **133 of 133 passed** |
| AI and chat behaviour | See [evaluation results](EVALUATION_RESULTS.md) |

"Skipped" tests need PostgreSQL or a file kept outside the repository. `qa/session_008` also runs some of the engineering tests, so the first two rows overlap a little.

## Server tests by group

| Group | Covers | Passed | Skipped |
|---|---|---|---|
| `qa/session_009` | API, attacks on the chat, AI model failures, wording of replies | 523 | 0 |
| `qa/session_005`, `qa/session_006` | Practice shop, sign-in | 38 | 0 |
| `qa/session_008` | Whole conversations, policy answers | 60 | 11 |
| `qa/session_010`, `qa/session_012` | Database set-up safety, shop separation, taking over a chat, local AI model | 127 | 16 |
| `qa/session_013` to `qa/session_019` | Refund demands, repeated AI checks, many shoppers, manager role, refunds | 122 | 0 |
| `qa/session_021` to `qa/session_023`, `qa/session_025` | Refunds by three people, catalogue, dates, kind and honest replies | 99 | 0 |
| `qa/session_024` | Cancel, return and refund of one item, managers | 146 | 0 |

## What the tests prove for the main risks

| Risk | Evidence |
|---|---|
| One shop or customer sees another's data | Tests in `qa/session_009` and `qa/engineering`; checklist items D5, H1 and H2 |
| Money moves without approval | `qa/session_021` and `qa/session_024`; checklist items F2 to F4 |
| The chat promises or denies a refund wrongly | `qa/session_025/test_support_tone.py`; checklist items D2 to D4 |
| The AI model fails | 20 broken or wrong answers in the [evaluation](EVALUATION_RESULTS.md#4-when-the-model-fails) |
| Repeated or simultaneous requests | Repeats on SQLite. Simultaneous locks on PostgreSQL, see below |

## PostgreSQL

**133 of 133 passed, 0 skipped, on 29 December 2026.** The tests cover row-level security between shops, database locks, the three-person refund, cancel and return, and the release steps. They ran on a temporary database server, which was then stopped. No other database was touched.

An earlier try on the same day stopped at the 15-minute time limit without a result, because the computer was running other heavy tests. The full pass is a second run with no other tests running.

This run was not repeated for the last changes. After it, the front pages, the wording of pages, chat replies and messages, and the way the Manager page reads product names changed. The database structure, its rules and the refund logic did not. These changes passed all tests on SQLite.

## One failure during testing

The website test "shows the picture and name at once" failed once with a time-out while the computer was overloaded. It passed alone, and in the complete run above.

## Not tested

- Real customers, hosting, real payments or real email.
- A real screen reader, real phones, Safari or Firefox. The browser checks use Microsoft Edge.
- Many users at the same time.
- The [held-out evaluation](EVALUATION_RESULTS.md), which is pending.
- One engineering file, `test_engineering_features_integration.py`, needs the PostgreSQL test program and is left out of the numbers above.
- Older tests: 13 files kept outside this repository, and the tests in `qa/milestone_1`, `qa/hybrid_ai_2026_11_24` and `qa/image_policy_finalization_2026_11_22`, were not run for this release.
