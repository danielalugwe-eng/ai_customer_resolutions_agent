"""Author guard cases; no PostgreSQL executable, connection or files are created."""

import xml.etree.ElementTree as ET
from copy import deepcopy
from pathlib import Path

import pytest

from qa.engineering import run_disposable_engineering_tests as runner
from qa.engineering import run_isolated_policy_tests as previous


def identity():
    marker = {"run_id": runner.RUN_ID, "data_directory": str(runner.DATA),
              "port": runner.PORT, "system_identifier": "123456789"}
    process = {"name": "postgres.exe", "pid": 54321,
               "executable": str(runner.BIN / "postgres.exe"),
               "command": f'"{runner.BIN / "postgres.exe"}" -D "{runner.DATA}"'}
    return marker, process, [{"LocalAddress": "127.0.0.1", "OwningProcess": 54321}]


def test_owned_identity_uses_new_data_directory_without_mutating_previous_target():
    marker, process, bound = identity()
    original = previous.DATA
    runner.verify_native_identity(54321, marker, process, bound, "Database system identifier: 123456789\n")
    assert previous.DATA == original
    assert previous.DATA != runner.DATA
    assert previous.RUN_ID != runner.RUN_ID


@pytest.mark.parametrize("change", ["run", "directory", "port", "system", "pid", "executable", "arguments", "binding", "listener_pid", "missing_listener"])
def test_native_identity_rejects_any_foreign_or_missing_ownership(change):
    marker, process, bound = identity()
    marker, process, bound = deepcopy((marker, process, bound))
    if change == "run":
        marker["run_id"] = previous.RUN_ID
    elif change == "directory":
        marker["data_directory"] = str(previous.DATA)
    elif change == "port":
        marker["port"] = 5432
    elif change == "system":
        marker["system_identifier"] = "987654321"
    elif change == "pid":
        process["pid"] = 999
    elif change == "executable":
        process["executable"] = r"C:\unrelated\postgres.exe"
    elif change == "arguments":
        process["command"] = f'postgres.exe -D "{previous.DATA}"'
    elif change == "binding":
        bound[0]["LocalAddress"] = "0.0.0.0"
    elif change == "listener_pid":
        bound[0]["OwningProcess"] = 999
    else:
        bound = []
    with pytest.raises(runner.RunBlocked, match="owned_server_identity"):
        runner.verify_native_identity(54321, marker, process, bound, "Database system identifier: 123456789\n")


@pytest.mark.parametrize("directory,identifier", [(str(previous.DATA), "123456789"), (str(runner.DATA), "987654321")])
def test_sql_identity_rejects_other_cluster(directory, identifier):
    marker, _, _ = identity()
    with pytest.raises(runner.RunBlocked, match="owned_database_identity"):
        runner.verify_sql_identity(directory, identifier, marker)


def test_current_sql_identity_requires_exact_marker():
    marker, _, _ = identity()
    runner.verify_sql_identity(str(runner.DATA), "123456789", marker)


def test_test_totals_record_failures_and_skips_without_fixed_historical_count():
    document = ET.fromstring('<testsuites><testsuite><testcase/><testcase><failure/></testcase><testcase><error/></testcase><testcase><skipped/></testcase></testsuite></testsuites>')
    assert runner.summarize_tests(document) == {"tests": 4, "failed": 2, "skipped": 1}
    assert runner.summarize_tests(ET.fromstring('<testsuites/>')) == {"tests": 0, "failed": 0, "skipped": 0}


def test_source_scope_keeps_exact_new_integration_and_policy_files():
    assert runner.TEST_FILES == (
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
    assert runner.REVISION == "0018_case_and_policy_desk"


def test_the_runner_works_in_the_folder_it_was_copied_to():
    here = Path(__file__).resolve().parents[2]

    assert runner.ROOT == here
    assert runner.RUN.is_relative_to(here)
