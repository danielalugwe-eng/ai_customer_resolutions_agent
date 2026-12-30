"""One fresh synthetic engineering test cluster; no existing database operations."""

import csv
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

from qa.engineering.run_isolated_policy_tests import (
    ADMIN,
    BIN,
    ROLES,
    ROOT,
    RunBlocked,
    check_acl,
    clean_environment,
    exact_process_identity,
    new_json,
    no_reparse,
    system_identifier,
)

RUN_ID = "fb2b3a05cfc44935bc16c6b39750d1ec"
RUN = ROOT / "qa/engineering/temporary_runs" / ("pg012_" + RUN_ID)
PRIVATE = RUN / "private"
DATA = RUN / "pgdata"
# The development server uses 55432 and has a database called retail_m1_test. These must differ.
PORT = 55433
DATABASE = "retail_pg012_" + RUN_ID
# The release steps: the old database, the copy to rehearse on, and the restored final backup.
RELEASE_DATABASES = tuple(DATABASE + end for end in ("_source", "_rehearsal", "_restored"))
DATABASES = (DATABASE, *RELEASE_DATABASES)
REVISION = "0018_case_and_policy_desk"
MIGRATION_SHA256 = "d31aa10e63c25b5f25d8a574d35d847cb9af7be1f8ef19a1934f6c9706ac30a7"
STAFF_MIGRATION_SHA256 = "d2c788233615159da3cdb6fad5c4d3c2f7baec31c869a2f77c4ecff8f852c572"
ESCALATION_REASON_MIGRATION_SHA256 = (
    "0ae3de24b910c388a9f9bfe1581ba3272603b72ecbe7c374fc85629ae22eb9ef"
)
ESCALATION_REASON_SQL_SHA256 = "35bd6b1e952e742061ba631316079114f324b37063eab87741c621fa3324045d"
MESSAGE_ROLE_MIGRATION_SHA256 = "006c5580de047c2fe08d27fbdae8002682c071f7244ad311b083197553d7a58a"
STAFF_MIGRATION_SQL_SHA256 = "c02fb8967f89e0cbafa80dfa94769013d33ee2543b3bf9a41d19c53d3e303650"
REFUND_MIGRATION_SHA256 = {
    "backend/migrations/versions/0010_manager_role.py": (
        "1b71bdad1e373ace24a8712f217e9feadbe004c666f8519141aaa0f2ab6d8e82"
    ),
    "backend/migrations/versions/0010_manager_role.sql": (
        "e4f73839abd0dd9e56597d2ac0916aee23e8ccba6d762631b754eea54e90a378"
    ),
    "backend/migrations/versions/0011_refund_flow.py": (
        "db3f18459bb2773ba0572efd371d7bc4efbd92e52770cddf8dc0dca5ae4a5d5f"
    ),
    "backend/migrations/versions/0011_refund_flow.sql": (
        "7ed76fb5c9a7f612432415e2471f41958385b47e4bf8ebb12e5a107ed7d81293"
    ),
}
ITEM_CANCELLATION_MIGRATION_SHA256 = {
    "backend/migrations/versions/0013_item_cancellation.py": (
        "3ae9e2abc97facb79649c22f8015b3a2f853949da3df66394777d808473754e6"
    ),
    "backend/migrations/versions/0013_item_cancellation.sql": (
        "46a4eb201541af62bd94b73bc9a6686138d72da6f3d5da25de8063f3f7f6e088"
    ),
}
PRICE_EDIT_MIGRATION_SHA256 = {
    "backend/migrations/versions/0015_price_edit.py": (
        "331a1e228773f64610ff95d3d6216f87d2b359514a6a17322572e351e6655714"
    ),
    "backend/migrations/versions/0015_price_edit.sql": (
        "74e7322ca3761e9b6371fcb378e68fa2417bfc2f2a87874626dea0181332b959"
    ),
}
REFUND_ITEM_MIGRATION_SHA256 = {
    "backend/migrations/versions/0017_refund_item.py": (
        "90b63d8e08459a178ff4f9b0cca38d0b613301e7dc40dddcb28244e33bc1e432"
    ),
    "backend/migrations/versions/0017_refund_item.sql": (
        "b2468490aa5df15194f5c0ec86bcd1847bd44f83995f014798b45b226e98b1c1"
    ),
}
DESK_MIGRATION_SHA256 = {
    "backend/migrations/versions/0018_case_and_policy_desk.py": (
        "a2b9c1335c5554df627ecf30e67119d63f5ac4b5bbcbb4b0e2aa095b03e9211d"
    ),
    "backend/migrations/versions/0018_case_and_policy_desk.sql": (
        "b7b0241580f21fb6a245ab7fdb6321fa36ebef21fd2c740e6b55828e2f95371e"
    ),
}
PRODUCT_NAME_MIGRATION_SHA256 = {
    "backend/migrations/versions/0016_product_name_edit.py": (
        "f0b428bb13f4176c47f51079cab018f5168a5042d00c6adfae052811dc1cf3b7"
    ),
    "backend/migrations/versions/0016_product_name_edit.sql": (
        "47c89c2114deabac4996c4fd3b2811ee8ce52d5556c2df755b44025c63990564"
    ),
}
ITEM_RETURN_MIGRATION_SHA256 = {
    "backend/migrations/versions/0014_item_return.py": (
        "b706909a5e34240ec9f9014dbb346c81cc2dc41e2d94ce21519f1ddbb8eb504a"
    ),
    "backend/migrations/versions/0014_item_return.sql": (
        "e3f91ef4d6208d00015684a29525358e7f9869c50cf28ac838a8859ce7b460ad"
    ),
}
MESSAGES_MIGRATION_SHA256 = {
    "backend/migrations/versions/0012_customer_messages.py": (
        "3421904097d375e0f364735dfd0c9d1d196ad6ab075207fbaf1bae908461ce5f"
    ),
    "backend/migrations/versions/0012_customer_messages.sql": (
        "4323eda6de9bea4720cdce4a7bd97b11241fb13d934aaac4d623959c5fb23579"
    ),
}
TEST_FILES = (
    "qa/engineering/test_engineering_features_integration.py",
    "qa/engineering/test_staff_case_migration_author.py",
    "qa/engineering/test_policy_context.py",
    "qa/engineering/test_policy_security_qa.py",
    "qa/engineering/test_database_target_dec4_qa.py",
    "qa/engineering/test_pg012_shop_and_staff.py",
    "qa/engineering/test_pg012_locks.py",
    "qa/engineering/test_pg012_release_steps.py",
    "qa/engineering/test_pg012_refunds.py",
    "qa/engineering/test_pg012_messages.py",
    "qa/engineering/test_pg012_additions.py",
    "qa/engineering/test_pg012_item_cancellation.py",
    "qa/engineering/test_pg012_item_return.py",
    "qa/engineering/test_pg012_prices.py",
    "qa/engineering/test_pg012_desk.py",
)
SOURCE_FILES = (
    "qa/engineering/run_disposable_engineering_tests.py",
    "qa/engineering/run_isolated_policy_tests.py",
    "qa/engineering/conftest.py",
    "qa/engineering/pg012_helpers.py",
    "qa/milestone_1/conftest.py",
    "qa/milestone_2/test_support_security.py",
    "data/generate_synthetic.py",
    "scripts/m1/local_postgres.py",
    "scripts/m1/upgrade_demo_database.py",
    "backend/retail/app.py",
    "backend/retail/agents.py",
    "backend/retail/staff_access.py",
    "backend/retail/auth.py",
    "backend/retail/catalogue.py",
    "backend/retail/cli.py",
    "backend/retail/database.py",
    "backend/retail/errors.py",
    "backend/retail/image_review.py",
    "backend/retail/inspector.py",
    "backend/retail/item_cancellation.py",
    "backend/retail/item_return.py",
    "backend/retail/manager.py",
    "backend/retail/messages.py",
    "backend/retail/model_providers.py",
    "backend/retail/models.py",
    "backend/retail/policy_desk.py",
    "backend/retail/privacy.py",
    "backend/retail/refund_flow.py",
    "backend/retail/schemas.py",
    "backend/retail/seed.py",
    "backend/retail/settings.py",
    "backend/retail/support.py",
    "backend/retail/support_models.py",
    "backend/retail/support_schemas.py",
    "backend/retail/commerce.py",
    "backend/retail/orders.py",
    "backend/alembic.ini",
    "backend/migrations/env.py",
    "backend/migrations/versions/0001_retail.py",
    "backend/migrations/versions/0001_retail.sql",
    "backend/migrations/versions/0002_quantity_and_audit.py",
    "backend/migrations/versions/0003_runtime_permissions.py",
    "backend/migrations/versions/0004_transition_null_check.py",
    "backend/migrations/versions/0005_support.py",
    "backend/migrations/versions/0005_support.sql",
    "backend/migrations/versions/0006_order_policy_context.py",
    "backend/migrations/versions/0007_staff_case_workflow.py",
    "backend/migrations/versions/0007_staff_case_workflow.sql",
    "backend/migrations/versions/0008_escalation_reason_permission.py",
    "backend/migrations/versions/0008_escalation_reason_permission.sql",
    "backend/migrations/versions/0009_message_role_length.py",
    "backend/migrations/versions/0010_manager_role.py",
    "backend/migrations/versions/0010_manager_role.sql",
    "backend/migrations/versions/0011_refund_flow.py",
    "backend/migrations/versions/0011_refund_flow.sql",
    "backend/migrations/versions/0012_customer_messages.py",
    "backend/migrations/versions/0012_customer_messages.sql",
    "backend/migrations/versions/0013_item_cancellation.py",
    "backend/migrations/versions/0013_item_cancellation.sql",
    "backend/migrations/versions/0014_item_return.py",
    "backend/migrations/versions/0014_item_return.sql",
    "backend/migrations/versions/0015_price_edit.py",
    "backend/migrations/versions/0015_price_edit.sql",
    "backend/migrations/versions/0016_product_name_edit.py",
    "backend/migrations/versions/0016_product_name_edit.sql",
    "backend/migrations/versions/0017_refund_item.py",
    "backend/migrations/versions/0017_refund_item.sql",
    "backend/migrations/versions/0018_case_and_policy_desk.py",
    "backend/migrations/versions/0018_case_and_policy_desk.sql",
    "data/synthetic/retail_catalogue_18.json",
    "data/exports/catalogue_18/PRODUCT_VARIANT_IMAGE_MAP.csv",
    "data/manifests/STOREFRONT_IMAGE_REVIEW_2026-11-22.json",
    "data/manifests/STOREFRONT_IMAGE_REVIEW_2026-12-15.json",
    *TEST_FILES,
)


class CheckOnly(Exception):
    """Every check before the first change has passed, and only the checks were asked for."""


def verify_native_identity(
    pid: int, marker: dict, process: dict, bound: list, control: str
) -> None:
    if (
        type(pid) is not int
        or pid <= 0
        or marker.get("run_id") != RUN_ID
        or marker.get("data_directory") != str(DATA)
        or marker.get("port") != PORT
        or marker.get("system_identifier") != system_identifier(control)
        or not exact_process_identity(process, pid, data=DATA)
        or not bound
        or any(row["LocalAddress"] != "127.0.0.1" or row["OwningProcess"] != pid for row in bound)
    ):
        raise RunBlocked("owned_server_identity")


def verify_sql_identity(directory: str, identifier: str, marker: dict) -> None:
    if Path(directory) != DATA or identifier != marker["system_identifier"]:
        raise RunBlocked("owned_database_identity")


def summarize_tests(document: ET.Element) -> dict[str, int]:
    cases = document.findall(".//testcase")
    return {
        "tests": len(cases),
        "failed": sum(
            case.find("failure") is not None or case.find("error") is not None for case in cases
        ),
        "skipped": sum(case.find("skipped") is not None for case in cases),
    }


def source_hashes() -> dict[str, str]:
    result = {}
    for name in SOURCE_FILES:
        path = ROOT / name
        no_reparse(path)
        result[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    if result["backend/migrations/versions/0006_order_policy_context.py"] != MIGRATION_SHA256:
        raise RunBlocked("pinned_migration_source_changed")
    if result["backend/migrations/versions/0007_staff_case_workflow.py"] != STAFF_MIGRATION_SHA256:
        raise RunBlocked("pinned_staff_migration_source_changed")
    if (
        result["backend/migrations/versions/0007_staff_case_workflow.sql"]
        != STAFF_MIGRATION_SQL_SHA256
    ):
        raise RunBlocked("pinned_staff_migration_sql_changed")
    if (
        result["backend/migrations/versions/0008_escalation_reason_permission.py"]
        != ESCALATION_REASON_MIGRATION_SHA256
    ):
        raise RunBlocked("pinned_escalation_reason_migration_changed")
    if (
        result["backend/migrations/versions/0008_escalation_reason_permission.sql"]
        != ESCALATION_REASON_SQL_SHA256
    ):
        raise RunBlocked("pinned_escalation_reason_sql_changed")
    if (
        result["backend/migrations/versions/0009_message_role_length.py"]
        != MESSAGE_ROLE_MIGRATION_SHA256
    ):
        raise RunBlocked("pinned_message_role_migration_changed")
    if any(result[name] != pin for name, pin in REFUND_MIGRATION_SHA256.items()):
        raise RunBlocked("pinned_refund_migration_changed")
    if any(result[name] != pin for name, pin in MESSAGES_MIGRATION_SHA256.items()):
        raise RunBlocked("pinned_messages_migration_changed")
    if any(result[name] != pin for name, pin in ITEM_CANCELLATION_MIGRATION_SHA256.items()):
        raise RunBlocked("pinned_item_cancellation_migration_changed")
    if any(result[name] != pin for name, pin in ITEM_RETURN_MIGRATION_SHA256.items()):
        raise RunBlocked("pinned_item_return_migration_changed")
    if any(result[name] != pin for name, pin in PRICE_EDIT_MIGRATION_SHA256.items()):
        raise RunBlocked("pinned_price_edit_migration_changed")
    if any(result[name] != pin for name, pin in PRODUCT_NAME_MIGRATION_SHA256.items()):
        raise RunBlocked("pinned_product_name_migration_changed")
    if any(result[name] != pin for name, pin in REFUND_ITEM_MIGRATION_SHA256.items()):
        raise RunBlocked("pinned_refund_item_migration_changed")
    if any(result[name] != pin for name, pin in DESK_MIGRATION_SHA256.items()):
        raise RunBlocked("pinned_desk_migration_changed")
    return result


def main() -> int:
    environment = clean_environment(dict(os.environ))
    os.environ.clear()
    os.environ.update(environment)
    receipt = {
        "run_id": RUN_ID,
        "run_directory": str(RUN),
        "status": "BLOCKED",
        "started_at_utc": datetime.now(UTC).isoformat(),
        "revision": REVISION,
        "test_files": TEST_FILES,
        "commands": [],
        "cleanup": "NOT STARTED",
    }
    created = False
    private_ready = False
    marker = None
    started_pid = None

    def capture(arguments: list[str], stage: str, *, private: bool = True, timeout: int = 30):
        receipt["commands"].append({"stage": stage, "argv": arguments})
        options = {
            "env": environment,
            "cwd": ROOT,
            "timeout": timeout,
            "creationflags": subprocess.CREATE_NO_WINDOW,
        }
        if private:
            output = PRIVATE / (stage + ".log")
            with output.open("x", encoding="utf-8") as stream:
                process = subprocess.run(
                    arguments, check=False, stdout=stream, stderr=stream, **options
                )
            if output.stat().st_size > 1024 * 1024:
                raise RunBlocked("native_output_bound")
            return process.returncode, output.read_text(encoding="utf-8", errors="replace")
        process = subprocess.run(
            arguments,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            **options,
        )
        if len(process.stdout) + len(process.stderr) > 1024 * 1024:
            raise RunBlocked("metadata_output_bound")
        return process.returncode, process.stdout

    def powershell(expression: str, stage: str, *, private: bool = True):
        executable = (
            Path(environment["SYSTEMROOT"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        )
        code, output = capture(
            [str(executable), "-NoProfile", "-NonInteractive", "-Command", expression],
            stage,
            private=private,
        )
        if code:
            raise RunBlocked(stage)
        return json.loads(output)

    def listeners(stage: str, *, private: bool = True):
        return powershell(
            "$v=@(Get-NetTCPConnection -State Listen -ErrorAction Stop|Where-Object {$_.LocalPort -eq "
            + str(PORT)
            + "}|Select-Object LocalAddress,OwningProcess);ConvertTo-Json -InputObject $v -Compress",
            stage,
            private=private,
        )

    def process_metadata(pid: int, stage: str):
        return powershell(
            f"$p=Get-CimInstance Win32_Process -Filter 'ProcessId = {pid}';[pscustomobject]@{{name=$p.Name;pid=$p.ProcessId;executable=$p.ExecutablePath;command=$p.CommandLine}}|ConvertTo-Json -Compress",
            stage,
        )

    def acl(path: Path, stage: str, *, protected: bool):
        document = powershell(
            "$a=Get-Acl -LiteralPath '"
            + str(path)
            + "';[pscustomobject]@{protected=$a.AreAccessRulesProtected;owner=$a.GetOwner([Security.Principal.SecurityIdentifier]).Value;rules=@($a.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])|ForEach-Object{[pscustomobject]@{sid=$_.IdentityReference.Value;type=$_.AccessControlType.ToString();rights=[int]$_.FileSystemRights}})}|ConvertTo-Json -Depth 4 -Compress",
            stage,
            private=False,
        )
        check_acl(document, user_sid, protected=protected)

    def control(stage: str) -> str:
        code, output = capture([str(BIN / "pg_controldata.exe"), "-D", str(DATA)], stage)
        if code:
            raise RunBlocked(stage)
        return output

    def connect_admin(database: str = "postgres"):
        return psycopg.connect(
            host="127.0.0.1",
            hostaddr="127.0.0.1",
            port=PORT,
            dbname=database,
            user=ADMIN,
            password=credentials[ADMIN],
            connect_timeout=5,
            sslmode="disable",
            autocommit=True,
        )

    try:
        if sys.argv[1:] not in ([], ["--check"]):
            raise RunBlocked("fixed_runner_accepts_no_overrides")
        RUN.parent.mkdir(exist_ok=True)
        no_reparse(RUN.parent)
        if os.path.lexists(RUN):
            raise RunBlocked("run_directory_already_exists")
        capacity = {
            "C_free": shutil.disk_usage("C:\\").free,
            "E_free": shutil.disk_usage(ROOT).free,
            "minimum_free": 1024**3,
        }
        receipt["capacity_before"] = capacity
        if (
            capacity["C_free"] < capacity["minimum_free"]
            or capacity["E_free"] < capacity["minimum_free"]
        ):
            raise RunBlocked("capacity_guard")
        for name in (
            "initdb.exe",
            "pg_ctl.exe",
            "pg_controldata.exe",
            "postgres.exe",
            "pg_dump.exe",
            "pg_restore.exe",
        ):
            no_reparse(BIN / name)
        receipt["before_source_sha256"] = source_hashes()
        if listeners("port_preflight", private=False):
            raise RunBlocked("approved_port_occupied")
        code, collected = capture(
            [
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
                "--collect-only",
            ],
            "collect_tests",
            private=False,
            timeout=120,
        )
        number = re.search(r"^(\d+) tests collected", collected, re.MULTILINE)
        if code or number is None:
            raise RunBlocked("tests_do_not_load")
        receipt["tests_to_run"] = int(number.group(1))
        if sys.argv[1:] == ["--check"]:
            raise CheckOnly
        system32 = Path(environment["SYSTEMROOT"]) / "System32"
        code, identity = capture(
            [str(system32 / "whoami.exe"), "/user", "/fo", "csv", "/nh"],
            "identity",
            private=False,
        )
        if code:
            raise RunBlocked("windows_identity")
        user_sid = next(csv.reader(io.StringIO(identity)))[1]
        if not re.fullmatch(r"S-1-(?:\d+-)+\d+", user_sid):
            raise RunBlocked("windows_identity_format")
        RUN.mkdir()
        created = True
        no_reparse(RUN)
        code, _ = capture(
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
            private=False,
        )
        if code:
            raise RunBlocked("private_acl_creation")
        acl(RUN, "verify_root_acl", protected=True)
        PRIVATE.mkdir()
        no_reparse(PRIVATE)
        acl(PRIVATE, "verify_private_acl", protected=False)
        private_ready = True
        receipt["private_acl"] = "PASS"
        environment.update(
            TEMP=str(PRIVATE),
            TMP=str(PRIVATE),
            LC_ALL="C",
            PGPASSFILE=str(PRIVATE / "absent.pgpass"),
            PYTHONDONTWRITEBYTECODE="1",
            PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
        )
        os.environ.update(environment)
        credentials = {role: secrets.token_urlsafe(36) for role in (ADMIN, *ROLES)}
        new_json(PRIVATE / "credentials.json", credentials)
        with (PRIVATE / "initdb.pw").open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(credentials[ADMIN] + "\n")
        if os.path.lexists(DATA):
            raise RunBlocked("pgdata_already_exists")
        code, _ = capture(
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
            timeout=60,
        )
        if code:
            raise RunBlocked("initdb_failed")
        no_reparse(DATA)
        acl(DATA, "verify_data_acl", protected=False)
        marker = {
            "run_id": RUN_ID,
            "data_directory": str(DATA),
            "port": PORT,
            "system_identifier": system_identifier(control("initial_control")),
        }
        new_json(RUN / "run_identity.json", marker)
        if listeners("port_before_start"):
            raise RunBlocked("approved_port_became_occupied")
        options = f"-h 127.0.0.1 -p {PORT} -c shared_buffers=16MB -c max_connections=30 -c work_mem=1MB -c maintenance_work_mem=16MB -c max_parallel_workers_per_gather=0 -c max_wal_size=64MB -c min_wal_size=32MB -c log_statement=none -c log_min_error_statement=panic -c log_parameter_max_length=0 -c log_parameter_max_length_on_error=0"
        code, _ = capture(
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
            timeout=40,
        )
        if code:
            raise RunBlocked("server_start_failed")
        no_reparse(DATA / "postmaster.pid")
        started_pid = int((DATA / "postmaster.pid").read_text(encoding="ascii").splitlines()[0])
        verify_native_identity(
            started_pid,
            marker,
            process_metadata(started_pid, "started_process"),
            listeners("started_listener"),
            control("started_control"),
        )
        with connect_admin() as admin:
            verify_sql_identity(
                admin.execute("SHOW data_directory").fetchone()[0],
                str(
                    admin.execute("SELECT system_identifier FROM pg_control_system()").fetchone()[0]
                ),
                marker,
            )
            receipt["server_identity"] = {
                "pid": started_pid,
                **marker,
                "native_and_sql_verified": True,
            }
            for role in ROLES:
                admin.execute(
                    sql.SQL(
                        "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT CONNECTION LIMIT 12 PASSWORD {}"
                    ).format(sql.Identifier(role), sql.Literal(credentials[role]))
                )
            for database in DATABASES:
                admin.execute(
                    sql.SQL("CREATE DATABASE {} OWNER {}").format(
                        sql.Identifier(database), sql.Identifier(ROLES[0])
                    )
                )
            for database in ("postgres", "template1", *DATABASES):
                admin.execute(
                    sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(
                        sql.Identifier(database)
                    )
                )
            for database in DATABASES:
                admin.execute(
                    sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                        sql.Identifier(database), sql.Identifier(ROLES[1])
                    )
                )
                admin.execute(
                    sql.SQL("COMMENT ON DATABASE {} IS {}").format(
                        sql.Identifier(database),
                        sql.Literal("ENGINEERING_SYNTHETIC_ONLY:" + RUN_ID),
                    )
                )
                if (
                    admin.execute(
                        "SELECT shobj_description(oid,'pg_database') FROM pg_database WHERE datname=%s",
                        (database,),
                    ).fetchone()[0]
                    != "ENGINEERING_SYNTHETIC_ONLY:" + RUN_ID
                ):
                    raise RunBlocked("database_marker")
                with connect_admin(database) as fresh:
                    if fresh.execute(
                        "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname <> 'information_schema' AND n.nspname NOT LIKE 'pg\\_%'"
                    ).fetchone()[0]:
                        raise RunBlocked("database_not_empty")
            receipt["databases_new_and_empty"] = list(DATABASES)
            attributes = admin.execute(
                "SELECT rolname,rolsuper,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls,rolinherit FROM pg_roles WHERE rolname=ANY(%s)",
                (list(ROLES),),
            ).fetchall()
            memberships = admin.execute(
                "SELECT count(*) FROM pg_auth_members WHERE member IN (SELECT oid FROM pg_roles WHERE rolname=ANY(%s))",
                (list(ROLES),),
            ).fetchone()[0]
            if len(attributes) != 2 or any(any(row[1:]) for row in attributes) or memberships:
                raise RunBlocked("restricted_test_role_identity")
            if {row[0] for row in admin.execute("SELECT datname FROM pg_database")} != {
                "postgres",
                "template0",
                "template1",
                *DATABASES,
            }:
                raise RunBlocked("unexpected_database")
            for role in ROLES:
                allowed = {
                    row[0]
                    for row in admin.execute(
                        "SELECT datname FROM pg_database WHERE has_database_privilege(%s, oid, 'CONNECT')",
                        (role,),
                    )
                }
                if allowed - {"template0"} != set(DATABASES):
                    raise RunBlocked("database_access_scope")
            receipt["restricted_roles_and_database_scope"] = "PASS"
        for name, role in (
            ("TEST_MIGRATION_DATABASE_URL", ROLES[0]),
            ("TEST_DATABASE_URL", ROLES[1]),
        ):
            environment[name] = URL.create(
                "postgresql+psycopg",
                username=role,
                password=credentials[role],
                host="127.0.0.1",
                port=PORT,
                database=DATABASE,
            ).render_as_string(hide_password=False)
        environment["ENGINEERING_DISPOSABLE_RUN_ID"] = RUN_ID
        environment["PGAPPNAME"] = "engineering_synthetic_" + RUN_ID
        if os.path.lexists(RUN / "pytest") or os.path.lexists(PRIVATE / "pytest.xml"):
            raise RunBlocked("pytest_destination_already_exists")
        code, _ = capture(
            [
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
            ],
            "pytest_private",
            timeout=900,
        )
        totals = summarize_tests(ET.parse(PRIVATE / "pytest.xml").getroot())
        receipt["tests"] = totals
        if (
            code
            or totals["tests"] != receipt["tests_to_run"]
            or totals["failed"]
            or totals["skipped"]
        ):
            raise RunBlocked("test_acceptance_failed_or_skipped")
        verify_native_identity(
            started_pid,
            marker,
            process_metadata(started_pid, "post_test_process"),
            listeners("post_test_listener"),
            control("post_test_control"),
        )
        with connect_admin(DATABASE) as admin:
            verify_sql_identity(
                admin.execute("SHOW data_directory").fetchone()[0],
                str(
                    admin.execute("SELECT system_identifier FROM pg_control_system()").fetchone()[0]
                ),
                marker,
            )
            admin.execute("SET default_transaction_read_only=on")
            if admin.execute("SELECT current_database(), current_user").fetchone() != (
                DATABASE,
                ADMIN,
            ):
                raise RunBlocked("audit_database_identity")
            if (
                admin.execute(
                    "SELECT shobj_description(oid,'pg_database') FROM pg_database WHERE datname=current_database()"
                ).fetchone()[0]
                != "ENGINEERING_SYNTHETIC_ONLY:" + RUN_ID
            ):
                raise RunBlocked("retained_database_marker")
            schemas = [
                row[0]
                for row in admin.execute(
                    "SELECT nspname FROM pg_namespace WHERE nspname LIKE 'qa_engineering_%'"
                )
            ]
            if len(schemas) != 1 or not re.fullmatch(r"qa_engineering_[0-9a-f]{32}", schemas[0]):
                raise RunBlocked("retained_schema_identity")
            revision = admin.execute(
                sql.SQL("SELECT version_num FROM {}.alembic_version").format(
                    sql.Identifier(schemas[0])
                )
            ).fetchall()
            if revision != [(REVISION,)]:
                raise RunBlocked("retained_revision")
            counts = {
                table: admin.execute(
                    sql.SQL("SELECT count(*) FROM {}.{}").format(
                        sql.Identifier(schemas[0]), sql.Identifier(table)
                    )
                ).fetchone()[0]
                for table in ("merchants", "products", "product_variants", "inventory")
            }
            if counts != {
                "merchants": 2,
                "products": 26,
                "product_variants": 34,
                "inventory": 34,
            }:
                raise RunBlocked("retained_fixture_counts")
            receipt["retained_schema"] = {
                "name": schemas[0],
                "revision": REVISION,
                "counts": counts,
            }
        receipt["status"] = "PASS"
    except CheckOnly:
        receipt["status"] = "READY"
    except BaseException as error:  # noqa: BLE001 -- redact secrets while retaining failure/owned cleanup
        receipt["error"] = {
            "category": str(error) if isinstance(error, RunBlocked) else type(error).__name__,
            "sqlstate": getattr(error, "sqlstate", None),
        }
    finally:
        if created and private_ready and marker is not None:
            try:
                no_reparse(DATA)
                no_reparse(RUN / "run_identity.json")
                if json.loads((RUN / "run_identity.json").read_text(encoding="utf-8")) != marker:
                    raise RunBlocked("cleanup_marker_changed")
                control_text = control("cleanup_control")
                if system_identifier(control_text) != marker["system_identifier"]:
                    raise RunBlocked("cleanup_control_identity")
                pid_file = DATA / "postmaster.pid"
                if os.path.lexists(pid_file):
                    no_reparse(pid_file)
                    pid = int(pid_file.read_text(encoding="ascii").splitlines()[0])
                    if started_pid is not None and pid != started_pid:
                        raise RunBlocked("cleanup_pid_changed")
                    verify_native_identity(
                        pid,
                        marker,
                        process_metadata(pid, "cleanup_process"),
                        listeners("cleanup_listener"),
                        control_text,
                    )
                    code, _ = capture(
                        [
                            str(BIN / "pg_ctl.exe"),
                            "stop",
                            "-D",
                            str(DATA),
                            "-m",
                            "fast",
                            "-w",
                            "-t",
                            "150",
                        ],
                        "stop",
                        timeout=160,
                    )
                    if code:
                        raise RunBlocked("owned_server_stop_failed")
                if listeners("stopped_listener"):
                    raise RunBlocked("port_still_occupied")
                receipt["cleanup"] = "owned server stopped; all files retained"
            except BaseException as error:  # noqa: BLE001 -- cleanup denial must not hide a failure
                receipt["status"] = "BLOCKED"
                receipt["cleanup"] = "ownership/stop unverified; retained state requires review"
                receipt["cleanup_error"] = (
                    str(error) if isinstance(error, RunBlocked) else type(error).__name__
                )
        if "before_source_sha256" in receipt:
            try:
                receipt["after_source_sha256"] = source_hashes()
                if receipt["after_source_sha256"] != receipt["before_source_sha256"]:
                    raise RunBlocked("source_changed")
                receipt["source_preservation"] = "PASS"
            except (OSError, RunBlocked):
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
    return 0 if receipt["status"] in {"PASS", "READY"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
