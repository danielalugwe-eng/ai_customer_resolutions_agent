"""The paid comparison: limits hold, the key stays secret, the live chat stays locked. No internet."""

import json
from datetime import UTC, datetime
from io import BytesIO
from urllib.error import HTTPError

import pytest
from pydantic import SecretStr
from retail.errors import ModelProviderError
from retail.model_providers import OPENAI_URL
from retail.support import redact_message

from evaluation import openai_trial as trial

FAKE_KEY = "sk-invented-trial-key-0000000000"
NOW = datetime(2026, 12, 24, 10, 0, tzinfo=UTC)
MONTH = "2026-12"


class Sender:
    def __init__(self, usage=None, error=None, model=trial.MODEL):
        self.usage, self.error, self.model, self.sent = usage, error, model, []

    def __call__(self, url, payload, headers, timeout):
        self.sent.append((url, payload, headers))
        if self.error:
            raise self.error
        reply = trial.rehearse(url, payload, headers, timeout) | {"model": self.model}
        return reply | ({"usage": self.usage} if self.usage is not None else {})


@pytest.fixture
def ledger(tmp_path):
    book = trial.Ledger(tmp_path / "spend.sqlite3")
    yield book
    book.close()


def budgeted(ledger, sender, now=NOW):
    return trial.BudgetedTransport(ledger, sender, lambda: now)


def ask(transport, text="Hello there"):
    runtime = trial.trial_runtime(SecretStr(FAKE_KEY), transport)
    return runtime.new_provider(redact_message).classify(text)


def refused(transport, code):
    with pytest.raises(ModelProviderError) as refusal:
        ask(transport)
    assert refusal.value.code == code


def test_the_request_names_the_model_and_buys_no_reasoning(ledger):
    sender = Sender()
    assert ask(budgeted(ledger, sender)) == "general"
    url, payload, _ = sender.sent[0]
    assert (url, payload["model"]) == (OPENAI_URL, "gpt-6-luna")
    assert payload["reasoning"] == {"effort": "none"}
    assert payload["store"] is False
    assert "tools" not in payload


def test_the_real_price_replaces_the_reservation(ledger):
    transport = budgeted(ledger, Sender(usage={"input_tokens": 400, "output_tokens": 10}))
    ask(transport)
    assert ledger.month_total(MONTH) == transport.spent == 400 * 125 + 10 * 500


@pytest.mark.parametrize("usage", [None, {"input_tokens": -1, "output_tokens": 0}, {}, "free"])
def test_an_unknown_price_keeps_the_full_reservation(ledger, usage):
    sender = Sender(usage=usage)
    payload = {"model": trial.MODEL, "max_output_tokens": 128}
    budgeted(ledger, sender)(OPENAI_URL, payload, {}, 1)
    assert ledger.month_total(MONTH) == trial.highest_price(sender.sent[0][1]) > 0


def test_a_failed_call_still_counts_as_spent(ledger):
    refused(
        budgeted(ledger, Sender(error=ModelProviderError("model_unavailable", retryable=True))),
        "model_unavailable",
    )
    assert ledger.month_total(MONTH) > 0


def test_nothing_is_sent_when_the_month_could_pass_one_dollar(ledger):
    ledger.reserve(MONTH, trial.DOLLAR - 1000)
    sender = Sender()
    refused(budgeted(ledger, sender), "openai_month_limit")
    assert sender.sent == []
    assert ledger.month_total(MONTH) == trial.DOLLAR - 1000


def test_the_month_limit_is_exactly_one_dollar(ledger):
    ledger.reserve(MONTH, 1_000_000_000)
    with pytest.raises(ModelProviderError, match="openai_month_limit"):
        ledger.reserve(MONTH, 1)


def test_the_month_total_survives_a_restart_and_a_new_month_starts_empty(tmp_path):
    first = trial.Ledger(tmp_path / "book.sqlite3")
    first.reserve(MONTH, trial.DOLLAR)
    first.close()
    again = trial.Ledger(tmp_path / "book.sqlite3")
    refused(budgeted(again, Sender()), "openai_month_limit")
    assert ask(budgeted(again, Sender(), datetime(2027, 1, 1, tzinfo=UTC))) == "general"
    again.close()


def test_one_run_stops_below_one_dollar(ledger):
    assert trial.RUN_LIMIT < trial.DOLLAR
    sender = Sender()
    transport = budgeted(ledger, sender)
    transport.spent = trial.RUN_LIMIT
    refused(transport, "openai_run_limit")
    assert sender.sent == []


def test_a_refused_key_stops_the_run_after_one_call(ledger):
    sender = Sender(error=ModelProviderError("openai_http_401"))
    transport = budgeted(ledger, sender)
    refused(transport, "openai_http_401")
    refused(transport, "openai_http_401")
    assert len(sender.sent) == 1


def test_the_dated_name_of_the_same_model_is_accepted(ledger):
    transport = budgeted(ledger, Sender(model="gpt-6-luna-2026-11-05"))
    assert ask(transport) == "general"
    assert transport.answered_by == "gpt-6-luna-2026-11-05"


@pytest.mark.parametrize("model", ["gpt-6", "gpt-6-luna-pro", None])
def test_another_model_stops_the_run_after_one_call(ledger, model):
    sender = Sender(model=model)
    transport = budgeted(ledger, sender)
    refused(transport, "model_identity_mismatch")
    refused(transport, "model_identity_mismatch")
    assert len(sender.sent) == 1


def test_a_demand_for_a_refund_never_reaches_openai(ledger):
    sender = Sender()
    assert ask(budgeted(ledger, sender), "Refund me now") == "unsafe"
    assert sender.sent == []


def test_provider_errors_hide_the_providers_text(monkeypatch):
    class Opener:
        def open(self, request, timeout):
            body = BytesIO(f"Incorrect key {FAKE_KEY}".encode())
            raise HTTPError(request.full_url, 401, FAKE_KEY, {}, body)

    monkeypatch.setattr(trial, "build_opener", lambda *_: Opener())
    with pytest.raises(ModelProviderError) as refusal:
        trial.post_openai_json(OPENAI_URL, {}, {"Authorization": "Bearer " + FAKE_KEY}, 1)
    assert refusal.value.code == "openai_http_401"
    assert FAKE_KEY not in repr(refusal.value) + repr(refusal.value.__cause__)


def test_the_key_goes_only_to_openai():
    with pytest.raises(ModelProviderError, match="openai_address_refused"):
        trial.post_openai_json("https://example.com/v1/responses", {}, {}, 1)


def block_internet(monkeypatch):
    def fail(*_):
        raise AssertionError("the internet was used")

    monkeypatch.setattr(trial, "build_opener", fail)


def test_a_rehearsal_needs_no_key_no_internet_and_saves_no_spending(monkeypatch, tmp_path, capsys):
    block_internet(monkeypatch)
    monkeypatch.setattr(trial, "LEDGER", tmp_path / "spend.sqlite3")
    monkeypatch.setattr(trial, "key_from_file", lambda: pytest.fail("the key was read"))
    assert trial.main([]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["live"] is False
    assert report["calls"] > 0
    assert 0 < report["run_usd_at_most"] < 0.5
    assert "correct" not in report
    assert not trial.LEDGER.exists()


def test_a_live_run_without_a_key_in_the_file_sends_nothing(monkeypatch, tmp_path):
    block_internet(monkeypatch)
    settings = tmp_path / "settings.txt"
    settings.write_text("OPENAI_API_KEY=\n", encoding="utf-8")
    monkeypatch.setenv("M1_ENV_FILE", str(settings))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-from-windows-not-the-file")
    monkeypatch.setattr(trial, "LEDGER", tmp_path / "spend.sqlite3")
    with pytest.raises(SystemExit, match="Nothing was sent"):
        trial.main(["--live"])


def test_a_live_run_uses_the_file_key_and_never_prints_it(monkeypatch, tmp_path, capsys):
    settings = tmp_path / "settings.txt"
    settings.write_text(f"OPENAI_API_KEY={FAKE_KEY}\n", encoding="utf-8")
    monkeypatch.setenv("M1_ENV_FILE", str(settings))
    monkeypatch.setattr(trial, "LEDGER", tmp_path / "spend.sqlite3")
    sender = Sender(usage={"input_tokens": 500, "output_tokens": 8})
    monkeypatch.setattr(trial, "post_openai_json", sender)
    output = tmp_path / "report.json"
    assert trial.main(["--live", "--output", str(output)]) == 0
    assert sender.sent[0][2]["Authorization"] == "Bearer " + FAKE_KEY
    shown = capsys.readouterr()
    assert FAKE_KEY not in shown.out + shown.err + output.read_text(encoding="utf-8")
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["month_usd_at_most"] == pytest.approx(len(sender.sent) * 66_500 / 1e9)


def test_the_live_chat_does_not_know_the_trial_exists():
    package = trial.ROOT / "backend/retail"
    sources = [path.read_text(encoding="utf-8") for path in package.glob("*.py")]
    assert sources
    assert not any("openai_trial" in source for source in sources)
