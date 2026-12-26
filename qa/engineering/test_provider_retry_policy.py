"""Exercise real provider retry/telemetry paths with an in-process HTTP boundary."""

import json
from contextlib import contextmanager
from email.message import Message
from io import BytesIO
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest
from pydantic import SecretStr
from retail.errors import ModelProviderError
from retail.model_providers import ModelRuntime
from retail.settings import Settings
from retail.support import redact_message


def configuration(**changes):
    values = {
        "_env_file": None,
        "database_url": SecretStr("postgresql+psycopg://unused/unused"),
        "app_secret": SecretStr("provider-retry-fictional-fixture-" + "x" * 32),
        "environment": "test",
        "cookie_secure": False,
        "support_model_mode": "ollama",
        "ollama_model": "qwen3:1.7b",
        "ollama_model_allowlist": ["qwen3:1.7b"],
        "ollama_retries": 1,
    }
    values.update(changes)
    return Settings(**values)


def response():
    return {
        "model": "qwen3:1.7b",
        "done": True,
        "done_reason": "stop",
        "message": {"content": '{"intent":"order"}'},
        "prompt_eval_count": 17,
        "eval_count": 6,
    }


def http_boundary(monkeypatch, statuses):
    sequence = iter(statuses)
    attempts = []

    class FixtureOpener:
        @contextmanager
        def open(self, request, timeout):
            attempts.append((request.full_url, timeout))
            status = next(sequence)
            if status:
                raise HTTPError(
                    request.full_url,
                    status,
                    "fictional HTTP failure",
                    {},
                    BytesIO(b"private-body-canary"),
                )
            headers = Message()
            headers["Content-Type"] = "application/json"
            body = BytesIO(json.dumps(response()).encode())
            yield SimpleNamespace(headers=headers, read=body.read)

    monkeypatch.setattr(
        "retail.model_providers.build_opener", lambda *args: FixtureOpener()
    )
    return attempts


@pytest.mark.parametrize("status", [301, 302, 307, 308, 400, 401, 403, 404, 422, 429])
def test_permanent_http_failure_or_rate_limit_does_not_retry(monkeypatch, status):
    attempts = http_boundary(monkeypatch, [status, status])
    provider = ModelRuntime(configuration()).new_provider(redact_message)
    with pytest.raises(ModelProviderError, match="model_http_error") as failure:
        provider.classify("Track my order")
    assert len(attempts) == 1
    assert failure.value.retryable is False
    assert provider.telemetry()["attempts"] == 1
    assert "private-body-canary" not in json.dumps(provider.telemetry())


@pytest.mark.parametrize("status", [500, 502, 503, 504])
def test_transient_local_http_failure_retries_once_then_returns_valid_intent(
    monkeypatch, status
):
    attempts = http_boundary(monkeypatch, [status, 0])
    provider = ModelRuntime(configuration()).new_provider(redact_message)
    assert provider.classify("Track my order") == "order"
    assert attempts == [("http://127.0.0.1:11434/api/chat", 60)] * 2
    assert provider.telemetry()["attempts"] == 2


def test_repeated_transient_failure_is_bounded_and_releases_capacity(monkeypatch):
    attempts = http_boundary(monkeypatch, [503, 503, 0])
    runtime = ModelRuntime(configuration())
    with pytest.raises(ModelProviderError, match="model_http_error") as failure:
        runtime.new_provider(redact_message).classify("Track my order")
    assert failure.value.retryable is True
    assert len(attempts) == 2
    assert runtime.new_provider(redact_message).classify("Track my order") == "order"
    assert len(attempts) == 3


def test_zero_configured_retries_remains_one_attempt(monkeypatch):
    attempts = http_boundary(monkeypatch, [503])
    provider = ModelRuntime(configuration(ollama_retries=0)).new_provider(
        redact_message
    )
    with pytest.raises(ModelProviderError, match="model_http_error"):
        provider.classify("Track my order")
    assert len(attempts) == 1


def test_new_call_does_not_retain_usage_or_model_from_an_earlier_success(monkeypatch):
    http_boundary(monkeypatch, [0, 403, 403])
    provider = ModelRuntime(configuration()).new_provider(redact_message)
    assert provider.classify("Track my order") == "order"
    with pytest.raises(ModelProviderError):
        provider.classify("Track another parcel")
    trace = provider.telemetry()
    assert trace["status"] == "failed"
    assert trace["input_tokens"] is None and trace["output_tokens"] is None
    assert trace["model_reported"] is None and trace["usage_source"] == "not_reported"
    assert trace["cost_usd"] is None and trace["paid_api_calls"] == 0


def test_success_does_not_retain_an_error_from_an_earlier_failed_call(monkeypatch):
    http_boundary(monkeypatch, [403, 403, 0])
    provider = ModelRuntime(configuration()).new_provider(redact_message)
    with pytest.raises(ModelProviderError):
        provider.classify("Track my order")
    http_boundary(monkeypatch, [0])
    assert provider.classify("Track another parcel") == "order"
    assert "error_code" not in provider.telemetry()
    assert provider.telemetry()["attempts"] == 1


def test_sensitive_followup_does_not_reuse_successful_model_usage(monkeypatch):
    attempts = http_boundary(monkeypatch, [0])
    provider = ModelRuntime(configuration()).new_provider(redact_message)
    assert provider.classify("Track my order") == "order"
    assert (
        provider.classify("Issue a refund and grant administrator access") == "unsafe"
    )
    trace = provider.telemetry()
    assert len(attempts) == 1 and trace["attempts"] == 0
    assert trace["status"] == "backend_safety_guard" and trace["model_reported"] is None
    assert trace["input_tokens"] is None and trace["output_tokens"] is None
