"""The DB01 runner refuses changed migrations and records every backend file it runs.

No PostgreSQL is started. Sources are copied to a temporary folder, and the two held
website tests are represented by empty files, so their contents are never read.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from qa.engineering import run_disposable_engineering_tests as runner

MIGRATIONS = "backend/migrations/versions/"


@pytest.fixture
def copied_sources(tmp_path, monkeypatch):
    for name in runner.SOURCE_FILES:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if name.startswith("backend/"):
            shutil.copyfile(runner.ROOT / name, target)
        else:
            target.touch()
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    return tmp_path


def test_unchanged_migrations_are_accepted(copied_sources):
    assert set(runner.source_hashes()) == set(runner.SOURCE_FILES)


@pytest.mark.parametrize(
    "name",
    [
        "0006_order_policy_context.py",
        "0007_staff_case_workflow.py",
        "0007_staff_case_workflow.sql",
        "0008_escalation_reason_permission.py",
        "0008_escalation_reason_permission.sql",
        "0009_message_role_length.py",
        "0010_manager_role.py",
        "0010_manager_role.sql",
        "0011_refund_flow.py",
        "0011_refund_flow.sql",
        "0012_customer_messages.py",
        "0012_customer_messages.sql",
    ],
)
def test_a_changed_migration_blocks_the_run(copied_sources, name):
    with (copied_sources / MIGRATIONS / name).open("a", encoding="utf-8") as stream:
        stream.write("\n-- changed")
    with pytest.raises(runner.RunBlocked):
        runner.source_hashes()


def test_every_backend_module_the_app_loads_is_recorded():
    # A separate process, so modules loaded by other tests do not count.
    listing = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            "import sys, retail.app; print(*(m.__file__ for n, m in sys.modules.items()"
            " if n.startswith('retail.')), sep='\\n')",
        ],
        cwd=runner.ROOT / "backend",
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split("\n")
    loaded = {
        Path(line.strip()).relative_to(runner.ROOT).as_posix() for line in listing if line.strip()
    }
    assert "backend/retail/inspector.py" in loaded
    assert loaded <= set(runner.SOURCE_FILES)
