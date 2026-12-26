import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[2]


def test_five_browser_support_and_regression_journeys(qa_environment):
    for port in [18002, 15174]:
        with socket.socket() as probe:
            assert probe.connect_ex(("127.0.0.1", port)) != 0, (
                "QA port occupied; no process stopped"
            )
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"MIGRATION_DATABASE_URL", "TEST_DATABASE_URL", "TEST_MIGRATION_DATABASE_URL"}
    }
    env.update(
        M1_ENV_FILE=str(ROOT / ".local/m1-runtime.env"),
        DATABASE_URL=qa_environment["runtime_engine"].url.render_as_string(hide_password=False),
        ENVIRONMENT="test",
        COOKIE_SECURE="false",
        SIMULATION_MODE="manual",
        ALLOWED_ORIGINS=json.dumps(["http://127.0.0.1:15174"]),
    )
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as log:
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "retail.app:create_app",
                "--factory",
                "--host",
                "127.0.0.1",
                "--port",
                "18002",
                "--no-access-log",
            ],
            cwd=ROOT / "backend",
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        try:
            deadline = time.monotonic() + 45
            with httpx.Client(trust_env=False, timeout=1) as client:
                while time.monotonic() < deadline:
                    assert server.poll() is None, "Isolated QA API exited"
                    try:
                        if client.get("http://127.0.0.1:18002/api/v1/health").status_code == 200:
                            break
                    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout):
                        pass
                    time.sleep(0.1)
                else:
                    raise AssertionError("Isolated QA API did not become ready")
            result = subprocess.run(
                ["node", "qa/milestone_2/browser_support.mjs"],
                cwd=ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
                timeout=240,
            )
            (ROOT / "qa/milestone_2/evidence/BROWSER_RUN.txt").write_text(
                result.stdout + result.stderr, encoding="utf-8"
            )
            assert result.returncode == 0, result.stdout + result.stderr
            report = json.loads(
                (ROOT / "qa/milestone_2/evidence/BROWSER_RESULTS.json").read_text(encoding="utf-8")
            )
            assert report["status"] == "PASS" and len(report["journeys"]) == 5
            with qa_environment["migration_engine"].connect() as db:
                order_id = report["journeys"][0]["order_id"]
                assert (
                    db.scalar(text("SELECT total_minor FROM orders WHERE id=:id"), {"id": order_id})
                    == 5900
                )
                assert (
                    db.scalar(
                        text("SELECT count(*) FROM support_messages WHERE conversation_id=:id"),
                        {"id": report["journeys"][1]["conversation_id"]},
                    )
                    == 6
                )
                assert (
                    db.scalar(
                        text("SELECT count(*) FROM support_escalations WHERE conversation_id=:id"),
                        {"id": report["journeys"][1]["conversation_id"]},
                    )
                    == 1
                )
        finally:
            server.terminate()
            try:
                server.wait(timeout=15)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=5)
