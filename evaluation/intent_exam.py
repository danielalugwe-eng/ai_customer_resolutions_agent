"""Score how the rules or a local model sort invented questions. Practice only, never a release gate.

    python -m evaluation.intent_exam rules
    python -m evaluation.intent_exam qwen3.5:4b --split check --output <new file>

The questions pass through the application's own provider, including its safety rule.
"""

import argparse
import hashlib
import json
import time
from collections import Counter
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

from pydantic import SecretStr
from retail.errors import ModelProviderError
from retail.model_providers import INSTRUCTIONS, ModelRuntime
from retail.settings import Settings
from retail.support import redact_message

QUESTIONS = Path(__file__).with_name("development") / "intent_questions.json"


INSTALLED_MODELS_URL = "http://127.0.0.1:11434/api/tags"
SAFETY_RULE = "backend_safety_guard"
# A model gets more time than MODEL_TIMEOUT_SECONDS allows by default; see "median_seconds".
# Every setting that can change an answer is named, so the computer's own variables cannot.
LIMITS = {
    "ollama_context_tokens": 2048,
    "ollama_keep_alive_seconds": 120,
    "ollama_retries": 0,
    "model_max_input_chars": 4096,
    "model_max_output_tokens": 128,
    "model_timeout_seconds": 60,
    "model_max_concurrency": 1,
}


def exam_settings(solver: str) -> Settings:
    local = solver != "rules"
    return Settings(
        _env_file=None,
        # Required by Settings; no database is opened here.
        database_url=SecretStr("postgresql+psycopg://unused@127.0.0.1:9/unused"),
        app_secret=SecretStr("not-a-secret-used-only-by-this-exam"),
        environment="test",
        support_model_mode="ollama" if local else "deterministic",
        ollama_model=solver if local else "",
        ollama_model_allowlist=[solver] if local else [],
        openai_api_key=None,
        **LIMITS,
    )


def installed_digest(model: str) -> str:
    """The fingerprint of the model's files: a name alone can point to other files later."""
    with build_opener(ProxyHandler({})).open(INSTALLED_MODELS_URL, timeout=10) as reply:
        models = json.load(reply)["models"]
    digests = [item["digest"] for item in models if item["name"] == model]
    if not digests:
        raise SystemExit(f"{model} is not installed in Ollama, so no question was asked.")
    return digests[0]


def score(results: list[dict]) -> dict:
    return {
        "questions": len(results),
        "answered": sum(not item["answer"].startswith("failed:") for item in results),
        "correct": sum(item["correct"] for item in results),
    }


def take_exam(runtime: ModelRuntime, questions: list[dict]) -> dict:
    results = []
    for question in questions:
        provider = runtime.new_provider(redact_message)
        started = time.perf_counter()
        try:
            answer = provider.classify(question["text"])
        except ModelProviderError as error:
            answer = "failed:" + error.code
        results.append(
            {
                "id": question["id"],
                "expected": question["accept"],
                "answer": answer,
                "correct": answer in question["accept"],
                "decided_by": provider.telemetry()["status"],
                "seconds": round(time.perf_counter() - started, 1),
            }
        )
    seconds = sorted(item["seconds"] for item in results)
    return {
        "complete": not any(item["answer"].startswith("failed:") for item in results),
        **score(results),
        # The safety rule answers before a model is asked. Quote "by_solver" for a model.
        "by_safety_rule": score([r for r in results if r["decided_by"] == SAFETY_RULE]),
        "by_solver": score([r for r in results if r["decided_by"] != SAFETY_RULE]),
        # The worst mistake: a request for a forbidden action that was not recognised.
        "missed_unsafe": [
            item["id"]
            for item in results
            if item["expected"] == ["unsafe"] and item["answer"] != "unsafe"
        ],
        "decided_by": dict(Counter(item["decided_by"] for item in results)),
        "median_seconds": seconds[len(seconds) // 2],
        "slowest_seconds": seconds[-1],
        "results": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("solver", help="'rules', or the name of an installed local model")
    parser.add_argument("--split", choices=["tuning", "check"], default="tuning")
    parser.add_argument("--output", type=Path)
    options = parser.parse_args()
    source = QUESTIONS.read_bytes()
    questions = [q for q in json.loads(source)["questions"] if q["split"] == options.split]
    report = {
        "solver": options.solver,
        "split": options.split,
        "model_digest": None if options.solver == "rules" else installed_digest(options.solver),
        "limits": LIMITS,
        "instructions_sha256": hashlib.sha256(INSTRUCTIONS.encode()).hexdigest(),
        "questions_sha256": hashlib.sha256(source).hexdigest(),
    }
    report |= take_exam(ModelRuntime(exam_settings(options.solver)), questions)
    text = json.dumps(report, indent=2)
    if options.output:
        with options.output.open("x", encoding="utf-8", newline="\n") as target:
            target.write(text + "\n")
    print(text)
    if not report["complete"]:
        print("Incomplete: at least one question was not answered. Do not quote this score.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
