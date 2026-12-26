import argparse
import json
from pathlib import Path

from dotenv import dotenv_values
from retail.database import make_engine
from sqlalchemy import inspect
from sqlalchemy.engine import make_url

from scripts.m2.prepare_local import snapshot

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=["FINAL", "RELEASE"], default="FINAL")
    args = parser.parse_args()
    before = json.loads(
        (
            ROOT
            / "docs/engineering/hybrid_ai_2026_11_24/evidence/DATABASE_START_READY.json"
        ).read_text(encoding="utf-8")
    )
    assert before["status"] == "PASS" and before["table_count"] == 25
    raw = dotenv_values(ROOT / ".local/m1.env")["MIGRATION_DATABASE_URL"]
    url = make_url(raw)
    assert (url.host, url.port, url.database, url.username) == (
        "127.0.0.1",
        55432,
        "retail_m1_dev",
        "m1_migrator",
    ) and not url.query
    engine = make_engine(raw)
    try:
        tables = sorted(inspect(engine).get_table_names())
    finally:
        engine.dispose()
    assert set(tables) == set(before["tables"])
    current = snapshot(raw, tables)
    assert current == before["tables"]
    report = {
        "status": "PASS",
        "mode": "read_only_existing_dev",
        "date": "2026-11-24",
        "table_count": len(tables),
        "all_25_start_end_fingerprints_identical": True,
        "tables": current,
        "policy_rows": current["policy_versions"]["rows"],
        "image_rows": current["product_images"]["rows"],
        "migration_revision": before["migration_revision"],
        "source_archive_rows": current["source_records"]["rows"],
        "scope": "Read-only checkpoint comparison including image metadata, all business/support/auth/policy tables and Alembic; no raw rows or credentials exported",
    }
    assert report["policy_rows"] == 0 and report["image_rows"] == 18
    target = ROOT / f"qa/hybrid_ai_2026_11_24/evidence/DATABASE_STATE_{args.stage}.json"
    with target.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    print(
        json.dumps(
            {
                "status": "PASS",
                "protected_tables": len(tables),
                "all_unchanged": True,
                "policy_rows": report["policy_rows"],
                "image_rows": report["image_rows"],
            }
        )
    )


if __name__ == "__main__":
    main()
