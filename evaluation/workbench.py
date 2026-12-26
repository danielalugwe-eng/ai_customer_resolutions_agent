"""Render score-free public check results; never expose prompts or expected answers."""

from collections import Counter
from html import escape

from evaluation.runner import RunResult, public_cases, run_cases


def _case_coverage(run: RunResult) -> frozenset[tuple[str, str, str]]:
    return frozenset(
        (case.scenario_id, case.merchant, case.scope) for case in run.cases
    )


def render_workbench(runs: tuple[RunResult, ...]) -> str:
    if not runs or len(runs) > 50:
        raise ValueError("A bounded, nonempty run history is required")
    # Rebuild from values: Pydantic model_copy/model_construct can bypass validation.
    runs = tuple(
        RunResult.model_validate(run.model_dump(warnings=False)) for run in runs
    )
    sections = []
    baseline = runs[0]
    baseline_coverage = _case_coverage(baseline)
    for index, run in enumerate(runs, 1):
        counts = Counter(case.status for case in run.cases)
        comparable = (
            run.fixture_sha256 == baseline.fixture_sha256
            and run.source_sha256 == baseline.source_sha256
            and run.provider_mode == baseline.provider_mode
            and _case_coverage(run) == baseline_coverage
        )
        rows = "".join(
            "<tr>"
            + "".join(
                f"<td>{escape(str(value))}</td>"
                for value in (
                    case.scenario_id,
                    case.merchant,
                    case.scope,
                    case.status,
                    case.reason,
                    "not observed"
                    if case.actual_intent is None
                    else case.actual_intent,
                )
            )
            + "</tr>"
            for case in run.cases
        )
        sections.append(
            f"<section><h2>Run {index}</h2><dl>"
            f"<dt>Provider</dt><dd>{escape(run.provider_mode)}</dd>"
            "<dt>Real model / cost</dt><dd>Not observed / unknown</dd>"
            "<dt>Grades / weighted score / release verdict</dt><dd>Not assigned; approval pending</dd>"
            f"<dt>Fixture SHA-256</dt><dd>{escape(run.fixture_sha256)}</dd>"
            f"<dt>Finished UTC</dt><dd>{escape(run.finished_at.isoformat())}</dd></dl>"
            f"<p>PASS {counts['PASS']}; FAIL {counts['FAIL']}; BLOCKED {counts['BLOCKED']}. "
            "These counts describe intent checks, not completed business scenarios.</p>"
            f"<p>Comparable with first run: {'yes' if comparable else 'no—fixture/source/provider/coverage differs'}. "
            "No quality ranking or release pass-rate is calculated.</p>"
            f'<div class="scroll"><table><caption>Run {index} public intent self-checks</caption><thead><tr><th>Scenario</th><th>Merchant</th>'
            "<th>Scope</th><th>Check result</th><th>Evidence reason</th><th>Observed intent</th>"
            "</tr></thead><tbody>" + rows + "</tbody></table></div></section>"
        )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta http-equiv="Content-Security-Policy" content="default-src &#x27;none&#x27;; '
        'style-src &#x27;unsafe-inline&#x27;; base-uri &#x27;none&#x27;; form-action &#x27;none&#x27;">'
        "<title>Internal quality workbench — public self-checks</title><style>"
        "body{font:16px/1.5 system-ui;margin:2rem;background:#faf9f5;color:#172126}"
        "section{background:white;padding:1rem;margin:1rem 0;border:1px solid #53656a}"
        "td,th{padding:.5rem;border:1px solid #657278;text-align:left}table{border-collapse:collapse}"
        "dd{overflow-wrap:anywhere}.scroll{overflow-x:auto}"
        "</style></head><body><h1>Internal quality workbench</h1>"
        "<p>PUBLIC SYNTHETIC ENGINE SELF-CHECKS ONLY. No live OpenAI/Ollama run, database-state "
        "verification, hidden holdout, full benchmark score or release acceptance is claimed.</p>"
        "<p>The external100-case corpus remains blocked by security inspection and fixture mapping. "
        "Fixed weights remain25/25/20/15/10/5; normative grading is pending. "
        "Private answers, raw prompts, business records and traces are not included. "
        "Authenticated/private results access remains a separate implementation gate.</p>"
        + "".join(sections)
        + "</body></html>\n"
    )


def main() -> int:
    print(render_workbench((run_cases(public_cases()),)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
