"""Many shoppers at once, against the real API on the SQLite stand-in. No real model is used.

    backend/.venv/Scripts/python.exe -B -X utf8 -m qa.session_017.load_probe <result.json>

It starts its own server on port 18125. SQLite writes one at a time, so the numbers describe the
application on this computer, not PostgreSQL or a hosting provider.
"""

import json
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
PORT = 18125
ORIGIN = "http://127.0.0.1:5173"
BASE = "/api/v1/merchants/juniper"
MODEL = "qwen3.5:4b"
MODEL_SECONDS = 2.0
READ_SECONDS = 6


def serve(mode: str) -> None:
    sys.path.insert(0, str(ROOT / "backend"))
    import uvicorn
    from qa.session_005 import standin

    from retail import model_providers

    settings = standin.standin_settings

    def chosen(inspector, origins):
        return settings(inspector, origins).model_copy(
            update={
                "support_model_mode": mode,
                "ollama_model": MODEL,
                "ollama_model_allowlist": [MODEL],
            }
        )

    def pretend(url, payload, headers, timeout):
        time.sleep(MODEL_SECONDS)
        return {
            "model": MODEL,
            "done": True,
            "done_reason": "stop",
            "message": {"content": '{"intent":"order"}'},
        }

    standin.standin_settings = chosen
    model_providers.post_local_json = pretend
    with tempfile.TemporaryDirectory(prefix="load-", ignore_cleanup_errors=True) as folder:
        app, _ = standin.standin_app(Path(folder) / "load.db", False, [ORIGIN])
        uvicorn.run(app, host="127.0.0.1", port=PORT, access_log=False, log_level="error")


class Visitor:
    def __init__(self, number: int):
        import httpx

        # Sign-up tries are limited per address, so every visitor gets an own loopback address.
        self.http = httpx.Client(
            base_url=f"http://127.0.0.1:{PORT}",
            transport=httpx.HTTPTransport(local_address=f"127.0.1.{number + 1}"),
            headers={"Origin": ORIGIN},
            timeout=90,
        )
        self.token(self.http.get(BASE + "/auth/csrf"))
        self.token(
            self.http.post(
                BASE + "/auth/register",
                json={
                    "email": f"load-{uuid4().hex}@example.com",
                    "password": "Fictional-load-passphrase-1!",
                    "display_name": "Load visitor",
                },
            )
        )

    def token(self, response):
        response.raise_for_status()
        self.http.headers["X-CSRF-Token"] = response.json()["csrf_token"]

    def ask(self, text="Where is my order?"):
        chat = self.http.post(BASE + "/support/conversations", json={"subject": "Load"})
        if chat.status_code != 201:
            return chat.status_code, "no conversation"
        reply = self.http.post(
            f"{BASE}/support/conversations/{chat.json()['id']}/messages",
            json={"content": text, "request_id": str(uuid4())},
        )
        body = reply.json()
        return reply.status_code, body.get("status") or body.get("error", {}).get("code", "error")


def percentiles(seconds):
    if not seconds:
        return {}
    ranked = sorted(seconds)
    at = lambda share: round(1000 * ranked[min(len(ranked) - 1, int(share * len(ranked)))])  # noqa: E731
    return {
        "middle_ms": round(1000 * statistics.median(ranked)),
        "p95_ms": at(0.95),
        "max_ms": at(1),
    }


def together(visitors, work, seconds):
    """Everybody works at once until the time is over. Each request is timed."""
    times, outcomes, lock = [], Counter(), threading.Lock()
    start = threading.Barrier(len(visitors))

    def run(visitor):
        start.wait()
        end = time.perf_counter() + seconds
        while time.perf_counter() < end:
            began = time.perf_counter()
            try:
                outcome = work(visitor)
            except Exception as error:  # a broken connection is a result here
                outcome = type(error).__name__
            with lock:
                times.append(time.perf_counter() - began)
                outcomes[str(outcome)] += 1

    began = time.perf_counter()
    with ThreadPoolExecutor(len(visitors)) as pool:
        list(pool.map(run, visitors))
    return {
        "together": len(visitors),
        "requests": len(times),
        "per_second": round(len(times) / (time.perf_counter() - began), 1),
        **percentiles(times),
        "outcomes": dict(outcomes),
    }


class Server:
    def __init__(self, mode):
        self.mode = mode

    def __enter__(self):
        import httpx

        self.process = subprocess.Popen(
            [
                sys.executable,
                "-B",
                "-X",
                "utf8",
                "-m",
                "qa.session_017.load_probe",
                "serve",
                self.mode,
            ],
            cwd=ROOT,
        )
        for _ in range(120):
            try:
                if httpx.get(f"http://127.0.0.1:{PORT}/api/v1/health").status_code == 200:
                    return self
            except httpx.TransportError:
                time.sleep(0.25)
        raise RuntimeError("The server did not start")

    def __exit__(self, *_):
        self.process.terminate()
        self.process.wait(15)


def main(target: str) -> None:
    pages = ["/products", "/cart", "/orders", "/support/conversations"]
    result = {"model_seconds": MODEL_SECONDS, "browse": [], "chat_rules": [], "chat_model": []}

    def show(kind, row):
        result[kind].append(row)
        print(kind, json.dumps(row), flush=True)

    def browse(visitor):
        visitor.turn = getattr(visitor, "turn", -1) + 1
        return visitor.http.get(BASE + pages[visitor.turn % len(pages)]).status_code

    with Server("deterministic"):
        people = [Visitor(number) for number in range(80)]
        together(people[:2], browse, 1)
        for count in (1, 5, 10, 20, 40, 80):
            show("browse", together(people[:count], browse, READ_SECONDS))
        for count in (1, 5, 10, 20, 40):
            show("chat_rules", together(people[:count], lambda v: v.ask(), READ_SECONDS))
    with Server("ollama"):
        people = [Visitor(number) for number in range(12)]
        for count in (1, 2, 5, 10):
            show("chat_model", together(people[:count], lambda v: v.ask(), 0.01))
    Path(target).write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1] == "serve":
        serve(sys.argv[2])
    else:
        main(sys.argv[1])
