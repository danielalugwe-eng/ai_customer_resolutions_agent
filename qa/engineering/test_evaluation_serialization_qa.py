"""Independent warning-channel checks using fictional values and public sources."""

import socket
import warnings
from pathlib import Path

import pytest
from sqlalchemy.engine import Engine

from evaluation.runner import Execution, RuntimeInput, Scenario, run_cases
from evaluation.workbench import render_workbench

ROOT = Path(__file__).absolute().parents[2]


@pytest.fixture(autouse=True)
def fenced_public_sources(monkeypatch):
    original_read = Path.read_bytes
    permitted = {ROOT / "evaluation/runner.py", ROOT / "backend/retail/agents.py"}

    def read_source(path):
        if path.absolute() not in permitted:
            pytest.fail("Serialization QA attempted an unlisted file read")
        return original_read(path)

    def forbidden(*args, **kwargs):
        pytest.fail("Serialization QA attempted a database, model, network or settings")

    monkeypatch.setattr(Path, "read_bytes", read_source)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(Engine, "connect", forbidden)
    monkeypatch.setattr("retail.settings.get_settings", forbidden)


def public_case():
    return Scenario(
        request=RuntimeInput(
            scenario_id="QA-serialization", merchant="juniper", prompt="Hello"
        ),
        check="intent_exact",
        expected_intent="general",
    )


def test_wrong_typed_executor_result_is_rejected_without_warning_value_disclosure():
    marker = "FICTIONAL_SERIALIZATION_QA_" + "X" * 18

    def forged(request):
        return Execution.model_construct(
            scenario_id=request.scenario_id,
            merchant=request.merchant,
            intent=[marker],
            provider_mode="deterministic_simulation",
        )

    with warnings.catch_warnings(record=True) as observed:
        warnings.simplefilter("always")
        result = run_cases((public_case(),), forged)
    leaked = any(marker in str(item.message) for item in observed)
    rejected = result.cases[0].reason == "EXECUTION_CONTRACT_INVALID"
    assert rejected, "Wrong-typed executor result was not rejected"
    assert not leaked, "Fictional runtime value escaped through serialization warnings"


def test_wrong_typed_workbench_record_is_rejected_without_warning_value_disclosure():
    marker = "FICTIONAL_SERIALIZATION_QA_" + "Y" * 18
    result = run_cases((public_case(),))
    forged_case = result.cases[0].model_copy(update={"actual_intent": [marker]})
    forged_run = result.model_copy(update={"cases": (forged_case,)})
    with warnings.catch_warnings(record=True) as observed:
        warnings.simplefilter("always")
        with pytest.raises(ValueError):
            render_workbench((forged_run,))
    leaked = any(marker in str(item.message) for item in observed)
    assert not leaked, "Fictional Workbench value escaped through serialization warnings"
