import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from conftest import ROOT
from sqlalchemy import text


def test_five_real_browser_journeys_and_database_state(qa_environment):
    evidence = Path(__file__).parent / "evidence"
    with socket.socket() as probe:
        assert probe.connect_ex(("127.0.0.1", 18001)) != 0, (
            "QA port 18001 is already in use; no existing process was stopped."
        )
    engine = qa_environment["migration_engine"]
    sneaker_id = "a7768b01-1692-5ee8-99f3-20834224c4c6"
    mouse_id = "d38d2048-fbb0-56f6-8077-0bba97c2f29a"
    with engine.begin() as db:
        sneaker_before = db.execute(
            text("SELECT on_hand FROM inventory WHERE variant_id=:id"), {"id": sneaker_id}
        ).scalar_one()
        mouse_before = db.execute(
            text("SELECT on_hand FROM inventory WHERE variant_id=:id"), {"id": mouse_id}
        ).scalar_one()
        db.execute(text("UPDATE inventory SET on_hand=1 WHERE variant_id=:id"), {"id": mouse_id})
    environment = dict(
        {
            key: value
            for key, value in os.environ.items()
            if key
            not in {"MIGRATION_DATABASE_URL", "TEST_DATABASE_URL", "TEST_MIGRATION_DATABASE_URL"}
        },
        M1_ENV_FILE=str(ROOT / ".local/m1-runtime.env"),
        DATABASE_URL=qa_environment["runtime_engine"].url.render_as_string(hide_password=False),
        ENVIRONMENT="test",
        COOKIE_SECURE="false",
        SIMULATION_MODE="manual",
        ALLOWED_ORIGINS=json.dumps(["http://127.0.0.1:15173"]),
    )
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as output:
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
                "18001",
            ],
            cwd=ROOT / "backend",
            env=environment,
            stdout=output,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        try:
            deadline = time.monotonic() + 30
            with httpx.Client(trust_env=False, timeout=1) as health:
                while time.monotonic() < deadline:
                    assert server.poll() is None, "Isolated QA backend exited during startup."
                    try:
                        if health.get("http://127.0.0.1:18001/api/v1/health").status_code == 200:
                            break
                    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout):
                        pass
                    time.sleep(0.1)
                else:
                    raise AssertionError("Isolated QA backend did not become healthy.")
            result = subprocess.run(
                ["node", "qa/milestone_1/browser_journeys.mjs"],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=240,
            )
            (evidence / "BROWSER_RUN.txt").write_text(
                result.stdout + result.stderr, encoding="utf-8"
            )
            assert result.returncode == 0, result.stdout + result.stderr
            report = json.loads((evidence / "BROWSER_RESULTS.json").read_text(encoding="utf-8"))
            assert report["status"] == "PASS"
            assert [row["journey"] for row in report["journeys"]] == [1, 2, 3, 4, 5]
            successful = report["journeys"][0]
            failed = report["journeys"][1]
            concurrent = report["journeys"][4]
            with engine.connect() as db:
                assert (
                    db.execute(
                        text("SELECT on_hand FROM inventory WHERE variant_id=:id"),
                        {"id": sneaker_id},
                    ).scalar_one()
                    == sneaker_before - 1
                )
                assert (
                    db.execute(
                        text("SELECT on_hand FROM inventory WHERE variant_id=:id"), {"id": mouse_id}
                    ).scalar_one()
                    == 0
                )
                assert (
                    db.execute(
                        text("SELECT count(*) FROM orders WHERE customer_id=:id"),
                        {"id": successful["customer_id"]},
                    ).scalar_one()
                    == 1
                )
                assert (
                    db.execute(
                        text(
                            "SELECT count(*) FROM payments WHERE order_id=:id AND status='captured' AND provider='simulation' AND amount_minor=5900"
                        ),
                        {"id": successful["order_id"]},
                    ).scalar_one()
                    == 1
                )
                assert (
                    db.execute(
                        text(
                            "SELECT count(*) FROM order_items WHERE order_id=:id AND variant_id=:variant AND quantity=1 AND unit_price_minor=5900"
                        ),
                        {"id": successful["order_id"], "variant": sneaker_id},
                    ).scalar_one()
                    == 1
                )
                assert (
                    db.execute(
                        text(
                            "SELECT count(*) FROM payments WHERE checkout_id=:id AND status='failed' AND order_id IS NULL"
                        ),
                        {"id": failed["operation_id"]},
                    ).scalar_one()
                    == 1
                )
                assert (
                    sum(
                        db.execute(
                            text("SELECT count(*) FROM orders WHERE customer_id=:id"),
                            {"id": customer},
                        ).scalar_one()
                        for customer in concurrent["customer_ids"]
                    )
                    == 1
                )
            report["independent_database_verification"] = {
                "successful_order_captured_payment_and_eu42_pair": "PASS",
                "sneaker_inventory_decreased_once_despite_replay_and_failed_attempt": "PASS",
                "failed_payment_has_no_order": "PASS",
                "last_unit_two_customers_one_order_and_stock_zero": "PASS",
                "fixture": "Isolated qa_m1_<UUID> schema in retail_m1_test; approved JSON unchanged",
            }
            (evidence / "BROWSER_RESULTS.json").write_text(
                json.dumps(report, indent=2) + "\n", encoding="utf-8"
            )
        finally:
            server.terminate()
            server.wait(timeout=15)
            with engine.begin() as db:
                db.execute(
                    text("UPDATE inventory SET on_hand=:stock WHERE variant_id=:id"),
                    {"stock": mouse_before, "id": mouse_id},
                )
