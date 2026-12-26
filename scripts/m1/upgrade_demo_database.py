"""Back up the practice shop database, prove the backup restores, then update its structure.

The owner runs this, because it reads the private connection files under .local. Stop the shop's
server first and keep it stopped until this says "Done". Then start the database, and run this:
    backend/.venv/Scripts/python.exe -B scripts/m1/local_postgres.py start
    backend/.venv/Scripts/python.exe -B scripts/m1/upgrade_demo_database.py

The update runs only if the backup restores into a new database with the same row counts.
Nothing is deleted: the backup file and the restored copy are both kept.
"""

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from local_postgres import LOCAL, PORT, ROOT, run

PG_BIN = Path(r"C:\Program Files\PostgreSQL\17\bin")
DATABASE = "retail_m1_dev"
FINAL_VERSION = "0018_case_and_policy_desk"
# A large shop may need longer than the usual minute.
COPY_SECONDS = 900
# The number of rows in every table, by table name.
COUNTS = """
SELECT json_object_agg(c.relname, (xpath('/row/n/text()', query_to_xml(
    format('SELECT count(*) AS n FROM %I.%I', s.nspname, c.relname), false, true, ''
)))[1]::text ORDER BY c.relname)
FROM pg_class c JOIN pg_namespace s ON s.oid = c.relnamespace
WHERE c.relkind = 'r' AND s.nspname = current_schema();
"""
OTHER_CONNECTIONS = """
SELECT count(*) FROM pg_stat_activity
WHERE datname = current_database() AND pid <> pg_backend_pid() AND backend_type = 'client backend';
"""


def query(database: str, env: dict[str, str], sql: str) -> str:
    args = ["-X", "-qAt", "-v", "ON_ERROR_STOP=1", "-d", database]
    return run(PG_BIN / "psql.exe", args, env=env, sql=sql)


def row_counts(database: str, env: dict[str, str]) -> dict[str, str]:
    return json.loads(query(database, env, COUNTS))


def require_nobody_else(admin: dict[str, str]) -> None:
    """An order saved after the backup would be missing from it."""
    if query(DATABASE, admin, OTHER_CONNECTIONS) != "0":
        raise SystemExit(
            "Another program still uses the practice database. Stop the shop's server and close"
            " other database windows, then run this again. The database was NOT changed."
        )


def address(login: dict[str, str]) -> str:
    password = quote(login["PGPASSWORD"], safe="")
    return f"postgresql+psycopg://{login['PGUSER']}:{password}@127.0.0.1:{PORT}/{DATABASE}"


def main() -> None:
    credentials = json.loads((LOCAL / "postgresql-private.json").read_text(encoding="utf-8"))
    admin = dict(
        os.environ,
        PGHOST="127.0.0.1",
        PGPORT=str(PORT),
        PGUSER="m1_local_admin",
        PGPASSWORD=credentials["admin"],
        PGCLIENTENCODING="UTF8",
    )
    migrator = dict(admin, PGUSER="m1_migrator", PGPASSWORD=credentials["migrator"])
    # The administrator reads every row; the row rules would hide shop rows from other roles.
    require_nobody_else(admin)
    before = row_counts(DATABASE, admin)
    print("Version before:", query(DATABASE, admin, "SELECT version_num FROM alembic_version;"))

    folder = LOCAL / "backups"
    folder.mkdir(exist_ok=True)
    unique = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "_" + uuid4().hex[:8]
    backup = folder / f"{DATABASE}_{unique}.dump"
    dump = ["--format=custom", "--file", str(backup), DATABASE]
    run(PG_BIN / "pg_dump.exe", dump, env=admin, timeout=COPY_SECONDS)

    copy = "retail_m1_restore_" + uuid4().hex[:12]
    query("postgres", admin, f"CREATE DATABASE {copy} OWNER m1_migrator;")
    query("postgres", admin, f"REVOKE ALL ON DATABASE {copy} FROM PUBLIC;")
    # So the shop can open the copy, if it is ever needed.
    query("postgres", admin, f"GRANT CONNECT ON DATABASE {copy} TO m1_runtime;")
    restore = ["--exit-on-error", "--single-transaction", "--no-owner", "--dbname", copy]
    run(PG_BIN / "pg_restore.exe", [*restore, str(backup)], env=migrator, timeout=COPY_SECONDS)
    if row_counts(copy, admin) != before:
        raise SystemExit("The restored copy differs. The practice database was NOT changed.")
    print("Backup restored and checked:", backup.name, "->", copy)

    require_nobody_else(admin)
    if row_counts(DATABASE, admin) != before:
        raise SystemExit("Rows changed after the backup. Run this again. Nothing was updated.")
    updated = subprocess.run(
        [sys.executable, "-B", "-m", "alembic", "upgrade", "head"],
        cwd=ROOT / "backend",
        # Named here, so an address left in this window cannot send the update elsewhere.
        env=dict(
            os.environ, M1_ENV_FILE=str(LOCAL / "m1.env"), MIGRATION_DATABASE_URL=address(migrator)
        ),
        check=False,
    )
    after = query(DATABASE, admin, "SELECT version_num FROM alembic_version;").strip()
    print("Version after:", after)
    if updated.returncode:
        raise SystemExit(
            "The update failed. It runs in one step, so the database should be as it was before."
            " The backup and its copy are kept. Do not start the shop; ask for help."
        )
    if after != FINAL_VERSION:
        raise SystemExit(
            f"The version should be {FINAL_VERSION}. Keep the backup and ask for help."
        )
    now = row_counts(DATABASE, admin)
    # The update adds tables, so only the older ones are compared.
    if any(now.get(table) != rows for table, rows in before.items()):
        raise SystemExit("Row counts changed during the update. Keep the backup and ask for help.")
    print("Done. Row counts unchanged. Restart the shop's server.")


if __name__ == "__main__":
    main()
