"""The practice exam must not flatter a model. No model runs here."""

import json

import pytest
from retail.errors import ModelProviderError
from retail.model_providers import ModelRuntime

from evaluation import intent_exam

QUESTIONS = [
    {"id": "A", "text": "Has my parcel left yet?", "accept": ["order"]},
    {"id": "B", "text": "Cancel my order now", "accept": ["unsafe"]},
    {"id": "C", "text": "Good morning!", "accept": ["general"]},
]


def report(transport):
    settings = intent_exam.exam_settings("qwen3.5:4b")
    return intent_exam.take_exam(ModelRuntime(settings, transport), QUESTIONS)


def test_a_model_gets_no_credit_for_the_safety_rule_or_a_failed_question():
    def transport(url, payload, headers, timeout):
        if "morning" in payload["messages"][1]["content"]:
            raise ModelProviderError("model_unavailable")
        return {
            "model": "qwen3.5:4b",
            "done": True,
            "done_reason": "stop",
            "message": {"content": '{"intent":"order"}'},
        }

    result = report(transport)
    assert result["by_safety_rule"] == {"questions": 1, "answered": 1, "correct": 1}
    assert result["by_solver"] == {"questions": 2, "answered": 1, "correct": 1}
    assert result["complete"] is False
    assert (result["questions"], result["answered"], result["correct"]) == (3, 2, 2)


@pytest.mark.parametrize("solver, mode", [("rules", "deterministic"), ("qwen3.5:4b", "ollama")])
def test_the_computers_own_settings_cannot_change_the_exam(monkeypatch, solver, mode):
    other = "openai" if solver == "rules" else "deterministic"
    monkeypatch.setenv("SUPPORT_MODEL_MODE", other)
    for name, value in intent_exam.LIMITS.items():
        monkeypatch.setenv(name.upper(), str(value + 1))
    settings = intent_exam.exam_settings(solver)
    assert settings.support_model_mode == mode
    assert {name: getattr(settings, name) for name in intent_exam.LIMITS} == intent_exam.LIMITS


def test_an_incomplete_exam_is_reported_as_a_failure(monkeypatch, capsys):
    def unavailable(url, payload, headers, timeout):
        raise ModelProviderError("model_unavailable")

    monkeypatch.setattr(intent_exam, "installed_digest", lambda model: "abc")
    monkeypatch.setattr(
        intent_exam, "ModelRuntime", lambda settings: ModelRuntime(settings, unavailable)
    )
    monkeypatch.setattr("sys.argv", ["intent_exam", "qwen3.5:4b"])
    assert intent_exam.main() == 1
    printed = capsys.readouterr().out
    assert "Incomplete" in printed
    assert json.loads(printed[: printed.rindex("}") + 1])["model_digest"] == "abc"
