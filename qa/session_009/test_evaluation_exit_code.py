"""The evaluation command must never tell an automatic check "all is well" after a crash."""

from collections.abc import Callable

import pytest

from evaluation import runner

Agent = Callable[[runner.RuntimeInput], runner.Execution]


def wrong(request: runner.RuntimeInput) -> runner.Execution:
    return runner.deterministic_execution(request).model_copy(update={"intent": "refund"})


def crash(request: runner.RuntimeInput) -> runner.Execution:
    raise RuntimeError("the model did not answer")


def crash_once(request: runner.RuntimeInput) -> runner.Execution:
    if request.scenario_id == runner.public_cases()[0].request.scenario_id:
        return crash(request)
    return runner.deterministic_execution(request)


def crash_once_then_wrong(request: runner.RuntimeInput) -> runner.Execution:
    if request.scenario_id == runner.public_cases()[0].request.scenario_id:
        return crash(request)
    return wrong(request)


@pytest.mark.parametrize(
    ("agent", "code"),
    [
        (runner.deterministic_execution, 0),
        (wrong, 1),
        (crash, 2),
        (crash_once, 2),
        (crash_once_then_wrong, 1),
    ],
    ids=["working", "wrong answers", "every case crashes", "one case crashes", "crash and wrong"],
)
def test_exit_code(
    agent: Agent, code: int, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    real = runner.run_cases
    monkeypatch.setattr(runner, "run_cases", lambda cases: real(cases, agent))
    assert runner.main() == code
    assert runner.RunResult.model_validate_json(capsys.readouterr().out)
