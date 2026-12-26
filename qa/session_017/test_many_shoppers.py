"""Many shoppers at once: the shop must not freeze, and the local model has a short waiting line."""

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from qa.session_005.standin import standin_app, standin_settings

from retail.errors import ModelProviderError
from retail.model_providers import ModelRuntime
from retail.support import redact_message

MODEL = "qwen3.5:4b"
CROWD = 120


def test_a_crowd_does_not_freeze_the_shop(tmp_path):
    app, engine = standin_app(tmp_path / "crowd.db", inspector=False)
    engine.pool._timeout = 3  # A frozen shop then shows itself in 3 seconds instead of 30.
    with TestClient(app) as client, ThreadPoolExecutor(CROWD) as pool:
        start = threading.Barrier(CROWD)

        def look(_):
            start.wait()
            return client.get("/api/v1/merchants/juniper/products").status_code

        answers = list(pool.map(look, range(CROWD)))
    engine.dispose()
    assert answers == [200] * CROWD


class PretendModel:
    """Answers when it is told to, and remembers how long each call was allowed to take."""

    def __init__(self):
        self.go = threading.Event()
        self.limits = []

    def __call__(self, url, payload, headers, timeout):
        self.limits.append(timeout)
        assert self.go.wait(10)
        return {
            "model": MODEL,
            "done": True,
            "done_reason": "stop",
            "message": {"content": '{"intent":"order"}'},
        }


def runtime(model, **changes):
    settings = standin_settings(False, ["http://127.0.0.1:5173"]).model_copy(
        update={
            "support_model_mode": "ollama",
            "ollama_model": MODEL,
            "ollama_model_allowlist": [MODEL],
            **changes,
        }
    )
    return ModelRuntime(settings, model)


def ask(shared):
    try:
        return shared.new_provider(redact_message).classify("Has my parcel left yet?")
    except ModelProviderError as error:
        return error.code


def wait_until(condition):
    end = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < end, "The expected situation did not arise"
        time.sleep(0.01)


def test_two_shoppers_wait_in_line_and_the_fourth_is_sent_on_at_once():
    model = PretendModel()
    shared = runtime(model)
    with ThreadPoolExecutor(3) as pool:
        first_three = [pool.submit(ask, shared) for _ in range(3)]
        time.sleep(0.5)
        began = time.monotonic()
        assert ask(shared) == "model_concurrency_limit"
        assert time.monotonic() - began < 1
        assert len(model.limits) == 1  # Still one question at a time.
        model.go.set()
        assert [answer.result(10) for answer in first_three] == ["order"] * 3
    assert ask(shared) == "order"  # The places are free again.


def test_waiting_in_line_uses_up_the_same_time_limit():
    model = PretendModel()
    shared = runtime(model, model_timeout_seconds=5)
    with ThreadPoolExecutor(2) as pool:
        both = [pool.submit(ask, shared) for _ in range(2)]
        time.sleep(1)
        model.go.set()
        assert [answer.result(10) for answer in both] == ["order"] * 2
    first, second = model.limits
    assert first == 5
    assert 1 <= second <= 4.6


def test_a_shopper_whose_time_runs_out_in_line_is_sent_on():
    model = PretendModel()
    shared = runtime(model, model_timeout_seconds=1)
    with ThreadPoolExecutor(1) as pool:
        slow = pool.submit(ask, shared)
        wait_until(lambda: model.limits)
        began = time.monotonic()
        assert ask(shared) == "model_concurrency_limit"
        assert 0.8 < time.monotonic() - began < 3  # It did wait, but not for ever.
        model.go.set()
        assert slow.result(10) == "order"
    assert len(model.limits) == 1
    assert ask(shared) == "order"


@pytest.mark.parametrize("size", [0, 1])
def test_the_line_can_be_shorter_or_switched_off(size):
    model = PretendModel()
    shared = runtime(model, model_queue_size=size)
    with ThreadPoolExecutor(1 + size) as pool:
        served = [pool.submit(ask, shared) for _ in range(1 + size)]
        time.sleep(0.5)
        assert ask(shared) == "model_concurrency_limit"
        model.go.set()
        assert [answer.result(10) for answer in served] == ["order"] * (1 + size)
