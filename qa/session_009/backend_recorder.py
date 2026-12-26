"""Records each test's requests and replies as evidence, without passwords, tokens or cookies.

Nothing is written unless M9_BACKEND_EVIDENCE names the output file, so a partial run
never replaces the evidence of a full run.
"""

import functools
import json
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

BODY_LIMIT = 700
SECRET_FIELDS = re.compile(r'("(?:password|csrf_token)"\s*:\s*)"(?:[^"\\]|\\.)*"')

results: list[dict] = []
succeeded: set[tuple[str, str]] = set()
_calls: list[dict] = []


def _readable(raw: bytes) -> str:
    text = SECRET_FIELDS.sub(r'\1"[removed]"', raw.decode("utf-8", "replace"))
    return text if len(text) <= BODY_LIMIT else text[:BODY_LIMIT] + f"... [{len(text)} characters]"


def watch(client):
    """Record every reply this client receives from now on."""

    def record(response):
        response.read()
        request = response.request
        binary = response.headers.get("content-type", "").startswith("image/")
        call = {
            "method": request.method,
            "path": request.url.raw_path.decode("ascii"),
            "body": _readable(request.content),
            "status": response.status_code,
            "reply": f"[{len(response.content)} bytes]" if binary else _readable(response.content),
        }
        if "idempotency-key" in request.headers:
            call["idempotency_key"] = request.headers["idempotency-key"]
        _calls.append(call)
        if response.is_success:
            succeeded.add((request.method, request.url.path))

    client.event_hooks["response"].append(record)
    return client


def case(identifier: str, objective: str, expected: str):
    """Give a test its scenario ID and record what happened when it ran."""

    def wrap(test):
        @functools.wraps(test)
        def run(*args, **kwargs):
            _calls.clear()
            entry = {
                "id": identifier,
                "test": test.__name__,
                "variation": os.environ.get("PYTEST_CURRENT_TEST", "").partition("[")[2][:-8],
                "objective": objective,
                "expected": expected,
                "at": datetime.now(UTC).isoformat(),
            }
            try:
                test(*args, **kwargs)
                entry.update(result="PASS", actual="As expected")
            except BaseException as error:
                message = str(error).splitlines()[0] if str(error) else ""
                entry.update(result="FAIL", actual=f"{type(error).__name__}: {message}"[:400])
                raise
            finally:
                # Threads may still append, so keep a copy.
                entry["request_count"] = len(_calls)
                entry["requests"] = _calls[-12:]
                results.append(entry)

        run.case_id = identifier
        return run

    return wrap


def save() -> None:
    target = os.environ.get("M9_BACKEND_EVIDENCE")
    if not target:
        return
    content = {
        "suite": "qa/session_009/test_backend_api.py",
        "database": "temporary SQLite stand-in, not PostgreSQL",
        "written_at": datetime.now(UTC).isoformat(),
        "python": sys.version.split()[0],
        "note": "Passwords, CSRF tokens and cookies are removed. The last 12 requests of each test are kept.",
        "passed": sum(row["result"] == "PASS" for row in results),
        "failed": sum(row["result"] == "FAIL" for row in results),
        "cases": results,
    }
    path = Path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content, indent=1, ensure_ascii=False), encoding="utf-8")
