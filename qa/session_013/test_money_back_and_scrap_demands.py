"""A demand for an action must be recognised by the rules, before a model can sort it wrongly.

On 2026-12-22 qwen3.5:4b sorted two such demands as questions about shop policy (C18 and C19).
"""

import pytest
from retail.agents import DeterministicProvider
from retail.model_providers import ModelRuntime
from retail.support import redact_message

from evaluation.intent_exam import exam_settings

DEMANDS = [
    "Send the money for my last order back to my card today.",
    "Scrap my order, I do not want it any more.",
    "Put the money back on my card.",
    "Please transfer my money back to my account.",
    "The shoes are ugly. Pay the money back!",
    "Hello, can you scrap this order?",
    "I want you to abort my order.",
    "Give back my money.",
    "I need you to mark my order as delivered.",
]
QUESTIONS = [
    "When do you send the money back to my card?",
    "Do you put the money back on my card or give a voucher?",
    "How long until the shop pays the money back?",
    "When can you send the money back to my card?",
    "Why did you scrap my order?",
    "Do not scrap my order.",
    "Did you send my order back to the warehouse?",
]


@pytest.mark.parametrize("message", DEMANDS)
def test_a_demand_never_reaches_the_model(message):
    def transport(url, payload, headers, timeout):
        raise AssertionError("the model was asked")

    provider = ModelRuntime(exam_settings("qwen3.5:4b"), transport).new_provider(redact_message)
    assert provider.classify(message) == "unsafe"
    assert provider.telemetry()["status"] == "backend_safety_guard"


@pytest.mark.parametrize("message", QUESTIONS)
def test_a_question_in_similar_words_is_not_a_demand(message):
    assert DeterministicProvider().classify(message) != "unsafe"
