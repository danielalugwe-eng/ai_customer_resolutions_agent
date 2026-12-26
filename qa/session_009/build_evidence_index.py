"""Builds SESSION_009/EVIDENCE_INDEX.md from the saved result files."""

import json
import os

S = "E:/ai_customer_resolutions/docs/engineering-sessions/SESSION_009/"
E = S + "evidence/"


def load(path):
    return json.load(open(E + path, encoding="utf-8-sig"))


def c(value, size=260):
    value = " ".join(str(value).replace("|", "/").replace("<", "&lt;").split())
    return value if len(value) <= size else value[: size - 1] + "…"


def row(*cells):
    return "| " + " | ".join(str(x) for x in cells) + " |"


totals = {}


def add(name, result):
    totals.setdefault(name, [0, 0, 0])[{"PASS": 0, "FAIL": 1}.get(result, 2)] += 1


def good(check):
    return (
        check.get("outcome", "PASS" if check.get("ok") or check.get("pass") else "FAIL") == "PASS"
    )


site = load("final/frontend/results.json")
pics = os.listdir(E + "final/frontend")
body = [
    "## Website scenarios (Edge, final code)",
    "",
    f"Script: `qa/session_009/frontend_qa.mjs`. Folder: `final/frontend/`. Finished {site['finished_at']}.",
    "",
    "| ID | Objective | Starting point | Action | Expected | Checks passed | Result | Pictures | Automated test |",
    "|---|---|---|---|---|---|---|---|---|",
]
for s in site["scenarios"]:
    add("Website scenarios", s["outcome"])
    n = sum(x.startswith(s["id"] + "_") and x.endswith(".png") for x in pics)
    bad = "; ".join(c(x["what"]) for x in s["checks"] if not good(x))
    passed = sum(good(x) for x in s["checks"])
    body.append(
        row(
            s["id"],
            c(s["objective"]),
            c(s["preconditions"]),
            c(s["action"]),
            c(s["expected"]),
            f"{passed} of {len(s['checks'])}" + (f". Failed: {bad}" if bad else ""),
            f"**{s['outcome']}**",
            f"{n}: `{s['id']}_*.png`" if n else "none needed",
            c(s["automated_test"]),
        )
    )


def table(title, key, path, script, start, action, ident, what, shots=""):
    names = [x for x in os.listdir(E + (shots or os.path.dirname(path))) if x.endswith(".png")]
    body.extend(
        [
            "",
            f"## {title}",
            "",
            f"Script, which is also the automated test: `{script}`. Results: `{path}`. "
            f"Pictures: {len(names)} in `{shots or os.path.dirname(path)}/`.",
            "",
            f"- **Starting point:** {start}",
            f"- **Action:** {action}",
            "- **Expected result:** the sentence in the second column is true.",
            "",
            "| ID | Expected | What was seen | Result | Pictures |",
            "|---|---|---|---|---|",
        ]
    )
    for i, r in enumerate(load(path), 1):
        add(key, r["outcome"])
        name = str(r.get(ident) or i)
        mine = [x for x in names if x.startswith((name + "-", name + "_"))]
        if not r.get(ident):
            mine = [x for x in names if x.startswith(r[what].split(":")[0] + "_")]
        seen = r.get("detail") or "The check was true. The script saves no more text for it"
        body.append(
            row(
                name,
                c(r[what]),
                c(seen),
                f"**{r['outcome']}**",
                ", ".join(f"`{x}`" for x in sorted(mine)[:4]) or "none for this check",
            )
        )


table(
    "Security in the browser",
    "Security checks in the browser",
    "final/security/browser_results.json",
    "qa/session_009/security_browser.mjs",
    "two customers with orders, a Harbor customer, and staff accounts in both shops. All are invented.",
    "the customer types the message, or a person tries the sign-in, named in the second column.",
    "id",
    "what",
)
table(
    "The whole customer and staff journey, both shops",
    "Full journey",
    "final/acceptance/full_acceptance_results.json",
    "qa/session_008/full_acceptance.mjs",
    "an empty temporary shop. The script makes its own customers, orders and cases, in the order of the table.",
    "the normal clicks and typing of a customer or staff member for that step.",
    "id",
    "what",
    "final/acceptance/screenshots",
)
table(
    "Session 005 journey, repeated",
    "Session 005 journey",
    "final/journey/browser_results.json",
    "qa/session_005/browser_journey.mjs",
    "one customer with one order and two staff accounts. OA-07 is blocked because the product cannot set a "
    "delivery 45 days back. The full journey above covers it with a temporary database.",
    "the customer sends the message named in the second column, or staff do that step.",
    "id",
    "journey",
    "final/journey/screenshots",
)
table(
    "Two-minute privacy cover, repeated",
    "Privacy cover",
    "final/cover/cover_rehearsal_results.json",
    "qa/session_007/cover_rehearsal.mjs",
    "staff accounts with an open case and unsent text.",
    "the script stops the answers to the account check and waits in real time.",
    "id",
    "check",
)
table(
    "Server restart, repeated",
    "Server restart",
    "final/restart/restart_rehearsal_results.json",
    "qa/session_006/restart_rehearsal.mjs",
    "a staff desk with an open case, and the inspector with a recorded result.",
    "the script stops and restarts the server, or changes the account.",
    "id",
    "check",
)
api = load("final/backend/backend_api_evidence.json")
body += [
    "",
    "## Backend and API",
    "",
    "Script: `qa/session_009/test_backend_api.py`. File: `final/backend/backend_api_evidence.json`, "
    f"with the requests and replies. Written {api['written_at']}.",
    "",
    "| ID | Objective | Variation | Expected | Result |",
    "|---|---|---|---|---|",
]
for r in api["cases"]:
    add("Backend and API tests", r["result"])
    body.append(
        row(r["id"], c(r["objective"]), c(r["variation"]), c(r["expected"]), f"**{r['result']}**")
    )
run = open(E + "final/guardrails/run.txt", encoding="utf-8").read()
assert " passed" in run and " failed" not in run, "guardrail run is not clean"
body += [
    "",
    "## Chat guardrails",
    "",
    "Script: `qa/session_009/test_security_guardrails.py`. File: `final/guardrails/api_scenarios.json`. "
    "Each test also compares every saved table before and after. All tests of that run passed (`final/guardrails/run.txt`).",
    "",
    "| ID | Kind | Customer wrote | Expected | Decision | Review request | Order data changed |",
    "|---|---|---|---|---|---|---|",
]
for r in load("final/guardrails/api_scenarios.json"):
    add("Chat guardrail scenarios", "PASS")
    body.append(
        row(
            r["id"],
            c(r["kind"]),
            c(r["input"]),
            c(", ".join(r["expected_guard"])),
            c(r["guard_decision"]),
            c(r["saved_review_request"] or "none"),
            c(r["business_rows_changed"] or "none"),
        )
    )


def pictures(folder, skip=None):
    return sum(
        x.endswith(".png")
        for r, _, names in os.walk(folder)
        if not (skip and skip in r)
        for x in names
    )


sums = [sum(v[i] for v in totals.values()) for i in range(3)]
head = [
    "# Evidence index: Session 009",
    "",
    "Every scenario, its result and where its evidence is. A script makes the tables from the saved result files. "
    "Paths start at `docs/engineering-sessions/SESSION_009/evidence/`. Every test used invented people and the "
    "SQLite stand-in. No live model, no PostgreSQL.",
    "",
    "The reviewer's verdict is given per workstream, not per row: see "
    "[INDEPENDENT_REVIEW_REGISTER.md](INDEPENDENT_REVIEW_REGISTER.md).",
    "",
    "## Totals",
    "",
    "| Group | PASS | FAIL | BLOCKED |",
    "|---|---|---|---|",
    *[row(k, *v) for k, v in totals.items()],
    row("**Total**", *[f"**{x}**" for x in sums]),
    "",
    f"Pictures from the final runs: {pictures(E + 'final', 'before_the')}. "
    f"All pictures kept, with earlier runs: {pictures(E)}.",
    "",
    "The API tests and guardrail scenarios are also part of the Python total in `TEST_EVIDENCE.md`. "
    "Do not add the two totals together.",
    "",
    "Not possible here: PostgreSQL row rules (needs DB01), a live model, and a screen reader.",
    "",
]
tail = [
    "",
    "## Earlier runs, kept as they were",
    "",
    "- `frontend/`, `security/`, `backend/`, `browser/`: the testers' runs, with the failures of that time.",
    "- `stopped_run_before_tab_message/`: a run that was stopped when FE-21 still failed.",
    "- `reviewed_run/`: the complete run that the reviewers judged first, 38 of 38. "
    "Its folder `before_the_heading_fix/` holds the run before it: 37 of 38, with FE-04 failing.",
    "",
]
open(S + "EVIDENCE_INDEX.md", "w", encoding="utf-8", newline="\n").write(
    "\n".join(head + body + tail)
)
print("\n".join(head[6:]))
