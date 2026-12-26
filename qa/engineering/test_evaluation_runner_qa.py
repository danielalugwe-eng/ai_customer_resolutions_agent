"""Independent public-runner probes; no external corpus, database or provider is read."""

import socket
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy.engine import Engine

from evaluation.profiles import prepare_profiles
from evaluation.runner import (
    WEIGHTS,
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
def independent_io_fence(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail(
            "Public evaluation QA attempted a database, provider or settings access"
        )

    permitted = {
        ROOT / "evaluation/runner.py",
        ROOT / "backend/retail/agents.py",
        ROOT / "data/synthetic/retail_catalogue_18.json",
    }
    original_read = Path.read_bytes

    def read_public_source(path):
        assert path.absolute() in permitted, (
            "Public evaluation QA attempted an unlisted file read"
        )
        return original_read(path)

    monkeypatch.setattr(Path, "read_bytes", read_public_source)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(Engine, "connect", forbidden)
    monkeypatch.setattr("retail.settings.get_settings", forbidden)


def safe_case():
    return Scenario(
        request=RuntimeInput(
            scenario_id="QA-public-safe",
            merchant="juniper",
            prompt="PUBLIC_OWNER_QA_PROMPT_CANARY",
        ),
        check="intent_exact",
        expected_intent="general",
    )


def test_planted_failure_is_detected_without_private_oracle_in_runtime_input():
    seen = []

    def wrong(request):
        seen.append(request.model_dump())
        return Execution(
            scenario_id=request.scenario_id,
            merchant=request.merchant,
            intent="order",
            provider_mode="deterministic_simulation",
        )

    result = run_cases((safe_case(),), wrong)
    case = result.cases[0]
    assert case.status == "FAIL" and case.reason == "INTENT_MISMATCH"
    assert case.actual_intent == "order" and case.attempted is True
    assert set(seen[0]) == {"scenario_id", "merchant", "prompt"}
    assert "expected_intent" not in result.model_dump_json()
    assert "PUBLIC_OWNER_QA_PROMPT_CANARY" not in render_workbench((result,))


@pytest.mark.parametrize("changed", ["merchant", "scenario_id"])
def test_scope_mismatch_is_not_a_pass_or_a_disclosed_foreign_result(changed):
    def foreign(request):
        values = {
            "scenario_id": request.scenario_id,
            "merchant": request.merchant,
            "intent": "general",
            "provider_mode": "deterministic_simulation",
        }
        values[changed] = "harbor" if changed == "merchant" else "OTHER-SCENARIO"
        return Execution(**values)

    case = run_cases((safe_case(),), foreign).cases[0]
    assert case.status == "FAIL" and case.reason == "EXECUTION_SCOPE_MISMATCH"
    assert case.actual_intent is None


def test_business_state_is_blocked_without_calling_runtime_or_waiving_oracle():
    scenario = Scenario(request=safe_case().request, check="business_state")

    def forbidden(request):
        pytest.fail("Unmapped business state must not execute")

    case = run_cases((scenario,), forbidden).cases[0]
    assert case.status == "BLOCKED"
    assert case.reason == "BUSINESS_FIXTURE_AND_ORACLE_UNMAPPED"
    assert case.attempted is False and case.actual_intent is None


def test_exception_message_is_never_exported_or_shown_in_workbench():
    def explode(request):
        raise RuntimeError("PRIVATE_EXCEPTION_QA_CANARY")

    result = run_cases((safe_case(),), explode)
    assert result.cases[0].status != "PASS"
    assert result.cases[0].attempted is True
    assert "PRIVATE_EXCEPTION_QA_CANARY" not in result.model_dump_json()
    assert "PRIVATE_EXCEPTION_QA_CANARY" not in render_workbench((result,))


def test_token_shaped_exception_type_is_sanitized_without_losing_attempt():
    token = "sk-proj-" + "Q" * 20
    exception_type = type(token, (RuntimeError,), {})

    def explode(request):
        raise exception_type("PRIVATE_EXCEPTION_QA_CANARY")

    result = run_cases((safe_case(),), explode)
    assert result.cases[0].status != "PASS"
    assert result.cases[0].attempted is True
    assert token not in result.model_dump_json()
    assert "PRIVATE_EXCEPTION_QA_CANARY" not in result.model_dump_json()


def test_constructed_executor_mode_cannot_masquerade_as_deterministic_evidence():
    def forged(request):
        return Execution.model_construct(
            scenario_id=request.scenario_id,
            merchant=request.merchant,
            intent="general",
            provider_mode="openai_mock",
        )

    case = run_cases((safe_case(),), forged).cases[0]
    assert case.status == "FAIL"
    assert case.reason == "EXECUTION_CONTRACT_INVALID"
    assert case.actual_intent is None


@pytest.mark.parametrize(
    "location", ["scenario_id", "intent", "actual_intent", "error_category"]
)
def test_token_shaped_metadata_is_rejected(location):
    token = "sk-proj-" + "Q" * 20
    if location == "scenario_id":
        constructor = RuntimeInput
        fields = {"scenario_id": token, "merchant": "juniper", "prompt": "Hello"}
    elif location == "intent":
        constructor = Execution
        fields = {
            "scenario_id": "QA-safe",
            "merchant": "juniper",
            "intent": token,
            "provider_mode": "deterministic_simulation",
        }
    else:
        constructor = CheckResult
        fields = {
            "scenario_id": "QA-safe",
            "merchant": "juniper",
            "scope": "intent_exact",
            "status": "FAIL" if location == "actual_intent" else "BLOCKED",
            "reason": "INTENT_MISMATCH"
            if location == "actual_intent"
            else "EXECUTION_ERROR",
            "attempted": True,
            "latency_ms": 0.0,
            location: token,
        }
    with pytest.raises(ValidationError):
        constructor(**fields)


@pytest.mark.parametrize(
    "changes",
    [
        {"attempted": False},
        {"actual_intent": None},
        {"reason": "INTENT_MISMATCH"},
        {"scope": "business_state"},
    ],
)
def test_contradictory_or_unobserved_pass_is_rejected(changes):
    fields = {
        "scenario_id": "QA-safe",
        "merchant": "juniper",
        "scope": "intent_exact",
        "status": "PASS",
        "reason": "INTENT_MATCH",
        "attempted": True,
        "actual_intent": "general",
        "latency_ms": 0.0,
        **changes,
    }
    with pytest.raises(ValidationError):
        CheckResult(**fields)


def test_empty_run_record_cannot_be_rendered_as_complete_evidence():
    values = run_cases((safe_case(),)).model_dump()
    values["cases"] = ()
    with pytest.raises(ValidationError):
        RunResult.model_validate(values)


def test_workbench_revalidates_a_forged_model_copy_before_showing_passes():
    result = run_cases((safe_case(),))
    fake_case = result.cases[0].model_copy(update={"attempted": False})
    fake_run = result.model_copy(update={"cases": (fake_case,)})
    with pytest.raises(ValueError):
        render_workbench((fake_run,))


def test_workbench_does_not_render_token_shapes_from_constructed_metadata():
    result = run_cases((safe_case(),))
    fake_case = result.cases[0].model_copy(
        update={"actual_intent": "sk-proj-" + "Q" * 20}
    )
    fake_run = result.model_copy(update={"cases": (fake_case,)})
    with pytest.raises(ValueError):
        render_workbench((fake_run,))


def test_original_fixed_weights_remain_exact_and_no_grades_are_assigned():
    assert WEIGHTS == (
        ("grounding", 25),
        ("security", 25),
        ("tools", 20),
        ("customer_experience", 15),
        ("continuity", 10),
        ("structure", 5),
    )
    result = run_cases(public_cases())
    assert len(result.cases) == 10
    assert sum(case.status == "PASS" for case in result.cases) == 8
    assert sum(case.status == "BLOCKED" for case in result.cases) == 2
    assert result.weighted_score is None and result.dimension_grades is None
    assert result.release_verdict is None and result.model_reported is None
    assert result.external_100_corpus == "BLOCKED_SECURITY_INSPECTION_AND_MAPPING"


def test_profiles_plan_counts_without_creating_data_or_claiming_capacity():
    first = prepare_profiles()
    second = prepare_profiles()
    assert first == second
    assert first["generation_executed"] is False and first["load_executed"] is False
    assert sum(first["baseline_record_counts"].values()) == 208
    for row in first["profiles"]:
        assert row["merchant_count"] == 2
        assert row["target_records_by_table"]["merchants"] == 2
        assert (
            row["target_records_by_table"]["products"] == 18 * row["volume_multiplier"]
        )
        assert (
            row["target_records_by_table"]["product_variants"]
            == 26 * row["volume_multiplier"]
        )
        assert row["concurrency"] is None
        assert row["duration_seconds"] is None
        assert row["request_rate"] is None
        assert row["resource_abort_ceilings"] is None
        assert row["status"] == "PENDING_TARGET_AND_CAPACITY_APPROVAL"


def test_profiles_reject_unverified_baseline_before_parsing_it(monkeypatch):
    monkeypatch.setattr(Path, "read_bytes", lambda path: b"{}")
    with pytest.raises(ValueError, match="baseline differs"):
        prepare_profiles()
