"""Manage this repository's isolated, loopback-only development cluster."""

import argparse
import csv
import io
import json
import os
import secrets
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCAL = ROOT / ".local"
DATA = LOCAL / "postgresql"
PORT = 55432


def run(binary: Path, args: list[str], *, env=None, sql=None, sensitive=False, timeout=60):
    # A Windows background server can inherit pipe handles past pg_ctl's exit.
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as output:
        result = subprocess.run(
            [str(binary), *args],
            input=sql,
            text=True,
            stdout=output,
            stderr=output,
            env=env,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=timeout,
        )
        output.seek(0)
        captured = output.read()
    if result.returncode:
        detail = "SQL provisioning failed; credentials were not logged." if sensitive else captured
        raise RuntimeError(f"{binary.name} exited {result.returncode}: {detail}")
    return captured.strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["setup", "start", "stop", "status"])
    parser.add_argument("--pg-bin", type=Path, default=Path(r"C:\Program Files\PostgreSQL\17\bin"))
    args = parser.parse_args()
    pg_ctl = args.pg_bin / "pg_ctl.exe"
    if not pg_ctl.is_file():
        raise SystemExit("Install reviewed PostgreSQL 17 binaries or supply --pg-bin.")
    LOCAL.mkdir(exist_ok=True)
    ignore = LOCAL / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n!.gitignore\n", encoding="utf-8")
    system32 = Path(os.environ["SystemRoot"]) / "System32"
    identity = run(system32 / "whoami.exe", ["/user", "/fo", "csv", "/nh"])
    sid = next(csv.reader(io.StringIO(identity)))[1]
    run(
        system32 / "icacls.exe",
        [
            str(LOCAL),
            "/inheritance:r",
            "/grant:r",
            f"*{sid}:(OI)(CI)F",
            "*S-1-5-18:(OI)(CI)F",
            "*S-1-5-32-544:(OI)(CI)F",
        ],
    )
    credentials_path = LOCAL / "postgresql-private.json"
    if args.action == "setup" and not credentials_path.exists():
        if DATA.exists():
            raise SystemExit("Unrecognized cluster directory exists. Nothing was overwritten.")
        credentials = {
            name: secrets.token_urlsafe(36) for name in ("admin", "migrator", "runtime", "app")
        }
        with credentials_path.open("x", encoding="utf-8") as stream:
            json.dump(credentials, stream)
        with (LOCAL / "initdb-password.txt").open("x", encoding="utf-8") as stream:
            stream.write(credentials["admin"] + "\n")
    if not credentials_path.exists():
        raise SystemExit("Run setup first; no existing system cluster will be used.")
    credentials = json.loads(credentials_path.read_text(encoding="utf-8"))
    if args.action == "setup" and not (DATA / "PG_VERSION").exists():
        run(
            args.pg_bin / "initdb.exe",
            [
                "-D",
                str(DATA),
                "-U",
                "m1_local_admin",
                "--pwfile",
                str(LOCAL / "initdb-password.txt"),
                "--auth-host=scram-sha-256",
                "--auth-local=scram-sha-256",
                "--encoding=UTF8",
                "--locale=C",
            ],
        )
    if not (DATA / "PG_VERSION").exists():
        raise SystemExit("Cluster is not initialized. Run setup; nothing was reset.")
    status = subprocess.run(
        [str(pg_ctl), "status", "-D", str(DATA)], capture_output=True, check=False
    )
    if args.action == "stop":
        if status.returncode == 0:
            run(pg_ctl, ["stop", "-D", str(DATA), "-m", "fast", "-w"])
        print("Repository PostgreSQL stopped.")
        return
    if args.action == "status":
        print("Repository PostgreSQL " + ("running" if status.returncode == 0 else "stopped"))
        return
    if status.returncode != 0:
        run(
            pg_ctl,
            [
                "start",
                "-D",
                str(DATA),
                "-l",
                str(LOCAL / "postgresql.log"),
                "-o",
                f"-h 127.0.0.1 -p {PORT} -c log_statement=none",
                "-w",
                "-t",
                "30",
            ],
        )
    if args.action == "setup":
        env = dict(os.environ, PGPASSWORD=credentials["admin"], PGCLIENTENCODING="UTF8")
        psql_args = [
            "-h",
            "127.0.0.1",
            "-p",
            str(PORT),
            "-U",
            "m1_local_admin",
            "-d",
            "postgres",
            "-X",
            "-qAt",
            "-v",
            "ON_ERROR_STOP=1",
        ]
        psql = args.pg_bin / "psql.exe"
        roles = set(run(psql, psql_args, env=env, sql="SELECT rolname FROM pg_roles").splitlines())
        for role, key in (("m1_migrator", "migrator"), ("m1_runtime", "runtime")):
            if role not in roles:
                run(
                    psql,
                    psql_args,
                    env=env,
                    sensitive=True,
                    sql=(
                        f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD '{credentials[key]}';"
                    ),
                )
        databases = set(
            run(psql, psql_args, env=env, sql="SELECT datname FROM pg_database").splitlines()
        )
        for database in ("retail_m1_dev", "retail_m1_test"):
            if database not in databases:
                run(
                    psql,
                    psql_args,
                    env=env,
                    sensitive=True,
                    sql=f"CREATE DATABASE {database} OWNER m1_migrator;",
                )
            run(
                psql,
                psql_args,
                env=env,
                sensitive=True,
                sql=(
                    f"REVOKE ALL ON DATABASE {database} FROM PUBLIC; GRANT CONNECT ON DATABASE {database} TO m1_runtime;"
                ),
            )
        target = LOCAL / "m1.env"
        if not target.exists():
            lines = []
            for setting, database, role, key in (
                ("DATABASE_URL", "retail_m1_dev", "m1_runtime", "runtime"),
                ("MIGRATION_DATABASE_URL", "retail_m1_dev", "m1_migrator", "migrator"),
                ("TEST_DATABASE_URL", "retail_m1_test", "m1_runtime", "runtime"),
                ("TEST_MIGRATION_DATABASE_URL", "retail_m1_test", "m1_migrator", "migrator"),
            ):
                lines.append(
                    f"{setting}=postgresql+psycopg://{role}:{credentials[key]}@127.0.0.1:{PORT}/{database}"
                )
            lines.extend(
                [
                    "ENVIRONMENT=local",
                    "COOKIE_SECURE=false",
                    f"APP_SECRET={credentials['app']}",
                    'ALLOWED_ORIGINS=["http://localhost:5173","http://127.0.0.1:5173","http://localhost:8000","http://127.0.0.1:8000"]',
                ]
            )
            with target.open("x", encoding="utf-8") as stream:
                stream.write("\n".join(lines) + "\n")
        runtime_target = LOCAL / "m1-runtime.env"
        if not runtime_target.exists():
            runtime_keys = {
                "DATABASE_URL",
                "APP_SECRET",
                "ENVIRONMENT",
                "COOKIE_SECURE",
                "ALLOWED_ORIGINS",
                "SIMULATION_MODE",
                "SESSION_HOURS",
            }
            runtime_lines = [
                line
                for line in target.read_text(encoding="utf-8").splitlines()
                if line.partition("=")[0] in runtime_keys
            ]
            with runtime_target.open("x", encoding="utf-8") as stream:
                stream.write("\n".join(runtime_lines) + "\n")
        print(
            "Private CLI configuration: .local/m1.env; API configuration: .local/m1-runtime.env (values not printed; existing files preserved)."
        )
    print(f"Repository PostgreSQL ready at 127.0.0.1:{PORT}; existing Windows services unchanged.")


if __name__ == "__main__":
    main()
