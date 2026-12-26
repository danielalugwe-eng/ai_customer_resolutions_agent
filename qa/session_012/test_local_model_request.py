"""What the application asks of a local model. No model runs here."""

import pytest
from retail.model_providers import ModelRuntime
from retail.support import redact_message

from qa.session_005.standin import standin_settings


def sent_payload(model, **changes):
    sent = []

    def transport(url, payload, headers, timeout):
        sent.append(payload)
        return {
            "model": model,
            "done": True,
            "done_reason": "stop",
            "message": {"content": '{"intent":"order"}'},
        }

    settings = standin_settings(False, ["http://127.0.0.1:5173"]).model_copy(
        update={
            "support_model_mode": "ollama",
            "ollama_model": model,
            "ollama_model_allowlist": [model],
            **changes,
        }
    )
    provider = ModelRuntime(settings, transport).new_provider(redact_message)
    assert provider.classify("Has my parcel left yet?") == "order"
    return sent[0]


@pytest.mark.parametrize("model", ["qwen3:0.6b", "qwen3.5:4b"])
def test_a_thinking_model_is_told_to_answer_at_once(model):
    """Seen on 2026-12-22: qwen3.5:4b used all 128 tokens to think and never answered."""
    assert sent_payload(model)["think"] is False


def test_other_models_do_not_get_a_setting_they_may_refuse():
    assert "think" not in sent_payload("llama3.2:3b")


def test_the_model_stays_in_memory_only_as_long_as_the_setting_says():
    assert sent_payload("qwen3.5:4b", ollama_keep_alive_seconds=0)["keep_alive"] == "0s"
    assert sent_payload("qwen3.5:4b", ollama_keep_alive_seconds=300)["keep_alive"] == "300s"
