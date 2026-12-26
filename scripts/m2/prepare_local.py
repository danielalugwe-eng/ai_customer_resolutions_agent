"""Back up, rehearse recovery, then apply only the additive local support migration."""

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
from retail.database import make_engine
from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url

from scripts.m1.local_postgres import LOCAL, PORT, ROOT, run


def snapshot(url: str, tables: list[str]) -> dict:
    engine = make_engine(url)
    try:
        with engine.connect().execution_options(
            isolation_level="REPEATABLE READ"
        ) as connection:
            connection.execute(text("SET TRANSACTION READ ONLY"))
            connection.execute(text("SET TIME ZONE 'UTC'"))
            result = {}
            for table in tables:
                # Identifiers come only from PostgreSQL inspection, never from requests.
                quoted = connection.dialect.identifier_preparer.quote(table)
                records = sorted(
                    connection.scalars(
                        text(f"SELECT row_to_json(t)::text FROM {quoted} AS t")
                    ).all()
                )
                result[table] = {
                    "rows": len(records),
                    "sha256": hashlib.sha256("\n".join(records).encode()).hexdigest(),
                }
            return result
    finally:
        engine.dispose()


def main() -> None:
    receipt = ROOT / "docs/engineering/m2/evidence/LOCAL_INTEGRATION.json"
    if receipt.exists():
        raise SystemExit(
            "Prior M2 integration receipt exists; no backup or migration was run."
        )
    private = LOCAL / "m1.env"
    values = dotenv_values(private)
    url = values["MIGRATION_DATABASE_URL"]
    if not url:
        raise ValueError("Private migration configuration is required")
    target_url = make_url(url)
    if (target_url.host, target_url.port, target_url.database, target_url.username) != (
        "127.0.0.1",
        PORT,
        "retail_m1_dev",
        "m1_migrator",
    ) or target_url.query:
        raise ValueError(
            "Only the reviewed loopback dev database without schema overrides is permitted"
        )
    engine = make_engine(url)
    try:
        tables = sorted(
            name
            for name in inspect(engine).get_table_names()
            if name != "alembic_version"
        )
        with engine.connect() as connection:
            revision = connection.scalar(
                text("SELECT version_num FROM alembic_version")
            )
            other_connections = connection.scalar(
                text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid()"
                )
            )
        if other_connections:
            raise ValueError(
                "Stop dev API and maintenance workers before backup/integration"
            )
        if revision != "0004_transition_null_check" or len(tables) != 19:
            raise ValueError(
                "The local database differs from the reviewed M1 migration baseline"
            )
    finally:
        engine.dispose()
    before = snapshot(url, tables)
    credentials = json.loads(
        (LOCAL / "postgresql-private.json").read_text(encoding="utf-8")
    )
    env = dict(
        os.environ,
        PGHOST="127.0.0.1",
        PGPORT=str(PORT),
        PGUSER="m1_migrator",
        PGPASSWORD=credentials["migrator"],
        PGCLIENTENCODING="UTF8",
    )
    pg_bin = Path(r"C:\Program Files\PostgreSQL\17\bin")
    backups = LOCAL / "m2/backups"
    backups.mkdir(parents=True, exist_ok=True)
    backup = backups / ("before_support_" + uuid4().hex + ".dump")
    run(
        pg_bin / "pg_dump.exe",
        ["--format=custom", "--file", str(backup), "--dbname", "retail_m1_dev"],
        env=env,
    )
    target = "retail_m2_restore_" + uuid4().hex[:12]
    admin_env = dict(env, PGUSER="m1_local_admin", PGPASSWORD=credentials["admin"])
    run(
        pg_bin / "psql.exe",
        ["-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", "postgres"],
        env=admin_env,
        sensitive=True,
        sql=f"CREATE DATABASE {target} OWNER m1_migrator;",
    )
    run(
        pg_bin / "psql.exe",
        ["-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", "postgres"],
        env=admin_env,
        sensitive=True,
        sql=f"REVOKE ALL ON DATABASE {target} FROM PUBLIC;",
    )
    run(
        pg_bin / "pg_restore.exe",
        [
            "--exit-on-error",
            "--single-transaction",
            "--no-owner",
            "--dbname",
            target,
            str(backup),
        ],
        env=env,
    )
    restored_url = (
        make_url(url).set(database=target).render_as_string(hide_password=False)
    )
    restored = snapshot(restored_url, tables)
    if restored != before:
        raise ValueError("Restore verification failed; no live migration was run")
    os.environ["M1_ENV_FILE"] = str(private)
    os.environ["MIGRATION_DATABASE_URL"] = url
    command.upgrade(Config(str(ROOT / "backend/alembic.ini")), "0005_support")
    after = snapshot(url, tables)
    if after != before:
        raise ValueError(
            "M1 records changed during integration; preserve backup and request review"
        )
    new = snapshot(
        url,
        [
            "support_conversations",
            "support_messages",
            "support_escalations",
            "agent_runs",
            "policy_versions",
        ],
    )
    if any(item["rows"] for item in new.values()):
        raise ValueError("New support tables unexpectedly contain rows; request review")
    payload = {
        "result": "PASS",
        "recorded_at": datetime.now(UTC).isoformat(),
        "backup_path": backup.relative_to(ROOT).as_posix(),
        "backup_sha256": hashlib.sha256(backup.read_bytes()).hexdigest(),
        "restored_database": target,
        "restored_all_19_tables_match": True,
        "protected_before": before,
        "protected_after": after,
        "additive_tables": new,
        "approved_policies_loaded": 0,
        "live_database_reset": False,
        "rollback": "Retain the private dump and verified separate restore. Stop API, inspect the restored copy and obtain review before deliberately switching configuration. No automatic destructive downgrade or overwrite.",
    }
    receipt.parent.mkdir(parents=True, exist_ok=True)
    with receipt.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, indent=2)
        stream.write("\n")
    print(
        json.dumps(
            {
                "result": "PASS",
                "backup_path": payload["backup_path"],
                "restored_database": target,
                "protected_tables_preserved": len(tables),
                "new_tables_empty": len(new),
                "receipt": receipt.relative_to(ROOT).as_posix(),
            }
        )
    )


if __name__ == "__main__":
    main()
