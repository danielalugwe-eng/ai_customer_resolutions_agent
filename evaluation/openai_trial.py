"""Controlled OpenAI comparison on the invented practice questions. Never used by the live chat.

    python -m evaluation.openai_trial                 # rehearsal: free, no key, no internet
    python -m evaluation.openai_trial --live          # paid: needs OPENAI_API_KEY in backend/.env

Every call reserves its highest possible price first. A call that could pass a limit is not sent.
"""

import argparse
import json
import os
import re
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from http.client import HTTPException
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from dotenv import dotenv_values
from pydantic import SecretStr
from retail.errors import ModelProviderError
from retail.model_providers import OPENAI_URL, ModelRuntime, NoRedirect, Transport

from evaluation.intent_exam import LIMITS, QUESTIONS, exam_settings, take_exam

ROOT = Path(__file__).resolve().parents[1]
LEDGER = Path(__file__).with_name("openai_spend.sqlite3")
MODEL = "gpt-6-luna"
# Billionths of a dollar per token, from developers.openai.com/api/docs/pricing on 2026-12-24.
# All input is counted at the cache-write price ($0.125 a million), the dearest short-input rate.
INPUT_NANO_USD = 125
OUTPUT_NANO_USD = 500
DOLLAR = 1_000_000_000
MONTH_LIMIT = DOLLAR
RUN_LIMIT = DOLLAR // 2
# A token is at least one byte. This covers what the provider may add around the request.
EXTRA_INPUT_TOKENS = 1000
RESPONSE_LIMIT_BYTES = 65536


class Ledger:
    """What this computer has spent or reserved. A reservation stays if the real price is unknown."""

    def __init__(self, path: Path | str) -> None:
        self.db = sqlite3.connect(path, isolation_level=None, timeout=10)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS calls"
            " (id INTEGER PRIMARY KEY, month TEXT NOT NULL, nano_usd INTEGER NOT NULL)"
        )

    def close(self) -> None:
        self.db.close()

    def month_total(self, month: str) -> int:
        query = "SELECT COALESCE(SUM(nano_usd), 0) FROM calls WHERE month = ?"
        return self.db.execute(query, (month,)).fetchone()[0]

    def reserve(self, month: str, nano_usd: int) -> int:
        # IMMEDIATE takes the write lock first, so two runs cannot both use the last cents.
        self.db.execute("BEGIN IMMEDIATE")
        try:
            if self.month_total(month) + nano_usd > MONTH_LIMIT:
                raise ModelProviderError("openai_month_limit")
            row = self.db.execute(
                "INSERT INTO calls (month, nano_usd) VALUES (?, ?)", (month, nano_usd)
            ).lastrowid
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        assert row is not None
        return row

    def settle(self, row: int, nano_usd: int) -> None:
        self.db.execute("UPDATE calls SET nano_usd = ? WHERE id = ?", (nano_usd, row))


def highest_price(payload: dict[str, Any]) -> int:
    input_tokens = len(json.dumps(payload).encode()) + EXTRA_INPUT_TOKENS
    return input_tokens * INPUT_NANO_USD + payload["max_output_tokens"] * OUTPUT_NANO_USD


def reported_price(result: dict[str, Any]) -> int | None:
    usage = result.get("usage")
    if not isinstance(usage, dict):
        return None
    counts = [usage.get("input_tokens"), usage.get("output_tokens")]
    if not all(type(count) is int and count >= 0 for count in counts):
        return None
    return counts[0] * INPUT_NANO_USD + counts[1] * OUTPUT_NANO_USD


class BudgetedTransport:
    """Puts the spending limits in front of whatever really sends the request."""

    def __init__(self, ledger: Ledger, send: Transport, now: Callable[[], datetime]) -> None:
        self.ledger, self.send, self.now = ledger, send, now
        self.calls = self.spent = 0
        self.stopped: str | None = None
        self.answered_by: str | None = None

    def __call__(
        self, url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float
    ) -> dict[str, Any]:
        if self.stopped:
            raise ModelProviderError(self.stopped)
        # Sorting into ten labels needs no reasoning, and hidden reasoning is billed as output.
        payload = payload | {"reasoning": {"effort": "none"}}
        price = highest_price(payload)
        try:
            if self.spent + price > RUN_LIMIT:
                raise ModelProviderError("openai_run_limit")
            row = self.ledger.reserve(self.now().strftime("%Y-%m"), price)
            self.calls += 1
            self.spent += price
            result = self.send(url, payload, headers, timeout)
        except ModelProviderError as error:
            # A refused key or an empty budget will not improve during this run.
            if not error.retryable:
                self.stopped = error.code
            raise
        actual = reported_price(result)
        if actual is not None:
            self.ledger.settle(row, actual)
            self.spent += actual - price
        # OpenAI may answer with the dated name of the same model. Any other model ends the run.
        self.answered_by = str(result.get("model"))[:80]
        if not re.fullmatch(re.escape(MODEL) + r"(-\d{4}-\d{2}-\d{2})?", self.answered_by):
            self.stopped = "model_identity_mismatch"
            raise ModelProviderError(self.stopped)
        return result | {"model": MODEL}


def post_openai_json(
    url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float
) -> dict[str, Any]:
    if url != OPENAI_URL:
        raise ModelProviderError("openai_address_refused")
    request = Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
    opener = build_opener(ProxyHandler({}), NoRedirect())
    try:
        with opener.open(request, timeout=timeout) as response:
            raw = response.read(RESPONSE_LIMIT_BYTES + 1)
        if len(raw) > RESPONSE_LIMIT_BYTES:
            raise ModelProviderError("model_response_limit")
        result = json.loads(raw)
    except HTTPError as error:
        # Only the number: the provider's text can repeat part of the key.
        raise ModelProviderError(f"openai_http_{error.code}", retryable=error.code >= 500) from None
    except (URLError, OSError, HTTPException):
        raise ModelProviderError("model_unavailable", retryable=True) from None
    except (ValueError, RecursionError):
        raise ModelProviderError("model_invalid_json") from None
    if not isinstance(result, dict):
        raise ModelProviderError("model_response_shape")
    return result


def rehearse(
    url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float
) -> dict[str, Any]:
    """An invented reply without token counts, so each reservation stays at its highest price."""
    text = {"type": "output_text", "text": json.dumps({"intent": "general"})}
    return {
        "status": "completed",
        "model": payload["model"],
        "output": [{"type": "message", "role": "assistant", "content": [text]}],
    }


def key_from_file() -> SecretStr:
    """Only the settings file counts: a Windows variable could hold another account's key."""
    path = Path(os.environ.get("M1_ENV_FILE", ROOT / "backend/.env"))
    key = (dotenv_values(path, interpolate=False).get("OPENAI_API_KEY") or "").strip()
    if not key:
        raise SystemExit(
            "OPENAI_API_KEY is empty or missing in the settings file. Nothing was sent."
        )
    return SecretStr(key)


def trial_runtime(key: SecretStr, transport: Transport) -> ModelRuntime:
    settings = exam_settings("rules").model_copy(
        update={
            "support_model_mode": "openai",
            "openai_model": MODEL,
            "openai_model_allowlist": [MODEL],
            "openai_api_key": key,
        }
    )
    return ModelRuntime(settings, transport)


def dollars(nano_usd: int) -> float:
    return round(nano_usd / DOLLAR, 6)


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="send the questions to OpenAI and pay")
    parser.add_argument("--split", choices=["tuning", "check"], default="check")
    parser.add_argument("--output", type=Path)
    options = parser.parse_args(arguments)
    if options.output and options.output.exists():
        raise SystemExit("The output file already exists. Nothing was sent.")
    questions = [
        question
        for question in json.loads(QUESTIONS.read_bytes())["questions"]
        if question["split"] == options.split
    ]
    key = key_from_file() if options.live else SecretStr("rehearsal-only")
    with closing(Ledger(LEDGER if options.live else ":memory:")) as ledger:
        transport = BudgetedTransport(
            ledger, post_openai_json if options.live else rehearse, lambda: datetime.now(UTC)
        )
        exam = take_exam(trial_runtime(key, transport), questions)
        report = {
            "live": options.live,
            "model": MODEL,
            "answered_by": transport.answered_by,
            "split": options.split,
            "limits": LIMITS,
            "calls": transport.calls,
            "run_usd_at_most": dollars(transport.spent),
            "month_usd_at_most": dollars(ledger.month_total(f"{datetime.now(UTC):%Y-%m}")),
        }
    # The rehearsal's answers are invented, so its score would mislead.
    report |= exam if options.live else {"complete": exam["complete"]}
    text = json.dumps(report, indent=2)
    print(text)
    if options.output:
        options.output.write_text(text + "\n", encoding="utf-8")
    return 0 if exam["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
