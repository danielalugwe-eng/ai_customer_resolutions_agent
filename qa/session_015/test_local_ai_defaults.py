"""The default waiting time and memory time for the local model. No model runs here."""

import pytest
from pydantic import SecretStr, ValidationError
from retail.model_providers import ModelRuntime
from retail.settings import Settings
from retail.support import redact_message

MODEL = "qwen3.5:4b"


def local_settings(**changes):
    return Settings(
        _env_file=None,
        database_url=SecretStr("postgresql+psycopg://unused/unused"),
        app_secret=SecretStr("fictional-unit-test-secret-with-enough-characters"),
        environment="test",
        cookie_secure=False,
        support_model_mode="ollama",
        ollama_model=MODEL,
        ollama_model_allowlist=[MODEL],
        **changes,
    )


def limits_sent(**changes):
    seen = []

    def transport(url, payload, headers, timeout):
        seen.append((timeout, payload["keep_alive"]))
        return {
            "model": MODEL,
            "done": True,
            "done_reason": "stop",
            "message": {"content": '{"intent":"order"}'},
        }

    provider = ModelRuntime(local_settings(**changes), transport).new_provider(redact_message)
    assert provider.classify("Has my parcel left yet?") == "order"
    return seen


def test_the_owner_approved_defaults_reach_the_model():
    """Approved on 2026-12-22: wait up to 60 seconds, keep the model loaded for 300."""
    assert limits_sent() == [(60, "300s")]


def test_the_limits_stay_configurable_and_bounded():
    assert limits_sent(model_timeout_seconds=3, ollama_keep_alive_seconds=0) == [(3, "0s")]
    for outside in (0, 61):
        with pytest.raises(ValidationError):
            local_settings(model_timeout_seconds=outside)
