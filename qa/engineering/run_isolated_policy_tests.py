"""One approved, private, synthetic PostgreSQL run; stop its server and retain its files."""

import csv
import ctypes
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from psycopg import sql
from sqlalchemy.engine import URL

ROOT = Path(r"E:\ai_customer_resolutions")
RUN_ID = "a207b953de464d00b09e27e6c650975c"
RUN = ROOT / "qa/engineering/temporary_runs" / ("wp2_pg_" + RUN_ID)
PRIVATE = RUN / "private"
DATA = RUN / "pgdata"
BIN = Path(r"C:\Program Files\PostgreSQL\17\bin")
PORT = 55432
DATABASE = "retail_m1_test"
ADMIN = "m1_local_admin"
ROLES = ("m1_migrator", "m1_runtime")
SYSTEM_SIDS = {"S-1-5-18", "S-1-5-32-544"}
FULL_CONTROL = 2032127
TEST_FILES = (
    "qa/engineering/test_policy_context.py",
    "qa/engineering/test_policy_security_qa.py",
    "qa/engineering/test_database_target_dec4_qa.py",
)
SOURCE_FILES = (
    "qa/engineering/run_isolated_policy_tests.py",
    "backend/retail/models.py",
    "backend/retail/commerce.py",
    "backend/retail/orders.py",
    "backend/migrations/versions/0006_order_policy_context.py",
    "qa/engineering/conftest.py",
    *TEST_FILES,
    "data/synthetic/retail_catalogue_18.json",
    "data/exports/catalogue_18/PRODUCT_VARIANT_IMAGE_MAP.csv",
)
COMMANDS = []


class RunBlocked(RuntimeError):
    pass


def clean_environment(source: dict[str, str]) -> dict[str, str]:
    allowed = {
        "SYSTEMROOT",
        "WINDIR",
        "SYSTEMDRIVE",
        "PATH",
        "PATHEXT",
        "COMSPEC",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
        "LANG",
        "LC_ALL",
    }
    return {
        key.upper(): value for key, value in source.items() if key.upper() in allowed
    }


def source_hashes() -> dict[str, str]:
    return {
        name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
        for name in SOURCE_FILES
    }


def exact_process_identity(value: dict, pid: int, *, data: Path = DATA) -> bool:
    if (
        value["name"] != "postgres.exe"
        or value["pid"] != pid
        or not value["executable"]
    ):
        return False
    if Path(value["executable"]) != BIN / "postgres.exe":
        return False
    count = ctypes.c_int()
    parse = ctypes.WinDLL("shell32", use_last_error=True).CommandLineToArgvW
    parse.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_int)]
    parse.restype = ctypes.POINTER(ctypes.c_wchar_p)
    arguments = parse(value["command"] or "", ctypes.byref(count))
    if not arguments:
        return False
    try:
        tokens = [arguments[index] for index in range(count.value)]
    finally:
        free = ctypes.WinDLL("kernel32", use_last_error=True).LocalFree
        free.argtypes = [ctypes.c_void_p]
        free.restype = ctypes.c_void_p
        free(arguments)
    positions = [index for index, token in enumerate(tokens) if token == "-D"]
    return (
        len(positions) == 1
        and positions[0] + 1 < len(tokens)
        and Path(tokens[positions[0] + 1]) == data
    )


def no_reparse(path: Path) -> None:
    for node in [*reversed(path.parents), path]:
        if node.lstat().st_file_attributes & 1024:
            raise RunBlocked("reparse_path")


def check_acl(document: dict, user_sid: str, *, protected: bool) -> None:
    expected = SYSTEM_SIDS | {user_sid}
    rules = document["rules"]
    if (
        (protected and not document["protected"])
        or document["owner"] not in expected
        or len(rules) != 3
        or {rule["sid"] for rule in rules} != expected
        or any(
            rule["type"] != "Allow" or rule["rights"] != FULL_CONTROL for rule in rules
        )
    ):
        raise RunBlocked("private_acl_not_verified")


def system_identifier(control_text: str) -> str:
    match = re.search(
        r"^Database system identifier:\s+(\d+)\s*$", control_text, re.MULTILINE
    )
    if not match:
        raise RunBlocked("control_identity_missing")
    return match.group(1)


def command(
    arguments: list[str],
    stage: str,
    environment: dict[str, str],
    *,
    private: bool = True,
    timeout: int = 30,
) -> tuple[int, str]:
    COMMANDS.append({"stage": stage, "argv": arguments})
    # File-backed capture avoids a Windows background postmaster inheriting a PIPE.
    if private:
        output_path = PRIVATE / (stage + ".log")
        with output_path.open("x", encoding="utf-8") as output:
            result = subprocess.run(
                arguments,
                stdout=output,
                stderr=output,
                env=environment,
                cwd=ROOT,
                timeout=timeout,
                check=False,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        if output_path.stat().st_size > 1024 * 1024:
            raise RunBlocked("native_output_bound")
        return result.returncode, output_path.read_text(
            encoding="utf-8", errors="replace"
        )
    result = subprocess.run(
        arguments,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=environment,
        cwd=ROOT,
        timeout=timeout,
        check=False,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return result.returncode, result.stdout


def powershell(
    expression: str, stage: str, environment: dict[str, str], *, private: bool = True
):
    shell = str(
        Path(environment["SYSTEMROOT"])
        / "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    code, output = command(
        [shell, "-NoProfile", "-NonInteractive", "-Command", expression],
        stage,
        environment,
        private=private,
    )
    if code:
        raise RunBlocked(stage)
    return json.loads(output)


def listeners(
    stage: str, environment: dict[str, str], *, private: bool = True
) -> list[dict]:
    value = powershell(
        "$items=@(Get-NetTCPConnection -State Listen -ErrorAction Stop | Where-Object {$_.LocalPort -eq 55432} | Select-Object LocalAddress,OwningProcess);ConvertTo-Json -InputObject $items -Compress",
        stage,
        environment,
        private=private,
    )
    return value


def read_acl(
    path: Path, stage: str, environment: dict[str, str], *, private: bool = True
):
    return powershell(
        "$a=Get-Acl -LiteralPath '"
        + str(path)
        + "';[pscustomobject]@{protected=$a.AreAccessRulesProtected;owner=$a.GetOwner([Security.Principal.SecurityIdentifier]).Value;rules=@($a.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])|ForEach-Object{[pscustomobject]@{sid=$_.IdentityReference.Value;type=$_.AccessControlType.ToString();rights=[int]$_.FileSystemRights}})}|ConvertTo-Json -Depth 4 -Compress",
        stage,
        environment,
        private=private,
    )


def new_json(path: Path, value: dict) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, indent=2)
        stream.write("\n")


def owned_process(pid: int, stage: str, environment: dict[str, str]) -> bool:
    value = powershell(
        "$p=Get-CimInstance Win32_Process -Filter 'ProcessId = "
        + str(pid)
        + "';[pscustomobject]@{name=$p.Name;pid=$p.ProcessId;executable=$p.ExecutablePath;command=$p.CommandLine}|ConvertTo-Json -Compress",
        stage,
        environment,
    )
    return exact_process_identity(value, pid)


def main() -> int:
    receipt = {
        "run_id": RUN_ID,
        "run_directory": str(RUN),
        "started_at_utc": datetime.now(UTC).isoformat(),
        "status": "BLOCKED",
        "commands": COMMANDS,
        "test_files": TEST_FILES,
        "steps": [],
        "schema_cleanup": "retained; no DROP/TRUNCATE",
    }
    environment = clean_environment(dict(os.environ))
    # Only this runner process is scrubbed; no parent environment or .env file is changed.
    os.environ.clear()
    os.environ.update(environment)
    created = False
    private_ready = False
    marker = None
    started_pid = None
    try:
        no_reparse(RUN.parent)
        if os.path.lexists(RUN):
            raise RunBlocked("run_directory_already_exists")
        if (
            shutil.disk_usage("C:\\").free < 1024**3
            or shutil.disk_usage(ROOT).free < 1024**3
        ):
            raise RunBlocked("capacity_guard")
        for name in ("initdb.exe", "pg_ctl.exe", "pg_controldata.exe", "postgres.exe"):
            no_reparse(BIN / name)
        if listeners("port_preflight", environment, private=False):
            raise RunBlocked("approved_port_occupied")
        receipt["before_source_sha256"] = source_hashes()
        system32 = Path(environment["SYSTEMROOT"]) / "System32"
        code, identity = command(
            [str(system32 / "whoami.exe"), "/user", "/fo", "csv", "/nh"],
            "identity",
            environment,
            private=False,
        )
        if code:
            raise RunBlocked("windows_identity")
        user_sid = next(csv.reader(io.StringIO(identity)))[1]
        if not re.fullmatch(r"S-1-(?:\d+-)+\d+", user_sid):
            raise RunBlocked("windows_identity_format")
        RUN.mkdir(exist_ok=False)
        created = True
        no_reparse(RUN)
        code, _ = command(
            [
                str(system32 / "icacls.exe"),
                str(RUN),
                "/inheritance:r",
                "/grant:r",
                "*" + user_sid + ":(OI)(CI)F",
                "*S-1-5-18:(OI)(CI)F",
                "*S-1-5-32-544:(OI)(CI)F",
            ],
            "restrict_new_directory",
            environment,
            private=False,
        )
        if code:
            raise RunBlocked("private_acl_creation")
        check_acl(
            read_acl(RUN, "verify_root_acl", environment, private=False),
            user_sid,
            protected=True,
        )
        PRIVATE.mkdir(exist_ok=False)
        check_acl(
            read_acl(PRIVATE, "verify_private_acl", environment, private=False),
            user_sid,
            protected=False,
        )
        private_ready = True
        environment.update(
            {
                "TEMP": str(PRIVATE),
                "TMP": str(PRIVATE),
                "LC_ALL": "C",
                "PGPASSFILE": str(PRIVATE / "absent.pgpass"),
            }
        )
        os.environ.update(
            {
                "TEMP": str(PRIVATE),
                "TMP": str(PRIVATE),
                "PGPASSFILE": str(PRIVATE / "absent.pgpass"),
            }
        )
        credentials = {role: secrets.token_urlsafe(36) for role in (ADMIN, *ROLES)}
        new_json(PRIVATE / "credentials.json", credentials)
        with (PRIVATE / "initdb.pw").open(
            "x", encoding="utf-8", newline="\n"
        ) as password_file:
            password_file.write(credentials[ADMIN] + "\n")
        receipt["steps"].append({"stage": "private_acl_verified", "status": "PASS"})
        if os.path.lexists(DATA):
            raise RunBlocked("pgdata_already_exists")
        code, _ = command(
            [
                str(BIN / "initdb.exe"),
                "-D",
                str(DATA),
                "-U",
                ADMIN,
                "--pwfile",
                str(PRIVATE / "initdb.pw"),
                "--auth-host=scram-sha-256",
                "--auth-local=scram-sha-256",
                "--encoding=UTF8",
                "--locale=C",
            ],
            "initdb",
            environment,
            timeout=60,
        )
        if code:
            raise RunBlocked("initdb_failed")
        no_reparse(DATA)
        check_acl(
            read_acl(DATA, "verify_data_acl", environment), user_sid, protected=False
        )
        code, control = command(
            [str(BIN / "pg_controldata.exe"), "-D", str(DATA)],
            "initial_control",
            environment,
        )
        if code:
            raise RunBlocked("initial_control_failed")
        marker = {
            "run_id": RUN_ID,
            "data_directory": str(DATA),
            "system_identifier": system_identifier(control),
            "port": PORT,
        }
        new_json(RUN / "run_identity.json", marker)
        if listeners("port_before_start", environment):
            raise RunBlocked("approved_port_became_occupied")
        options = "-h 127.0.0.1 -p 55432 -c shared_buffers=16MB -c max_connections=8 -c work_mem=1MB -c maintenance_work_mem=16MB -c max_parallel_workers_per_gather=0 -c max_wal_size=64MB -c min_wal_size=32MB -c log_statement=none -c log_min_error_statement=panic -c log_parameter_max_length=0 -c log_parameter_max_length_on_error=0"
        code, _ = command(
            [
                str(BIN / "pg_ctl.exe"),
                "start",
                "-D",
                str(DATA),
                "-l",
                str(RUN / "postgresql.log"),
                "-o",
                options,
                "-w",
                "-t",
                "30",
            ],
            "start",
            environment,
            timeout=40,
        )
        if code:
            raise RunBlocked("server_start_failed")
        no_reparse(DATA / "postmaster.pid")
        with (DATA / "postmaster.pid").open(encoding="ascii") as pid_file:
            started_pid = int(pid_file.readline(64).strip())
        bound = listeners("started_listener", environment)
        if (
            not bound
            or any(
                row["LocalAddress"] != "127.0.0.1"
                or row["OwningProcess"] != started_pid
                for row in bound
            )
            or not owned_process(started_pid, "started_process", environment)
        ):
            raise RunBlocked("server_process_identity")
        with psycopg.connect(
            host="127.0.0.1",
            hostaddr="127.0.0.1",
            port=PORT,
            dbname="postgres",
            user=ADMIN,
            password=credentials[ADMIN],
            connect_timeout=5,
            sslmode="disable",
            autocommit=True,
        ) as admin:
            directory = admin.execute("SHOW data_directory").fetchone()[0]
            identifier = str(
                admin.execute(
                    "SELECT system_identifier FROM pg_control_system()"
                ).fetchone()[0]
            )
            if Path(directory) != DATA or identifier != marker["system_identifier"]:
                raise RunBlocked("server_database_identity")
            receipt["steps"].append(
                {
                    "stage": "native_and_database_identity",
                    "status": "PASS",
                    "pid": started_pid,
                    "system_identifier": identifier,
                }
            )
            for role in ROLES:
                admin.execute(
                    sql.SQL(
                        "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT CONNECTION LIMIT 2 PASSWORD {}"
                    ).format(sql.Identifier(role), sql.Literal(credentials[role]))
                )
            admin.execute(
                sql.SQL("CREATE DATABASE {} OWNER {}").format(
                    sql.Identifier(DATABASE), sql.Identifier(ROLES[0])
                )
            )
            for database in ("postgres", "template1", DATABASE):
                admin.execute(
                    sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(
                        sql.Identifier(database)
                    )
                )
            admin.execute(
                sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                    sql.Identifier(DATABASE), sql.Identifier(ROLES[1])
                )
            )
            admin.execute(
                sql.SQL("COMMENT ON DATABASE {} IS {}").format(
                    sql.Identifier(DATABASE),
                    sql.Literal("WP2_SYNTHETIC_ONLY:" + RUN_ID),
                )
            )
            if (
                admin.execute(
                    "SELECT shobj_description(oid,'pg_database') FROM pg_database WHERE datname=%s",
                    (DATABASE,),
                ).fetchone()[0]
                != "WP2_SYNTHETIC_ONLY:" + RUN_ID
            ):
                raise RunBlocked("test_database_marker")
            attributes = admin.execute(
                "SELECT rolname,rolsuper,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls,rolinherit FROM pg_roles WHERE rolname=ANY(%s)",
                (list(ROLES),),
            ).fetchall()
            memberships = admin.execute(
                "SELECT count(*) FROM pg_auth_members WHERE member IN (SELECT oid FROM pg_roles WHERE rolname=ANY(%s))",
                (list(ROLES),),
            ).fetchone()[0]
            if (
                len(attributes) != 2
                or any(any(row[1:]) for row in attributes)
                or memberships
            ):
                raise RunBlocked("test_role_attributes")
            for role in ROLES:
                access = admin.execute(
                    "SELECT has_database_privilege(%s,'postgres','CONNECT'),has_database_privilege(%s,'template1','CONNECT'),has_database_privilege(%s,'retail_m1_test','CONNECT')",
                    (role, role, role),
                ).fetchone()
                if access != (False, False, True):
                    raise RunBlocked("test_database_access_scope")
            databases = {
                row[0]
                for row in admin.execute("SELECT datname FROM pg_database").fetchall()
            }
            if databases != {"postgres", "template0", "template1", DATABASE}:
                raise RunBlocked("unexpected_database")
        receipt["steps"].append(
            {"stage": "restricted_test_roles_and_database", "status": "PASS"}
        )
        test_environment = dict(environment)
        for name, role in (
            ("TEST_MIGRATION_DATABASE_URL", ROLES[0]),
            ("TEST_DATABASE_URL", ROLES[1]),
        ):
            test_environment[name] = URL.create(
                "postgresql+psycopg",
                username=role,
                password=credentials[role],
                host="127.0.0.1",
                port=PORT,
                database=DATABASE,
            ).render_as_string(hide_password=False)
        test_environment["PGAPPNAME"] = "wp2_synthetic_" + RUN_ID
        if os.path.lexists(RUN / "pytest"):
            raise RunBlocked("pytest_basetemp_already_exists")
        test_command = [
            sys.executable,
            "-B",
            "-X",
            "utf8",
            "-m",
            "pytest",
            *TEST_FILES,
            "-p",
            "no:cacheprovider",
            "-q",
            "-rs",
            "--capture=sys",
            "--tb=short",
            "--basetemp=" + str(RUN / "pytest"),
            "--junitxml=" + str(PRIVATE / "pytest.xml"),
        ]
        code, _ = command(test_command, "pytest_private", test_environment, timeout=180)
        suites = ET.parse(PRIVATE / "pytest.xml").getroot()
        cases = suites.findall(".//testcase")
        totals = {
            "tests": len(cases),
            "failed": sum(
                case.find("failure") is not None or case.find("error") is not None
                for case in cases
            ),
            "skipped": sum(case.find("skipped") is not None for case in cases),
        }
        receipt["tests"] = totals
        if code or totals != {"tests": 48, "failed": 0, "skipped": 0}:
            raise RunBlocked("test_acceptance_failed_or_skipped")
        with psycopg.connect(
            host="127.0.0.1",
            hostaddr="127.0.0.1",
            port=PORT,
            dbname=DATABASE,
            user=ADMIN,
            password=credentials[ADMIN],
            connect_timeout=5,
            sslmode="disable",
            autocommit=True,
        ) as audit:
            audit.execute("SET default_transaction_read_only=on")
            schemas = [
                row[0]
                for row in audit.execute(
                    "SELECT nspname FROM pg_namespace WHERE nspname LIKE 'qa_engineering_%'"
                ).fetchall()
            ]
            if len(schemas) != 1 or not re.fullmatch(
                r"qa_engineering_[0-9a-f]{32}", schemas[0]
            ):
                raise RunBlocked("retained_test_schema_identity")
            schema = schemas[0]
            revision = audit.execute(
                sql.SQL("SELECT version_num FROM {}.alembic_version").format(
                    sql.Identifier(schema)
                )
            ).fetchall()
            if revision != [("0006_order_policy_context",)]:
                raise RunBlocked("retained_test_revision")
            counts = {}
            for table in ("merchants", "products", "product_variants", "inventory"):
                counts[table] = audit.execute(
                    sql.SQL("SELECT count(*) FROM {}.{}").format(
                        sql.Identifier(schema), sql.Identifier(table)
                    )
                ).fetchone()[0]
            if counts != {
                "merchants": 2,
                "products": 18,
                "product_variants": 26,
                "inventory": 26,
            }:
                raise RunBlocked("retained_fixture_record_counts")
            receipt["retained_schemas"] = [
                {"schema": schema, "revision": revision[0][0], "record_counts": counts}
            ]
        receipt["status"] = "PASS"
    except BaseException as error:  # noqa: BLE001 -- sanitize secrets and preserve cleanup on interruption
        receipt["error"] = {
            "category": str(error)
            if isinstance(error, RunBlocked)
            else type(error).__name__,
            "sqlstate": getattr(error, "sqlstate", None),
        }
    finally:
        if created and private_ready and marker is not None:
            try:
                no_reparse(DATA)
                no_reparse(RUN / "run_identity.json")
                if (
                    json.loads((RUN / "run_identity.json").read_text(encoding="utf-8"))
                    != marker
                ):
                    raise RunBlocked("cleanup_marker_changed")
                code, control = command(
                    [str(BIN / "pg_controldata.exe"), "-D", str(DATA)],
                    "cleanup_control",
                    environment,
                )
                if code or system_identifier(control) != marker["system_identifier"]:
                    raise RunBlocked("cleanup_control_identity")
                pid_path = DATA / "postmaster.pid"
                if os.path.lexists(pid_path):
                    no_reparse(pid_path)
                    with pid_path.open(encoding="ascii") as pid_file:
                        cleanup_pid = int(pid_file.readline(64).strip())
                    if (
                        started_pid is not None and cleanup_pid != started_pid
                    ) or not owned_process(cleanup_pid, "cleanup_process", environment):
                        raise RunBlocked("cleanup_process_identity")
                    bound = listeners("cleanup_listener", environment)
                    if any(
                        row["LocalAddress"] != "127.0.0.1"
                        or row["OwningProcess"] != cleanup_pid
                        for row in bound
                    ):
                        raise RunBlocked("cleanup_listener_identity")
                    code, _ = command(
                        [
                            str(BIN / "pg_ctl.exe"),
                            "stop",
                            "-D",
                            str(DATA),
                            "-m",
                            "fast",
                            "-w",
                            "-t",
                            "30",
                        ],
                        "stop",
                        environment,
                        timeout=40,
                    )
                    if code:
                        raise RunBlocked("owned_server_stop_failed")
                if listeners("stopped_listener", environment):
                    raise RunBlocked("port_still_occupied_after_stop")
                receipt["cleanup"] = "owned server stopped; all files retained"
            except BaseException as error:  # noqa: BLE001 -- cleanup failures must retain redacted evidence
                receipt["status"] = "BLOCKED"
                receipt["cleanup"] = (
                    "ownership/stop not verified; retained state requires review"
                )
                receipt["cleanup_error"] = (
                    str(error)
                    if isinstance(error, RunBlocked)
                    else type(error).__name__
                )
        if "before_source_sha256" in receipt:
            try:
                receipt["after_source_sha256"] = source_hashes()
                if receipt["after_source_sha256"] != receipt["before_source_sha256"]:
                    receipt["status"] = "BLOCKED"
                    receipt["source_preservation"] = "FAIL"
                else:
                    receipt["source_preservation"] = "PASS"
            except OSError:
                receipt["status"] = "BLOCKED"
                receipt["source_preservation"] = "NOT VERIFIED"
        receipt["finished_at_utc"] = datetime.now(UTC).isoformat()
        if created:
            try:
                new_json(RUN / "provisioning_receipt.json", receipt)
            except OSError:
                receipt["status"] = "BLOCKED"
                receipt["receipt_write_failed"] = True
        print(json.dumps(receipt))
    return 0 if receipt["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
