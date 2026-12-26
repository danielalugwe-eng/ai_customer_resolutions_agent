"""Back up the local demo and rehearse restore into a new isolated database."""

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from local_postgres import LOCAL, PORT, ROOT, run

PG_BIN = Path(r"C:\Program Files\PostgreSQL\17\bin")


def main():
    output = ROOT / "docs/engineering/m1/evidence/BACKUP_RESTORE.json"
    if output.exists():
        raise SystemExit("Prior restore receipt exists; nothing was overwritten or created.")
    credentials = json.loads((LOCAL / "postgresql-private.json").read_text(encoding="utf-8"))
    env = dict(
        os.environ,
        PGHOST="127.0.0.1",
        PGPORT=str(PORT),
        PGUSER="m1_migrator",
        PGPASSWORD=credentials["migrator"],
        PGCLIENTENCODING="UTF8",
    )
    backup_dir = LOCAL / "backups"
    backup_dir.mkdir(exist_ok=True)
    unique = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "_" + uuid4().hex[:8]
    backup = backup_dir / f"retail_m1_dev_{unique}.dump"
    if backup.exists():
        raise SystemExit("Backup path exists; nothing was overwritten.")
    run(
        PG_BIN / "pg_dump.exe",
        ["--format=custom", "--file", str(backup), "--dbname", "retail_m1_dev"],
        env=env,
    )
    target = "retail_m1_restore_" + uuid4().hex[:12]
    admin_env = dict(env, PGUSER="m1_local_admin", PGPASSWORD=credentials["admin"])
    run(
        PG_BIN / "psql.exe",
        ["-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", "postgres"],
        env=admin_env,
        sensitive=True,
        sql=f"CREATE DATABASE {target} OWNER m1_migrator;",
    )
    run(
        PG_BIN / "psql.exe",
        ["-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", "postgres"],
        env=admin_env,
        sensitive=True,
        sql=f"REVOKE ALL ON DATABASE {target} FROM PUBLIC;",
    )
    run(
        PG_BIN / "pg_restore.exe",
        ["--exit-on-error", "--single-transaction", "--no-owner", "--dbname", target, str(backup)],
        env=env,
    )
    sql = (
        "SELECT json_build_object("
        + ",".join(
            f"'{table}',(SELECT count(*) FROM {table})"
            for table in (
                "merchants",
                "products",
                "product_variants",
                "inventory",
                "product_images",
                "source_records",
            )
        )
        + ");"
    )
    result = run(
        PG_BIN / "psql.exe", ["-X", "-qAt", "-v", "ON_ERROR_STOP=1", "-d", target], env=env, sql=sql
    )
    counts = json.loads(result)
    expected = dict(
        merchants=2,
        products=18,
        product_variants=26,
        inventory=26,
        product_images=18,
        source_records=208,
    )
    if counts != expected:
        raise SystemExit(
            "Restored catalogue counts differ; restore retained for investigation. Demo database unchanged."
        )
    receipt = {
        "backup_file": backup.relative_to(ROOT).as_posix(),
        "backup_sha256": hashlib.sha256(backup.read_bytes()).hexdigest(),
        "restored_database": target,
        "restored_counts": counts,
        "result": "PASS",
        "original_database_overwritten": False,
        "limitation": "Local restore rehearsal, not a public hosting or disaster-recovery certification. Archive and restored DB retained; no automatic destructive rollback.",
    }
    with output.open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, indent=2)
        stream.write("\n")
    print(json.dumps(receipt))


if __name__ == "__main__":
    main()
