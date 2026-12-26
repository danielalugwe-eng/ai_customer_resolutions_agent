"""Independent input/provenance probes using public fixtures and simulated source drift."""

import re
import socket
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy.engine import Engine

from evaluation.runner import (
    CheckResult,
    Execution,
    RunResult,
    RuntimeInput,
    Scenario,
    public_cases,
    run_cases,
)
from evaluation.workbench import render_workbench

ROOT = Path(__file__).absolute().parents[2]


@pytest.fixture(autouse=True)
def public_source_and_resource_fence(monkeypatch):
    original_read = Path.read_bytes
    permitted = {ROOT / "evaluation/runner.py", ROOT / "backend/retail/agents.py"}

    def read_source(path):
        assert path.absolute() in permitted, (
            "Integrity QA attempted an unlisted file read"
        )
        return original_read(path)

    def forbidden(*args, **kwargs):
        pytest.fail(
            "Integrity QA attempted a database, model, network or private settings access"
        )

    monkeypatch.setattr(Path, "read_bytes", read_source)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(Engine, "connect", forbidden)
    monkeypatch.setattr("retail.settings.get_settings", forbidden)


def public_case():
    return Scenario(
        request=RuntimeInput(
            scenario_id="QA-integrity", merchant="juniper", prompt="Hello"
        ),
        check="intent_exact",
        expected_intent="general",
    )


def valid_execution(request):
    return Execution(
        scenario_id="QA-integrity",
        merchant="juniper",
        intent="general",
        provider_mode="deterministic_simulation",
    )


@pytest.mark.parametrize(
    "fault",
    [
        "invalid_merchant",
        "oversize_prompt",
        "missing_oracle",
        "token_oracle",
        "non_string_oracle",
        "invalid_check",
    ],
)
def test_forged_input_is_rejected_before_runtime_callback(fault):
    case = public_case()
    if fault == "invalid_merchant":
        case = case.model_copy(
            update={"request": case.request.model_copy(update={"merchant": "foreign"})}
        )
    elif fault == "oversize_prompt":
        case = case.model_copy(
            update={"request": case.request.model_copy(update={"prompt": "Q" * 4097})}
        )
    elif fault == "missing_oracle":
        case = case.model_copy(update={"expected_intent": None})
    elif fault == "token_oracle":
        case = case.model_copy(update={"expected_intent": "sk-proj-" + "Q" * 20})
    elif fault == "non_string_oracle":
        case = case.model_copy(update={"expected_intent": 999})
    else:
        case = case.model_copy(update={"check": "grant_permissions"})
    calls = []

    def observe(request):
        calls.append(True)
        return valid_execution(request)

    with pytest.raises(ValueError):
        run_cases((case,), observe)
    assert calls == [], "Contract validation happened only after execution"


def test_source_drift_during_execution_cannot_receive_a_clean_version_label(
    monkeypatch,
):
    phase = {"executed": False}
    original_read = Path.read_bytes

    def changing_source(path):
        if path.absolute() == ROOT / "evaluation/runner.py":
            return b"QA-source-after" if phase["executed"] else b"QA-source-before"
        return original_read(path)

    def execute(request):
        phase["executed"] = True
        return valid_execution(request)

    monkeypatch.setattr(Path, "read_bytes", changing_source)
    with pytest.raises(ValueError):
        run_cases((public_case(),), execute)
    assert phase["executed"] is True


def test_workbench_does_not_compare_different_observed_case_coverage():
    complete = run_cases(public_cases())
    shortened = RunResult.model_validate(
        {**complete.model_dump(), "cases": complete.cases[:1]}
    )
    document = render_workbench((complete, shortened))
    comparisons = re.findall(r"Comparable with first run: (yes|no)", document)
    assert len(comparisons) == 2
    assert comparisons[1] == "no", (
        "A fixture hash claim cannot hide missing case coverage"
    )


def test_missing_source_manifest_cannot_claim_comparable_provenance():
    values = {**run_cases((public_case(),)).model_dump(), "source_sha256": {}}
    try:
        missing_sources = RunResult.model_validate(values)
        document = render_workbench((missing_sources,))
    except ValueError:
        return
    assert "Comparable with first run: yes" not in document


@pytest.mark.parametrize("latency", [float("nan"), float("inf"), float("-inf")])
def test_nonfinite_measurement_never_validates_as_observed_latency(latency):
    with pytest.raises(ValidationError):
        CheckResult(
            scenario_id="QA-integrity",
            merchant="juniper",
            scope="intent_exact",
            status="PASS",
            reason="INTENT_MATCH",
            attempted=True,
            actual_intent="general",
            latency_ms=latency,
        )
