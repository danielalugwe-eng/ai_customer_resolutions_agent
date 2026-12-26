"""Write one public self-check run and its local score-free Workbench artifacts."""

import hashlib
import json
import sys
from pathlib import Path
from uuid import uuid4

from evaluation.evidence import _no_links
from evaluation.profiles import prepare_profiles
from evaluation.runner import exit_code, public_cases, run_cases
from evaluation.workbench import render_workbench


def main() -> int:
    if len(sys.argv) != 1:
        raise ValueError("The public demo accepts no input or output path overrides")
    root = Path(__file__).absolute().parents[1]
    parent = root / "qa/engineering/temporary_runs"
    _no_links(parent)
    result = run_cases(public_cases())
    profiles = prepare_profiles()
    document = render_workbench((result,)).replace(
        "</h1>",
        '</h1><p><a href="results.json">Machine-readable check evidence</a> · '
        '<a href="profiles.json">Prepared workload profiles</a></p>',
        1,
    )
    payloads = {
        "results.json": result.model_dump_json(indent=2) + "\n",
        "workbench.html": document,
        "profiles.json": json.dumps(profiles, indent=2) + "\n",
    }
    counts = {
        status: sum(case.status == status for case in result.cases)
        for status in ("PASS", "FAIL", "BLOCKED")
    }
    manifest = {
        "record_kind": "public_self_checks_not_the_100_scenario_benchmark",
        "status": "COMPLETED_WITH_EXPLICIT_BLOCKERS",
        "counts": counts,
        "provider_mode": result.provider_mode,
        "model_reported": None,
        "weighted_score": None,
        "release_verdict": None,
        "external_100_corpus": result.external_100_corpus,
        "files_sha256": {
            name: hashlib.sha256(value.encode("utf-8")).hexdigest()
            for name, value in payloads.items()
        },
        "limitations": [
            "Eight public intent checks; two business-state checks blocked before execution.",
            "No actual100-case import, business task completion, live model or load claim.",
            "This local public-only viewer grants no authenticated/private Workbench access.",
            "Hashes establish byte consistency, not trusted producer identity or truthful grading.",
        ],
    }
    target = parent / ("evaluation_selfcheck_" + uuid4().hex)
    target.mkdir(exist_ok=False)
    _no_links(target)
    for name, value in payloads.items():
        with (target / name).open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(value)
    with (target / "manifest.json").open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps({"directory": str(target), "counts": counts}))
    return exit_code(result)


if __name__ == "__main__":
    raise SystemExit(main())
