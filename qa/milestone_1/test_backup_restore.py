import hashlib
import json
import os
import re
import subprocess
import sys

from conftest import ROOT
from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


def test_backup_identity_and_independently_restored_catalogue():
    receipt = json.loads(
        (ROOT / "docs/engineering/m1/evidence/BACKUP_RESTORE.json").read_text(encoding="utf-8")
    )
    backup = (ROOT / receipt["backup_file"]).resolve()
    assert backup.parent == (ROOT / ".local/backups").resolve()
    assert hashlib.sha256(backup.read_bytes()).hexdigest() == receipt["backup_sha256"]
    assert re.fullmatch(r"retail_m1_restore_[a-f0-9]{12}", receipt["restored_database"])
    env_file = os.environ.get("M1_ENV_FILE", str(ROOT / ".local/m1.env"))
    values = dotenv_values(env_file)
    url = make_url(values["MIGRATION_DATABASE_URL"]).set(database=receipt["restored_database"])
    engine = create_engine(url, hide_parameters=True)
    expected = json.loads(
        (ROOT / "data/synthetic/retail_catalogue_18.json").read_text(encoding="utf-8")
    )["tables"]
    try:
        with engine.connect() as db:
            archive = {
                str(row["id"]): row["record"]
                for row in db.execute(text("SELECT id,record FROM source_records")).mappings()
            }
            assert archive == {row["id"]: row for table in expected.values() for row in table}
            counts = {
                table: db.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
                for table in (
                    "merchants",
                    "products",
                    "product_variants",
                    "inventory",
                    "product_images",
                    "source_records",
                )
            }
            assert counts == receipt["restored_counts"]
            assert (
                db.execute(text("SELECT count(*) FROM product_images WHERE eligible")).scalar_one()
                == 0
            )
            actual_variants = {
                str(row["id"]): row
                for row in db.execute(
                    text(
                        "SELECT id,merchant_id,product_id,sku,price_minor,currency,attributes FROM product_variants"
                    )
                ).mappings()
            }
            for variant in expected["product_variants"]:
                actual = actual_variants[variant["id"]]
                assert str(actual["merchant_id"]) == variant["merchant_id"]
                assert str(actual["product_id"]) == variant["product_id"]
                assert (
                    actual["sku"],
                    actual["price_minor"],
                    actual["currency"],
                    actual["attributes"],
                ) == (
                    variant["sku"],
                    variant["catalogue_price_cents"],
                    variant["currency"],
                    variant["attributes"],
                )
            actual_inventory = {
                str(row["id"]): row
                for row in db.execute(text("SELECT * FROM inventory")).mappings()
            }
            for record in expected["inventory"]:
                actual = actual_inventory[record["id"]]
                assert (
                    actual["on_hand"],
                    actual["reserved"],
                    str(actual["variant_id"]),
                    str(actual["merchant_id"]),
                ) == (
                    record["on_hand"],
                    record["reserved"],
                    record["variant_id"],
                    record["merchant_id"],
                )
    finally:
        engine.dispose()


def test_backup_script_refuses_repeat_without_creating_another_backup():
    before = {path.name for path in (ROOT / ".local/backups").iterdir()}
    receipt = (ROOT / "docs/engineering/m1/evidence/BACKUP_RESTORE.json").read_bytes()
    result = subprocess.run(
        [sys.executable, "scripts/m1/backup_local.py"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 1
    assert "nothing was overwritten or created" in result.stdout + result.stderr
    assert (ROOT / "docs/engineering/m1/evidence/BACKUP_RESTORE.json").read_bytes() == receipt
    assert {path.name for path in (ROOT / ".local/backups").iterdir()} == before
