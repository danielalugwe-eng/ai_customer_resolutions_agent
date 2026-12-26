"""Read-only final dev fingerprints; never print private configuration or rows."""

import hashlib
import json
import sys
from pathlib import Path
from uuid import UUID

from dotenv import dotenv_values
from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

from retail.database import make_engine  # noqa: E402

from scripts.m2.prepare_local import snapshot  # noqa: E402


def main() -> None:
    receipt = json.loads(
        (
            ROOT
            / "docs/engineering/image_policy_finalization_2026_11_22/evidence/LIVE_IMAGE_UPDATE.json"
        ).read_text(encoding="utf-8")
    )
    raw_url = dotenv_values(ROOT / ".local/m1.env")["MIGRATION_DATABASE_URL"]
    url = make_url(raw_url)
    assert (url.host, url.port, url.database, url.username) == (
        "127.0.0.1",
        55432,
        "retail_m1_dev",
        "m1_migrator",
    ) and not url.query
    protected = sorted(receipt["protected_tables_after"])
    assert len(protected) == 24 and "product_images" not in protected
    current = snapshot(raw_url, protected)
    assert current == receipt["protected_tables_after"]
    review_path = ROOT / receipt["review"]
    assert hashlib.sha256(review_path.read_bytes()).hexdigest() == receipt["review_sha256"]
    review = {
        row["subject_id"]: row
        for row in json.loads(review_path.read_text(encoding="utf-8"))["subjects"]
    }
    backup_path = ROOT / receipt["image_metadata_backup"]
    assert (
        hashlib.sha256(backup_path.read_bytes()).hexdigest()
        == receipt["image_metadata_backup_sha256"]
    )
    before = {row["subject_id"]: row for row in json.loads(backup_path.read_text(encoding="utf-8"))}
    engine = make_engine(raw_url)
    try:
        assert set(inspect(engine).get_table_names()) == set(protected) | {"product_images"}
        with engine.connect() as connection:
            connection.execute(text("SET TRANSACTION READ ONLY"))
            rows = (
                connection.execute(text("SELECT * FROM product_images ORDER BY subject_id"))
                .mappings()
                .all()
            )
        assert len(rows) == len(before) == len(review) == 18
        eligible = []
        blocked = []
        for row in rows:
            record = {key: str(value) if isinstance(value, UUID) else value for key, value in row.items()}
            subject = record["subject_id"]
            approved = review[subject]
            assert (
                record["merchant_id"],
                record["product_id"],
                record["filename"],
                record["sha256"],
            ) == (
                approved["merchant_id"],
                approved["product_id"],
                approved["intended_filename"],
                approved["final_asset_sha256"],
            )
            if subject.startswith("CATIMG-"):
                assert (
                    record["eligible"]
                    and record["visual_status"] == "approved"
                    and record["rights_status"] == "verified"
                )
                assert {key for key in record if record[key] != before[subject][key]} <= {
                    "rights_status",
                    "eligible",
                    "alt_text",
                }
                eligible.append(subject)
            else:
                assert record == before[subject] and not record["eligible"]
                blocked.append(subject)
        assert len(eligible) == 10 and len(blocked) == 8
        report = {
            "status": "PASS",
            "mode": "read_only_existing_dev",
            "protected_tables": current,
            "protected_table_count": len(current),
            "non_image_state_unchanged_since_reviewed_metadata_update": True,
            "active_policy_rows": current["policy_versions"]["rows"],
            "image_rows": len(rows),
            "eligible_subjects": eligible,
            "blocked_subjects": blocked,
            "original_eight_metadata_unchanged": True,
            "ten_changes_limited_to_rights_eligibility_alt_text": True,
            "mapping_matches_pinned_overlay": True,
        }
        assert report["active_policy_rows"] == 0
        target = Path(__file__).resolve().parent / "evidence/END_STATE.json"
        target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(
            json.dumps(
                {
                    key: report[key]
                    for key in [
                        "status",
                        "protected_table_count",
                        "non_image_state_unchanged_since_reviewed_metadata_update",
                        "active_policy_rows",
                        "image_rows",
                        "original_eight_metadata_unchanged",
                    ]
                }
            )
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
