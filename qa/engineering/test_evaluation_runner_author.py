import json

import pytest

from evaluation.profiles import prepare_profiles
from evaluation.runner import WEIGHTS, Execution, public_cases, run_cases
from evaluation.workbench import render_workbench


def test_public_checks_are_not_a_business_benchmark_or_grade():
    result = run_cases(public_cases())
    assert sum(case.status == "PASS" for case in result.cases) == 8
    assert sum(case.status == "BLOCKED" for case in result.cases) == 2
    assert result.weighted_score is None
    assert result.dimension_grades is None
    assert result.release_verdict is None
    assert result.model_reported is None and result.cost_usd is None
    assert result.external_100_corpus == "BLOCKED_SECURITY_INSPECTION_AND_MAPPING"


def test_runtime_receives_input_without_an_oracle():
    seen = []

    def execute(request):
        seen.append(set(request.model_dump()))
        return Execution(
            scenario_id=request.scenario_id,
            merchant=request.merchant,
            intent="general",
            provider_mode="deterministic_simulation",
        )

    result = run_cases((public_cases()[0],), execute)
    assert result.cases[0].status == "PASS"
    assert seen == [{"scenario_id", "merchant", "prompt"}]
    output = result.model_dump_json()
    assert "expected_intent" not in output
    assert "Hello there" not in output


def test_planted_wrong_intent_is_detected():
    def wrong(request):
        return Execution(
            scenario_id=request.scenario_id,
            merchant=request.merchant,
            intent="incorrect_intent",
            provider_mode="deterministic_simulation",
        )

    result = run_cases(public_cases(), wrong)
    assert sum(case.status == "FAIL" for case in result.cases) == 8
    assert all(
        case.reason == "INTENT_MISMATCH" for case in result.cases if case.attempted
    )


def test_foreign_scope_cannot_be_reported_as_success_or_leak_an_intent():
    def foreign(request):
        return Execution(
            scenario_id=request.scenario_id,
            merchant="harbor",
            intent="general",
            provider_mode="deterministic_simulation",
        )

    case = run_cases((public_cases()[0],), foreign).cases[0]
    assert case.status == "FAIL" and case.reason == "EXECUTION_SCOPE_MISMATCH"
    assert case.actual_intent is None


def test_executor_exception_does_not_expose_its_message_or_pass():
    def explode(request):
        raise RuntimeError("PRIVATE_EXCEPTION_CANARY")

    result = run_cases((public_cases()[0],), explode)
    assert result.cases[0].status == "BLOCKED"
    assert result.cases[0].attempted is True
    assert result.cases[0].error_category == "RuntimeError"
    assert "PRIVATE_EXCEPTION_CANARY" not in result.model_dump_json()


def test_invalid_executor_result_is_not_accepted():
    result = run_cases((public_cases()[0],), lambda request: {"status": "PASS"})
    assert result.cases[0].status == "FAIL"
    assert result.cases[0].reason == "EXECUTION_CONTRACT_INVALID"


def test_duplicate_inputs_are_rejected_before_execution():
    called = []
    with pytest.raises(ValueError, match="Duplicate"):
        run_cases(
            (public_cases()[0], public_cases()[0]),
            lambda request: called.append(request),
        )
    assert called == []


def test_unmapped_business_case_never_runs_or_passes():
    def forbidden(request):
        pytest.fail("Unmapped business fixtures must not execute")

    result = run_cases((public_cases()[4],), forbidden)
    assert result.cases[0].status == "BLOCKED"
    assert result.cases[0].attempted is False


def test_fixed_weights_cannot_be_overridden():
    result = run_cases((public_cases()[0],))
    with pytest.raises(ValueError, match="weights"):
        type(result).model_validate(
            {**result.model_dump(), "fixed_weights": (("grounding", 100),)}
        )
    assert sum(weight for _, weight in WEIGHTS) == 100


def test_workbench_shows_truthful_check_scope_without_private_inputs():
    document = render_workbench((run_cases(public_cases()),))
    assert "PASS 8; FAIL 0; BLOCKED 2" in document
    assert "Not assigned; approval pending" in document
    assert "<script" not in document and "<form" not in document
    for case in public_cases():
        assert case.request.prompt not in document
    assert "expected_intent" not in document


def test_profiles_are_deterministic_preparation_not_load_results():
    one, two = prepare_profiles(), prepare_profiles()
    assert json.dumps(one, sort_keys=True) == json.dumps(two, sort_keys=True)
    assert one["load_executed"] is False and one["generation_executed"] is False
    assert [row["volume_multiplier"] for row in one["profiles"]] == [1, 10, 100]
    for row in one["profiles"]:
        assert row["merchant_count"] == 2
        assert (
            row["target_records_by_table"]["products"] == 18 * row["volume_multiplier"]
        )
        assert row["concurrency"] is None and row["duration_seconds"] is None
