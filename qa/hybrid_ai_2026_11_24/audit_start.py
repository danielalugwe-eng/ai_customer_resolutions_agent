"""Verify historical results and capture read-only starting database fingerprints."""

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError

from scripts.m2.prepare_local import snapshot

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs/engineering/hybrid_ai_2026_11_24/evidence"


def main() -> None:
    history = ROOT / "qa/image_policy_finalization_2026_11_22/evidence"
    cases = []
    for label, expected in [
        ("API_IMAGES_04", 7),
        ("M1_REGRESSION", 47),
        ("M2_REGRESSION", 34),
        ("BROWSER_ISOLATED_02", 1),
    ]:
        receipt = json.loads((history / (label + ".json")).read_text(encoding="utf-8"))
        assert receipt["exit_code"] == 0
        tree = ET.parse(history / (label + ".xml"))
        suites = list(tree.getroot().iter("testsuite"))
        counts = {
            key: sum(int(row.attrib.get(key, 0)) for row in suites)
            for key in ["tests", "errors", "failures", "skipped"]
        }
        assert counts == {"tests": expected, "errors": 0, "failures": 0, "skipped": 0}
        cases.append(
            {
                "label": label,
                **counts,
                "command": receipt["command"],
                "xml_sha256": hashlib.sha256(
                    (history / (label + ".xml")).read_bytes()
                ).hexdigest(),
            }
        )
    front_receipt = json.loads(
        (history / "FRONTEND_REGRESSION.json").read_text(encoding="utf-8")
    )
    front_output = (history / "FRONTEND_REGRESSION.txt").read_text(encoding="utf-8")
    assert front_receipt["exit_code"] == 0 and re.search(
        r"Tests\s+33 passed \(33\)", front_output
    )
    cases.append(
        {
            "label": "FRONTEND_REGRESSION",
            "tests": 33,
            "command": front_receipt["command"],
            "output_sha256": hashlib.sha256(front_output.encode()).hexdigest(),
        }
    )
    for name in ["BROWSER_RESULTS", "LIVE_PUBLIC_BROWSER_RESULTS"]:
        report = json.loads((history / (name + ".json")).read_text(encoding="utf-8"))
        assert (
            report["status"] == "PASS" and len(set(report["inspected_subjects"])) == 10
        )
        assert all(
            report[key] == []
            for key in [
                "console_errors",
                "page_errors",
                "broken_images",
                "request_failures",
                "http_errors",
            ]
        )
        assert all((ROOT / path).is_file() for path in report["screenshots"])
    total = sum(row["tests"] for row in cases)
    assert total == 122
    historical = {
        "status": "PASS",
        "historical_date": "2026-11-22",
        "verified_on": "2026-11-24",
        "independent_tests": total,
        "separate_public_browser": "PASS",
        "cases": cases,
        "limitation": "Verification of preserved executed evidence; not a fresh regression run",
    }
    with (EVIDENCE / "HISTORICAL_122_VERIFICATION.json").open(
        "x", encoding="utf-8"
    ) as stream:
        json.dump(historical, stream, indent=2)
        stream.write("\n")
    raw_url = dotenv_values(ROOT / ".local/m1.env")["MIGRATION_DATABASE_URL"]
    url = make_url(raw_url)
    assert (url.host, url.port, url.database, url.username) == (
        "127.0.0.1",
        55432,
        "retail_m1_dev",
        "m1_migrator",
    ) and not url.query
    engine = create_engine(
        url, connect_args={"connect_timeout": 3}, hide_parameters=True
    )
    try:
        with engine.connect() as connection:
            connection.execute(text("SET TRANSACTION READ ONLY"))
            revision = connection.scalar(
                text("SELECT version_num FROM alembic_version")
            )
        tables = sorted(inspect(engine).get_table_names())
        fingerprints = snapshot(raw_url, tables)
        database = {
            "status": "PASS",
            "date": "2026-11-24",
            "mode": "read_only_existing_dev",
            "migration_revision": revision,
            "tables": fingerprints,
            "table_count": len(tables),
            "limitation": "Starting state only; no database mutation or reset performed",
        }
    except OperationalError as error:
        database = {
            "status": "NOT_TESTED",
            "date": "2026-11-24",
            "mode": "read_only_existing_dev",
            "error_type": type(error).__name__,
            "limitation": "Loopback PostgreSQL connection unavailable; no state or migration claim; credentials and exception text intentionally excluded",
        }
    finally:
        engine.dispose()
    with (EVIDENCE / "DATABASE_START.json").open("x", encoding="utf-8") as stream:
        json.dump(database, stream, indent=2)
        stream.write("\n")
    print(
        json.dumps(
            {
                "historical_status": historical["status"],
                "historical_independent_tests": total,
                "database_status": database["status"],
                "database_tables": database.get("table_count"),
            }
        )
    )


if __name__ == "__main__":
    main()
