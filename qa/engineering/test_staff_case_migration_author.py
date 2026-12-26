"""Offline checks for the forward-only assigned-staff case migration."""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest
from retail.support_models import SupportEscalation, SupportMessage
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

ROOT = Path(__file__).resolve().parents[2]
MIGRATION_PATH = ROOT / "backend/migrations/versions/0007_staff_case_workflow.py"
REASON_MIGRATION_PATH = ROOT / "backend/migrations/versions/0008_escalation_reason_permission.py"


def load_migration(path: Path, module_name: str):
    spec = spec_from_file_location(module_name, path)
    assert spec is not None and spec.loader is not None
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


def test_migration_passes_the_exact_approved_sql_to_its_database_bind(
    monkeypatch: pytest.MonkeyPatch,
):
    migration = load_migration(MIGRATION_PATH, "staff_case_migration")
    statements = []

    class OfflineBind:
        def exec_driver_sql(self, statement: str) -> None:
            statements.append(statement)

    monkeypatch.setattr(migration.op, "get_bind", lambda: OfflineBind())
    migration.upgrade()

    sql = statements[0].lower()
    assert statements == [
        MIGRATION_PATH.with_suffix(".sql").read_text(encoding="utf-8")
    ]
    assert migration.revision == "0007_staff_case_workflow"
    assert migration.down_revision == "0006_order_policy_context"
    assert "add column assigned_staff_id uuid" in sql
    assert "add column actor_id uuid" in sql
    assert "foreign key (merchant_id, assigned_staff_id)" in sql
    assert "foreign key (merchant_id, actor_id)" in sql
    assert "role in ('customer', 'assistant', 'staff', 'internal_note')" in sql
    assert (
        "grant update (assigned_staff_id) on support_escalations to m1_runtime" in sql
    )
    assert "grant update on support_escalations" not in sql
    assert (
        "drop table" not in sql and "delete from" not in sql and "truncate" not in sql
    )


def test_runtime_models_enforce_staff_actor_and_merchant_relationships():
    message_ddl = str(
        CreateTable(SupportMessage.__table__).compile(dialect=postgresql.dialect())
    )
    case_ddl = str(
        CreateTable(SupportEscalation.__table__).compile(dialect=postgresql.dialect())
    )

    assert "actor_id UUID" in message_ddl
    assert "FOREIGN KEY(merchant_id, actor_id)" in message_ddl
    assert "role IN ('customer','assistant','staff','internal_note')" in message_ddl
    assert "assigned_staff_id UUID" in case_ddl
    assert "FOREIGN KEY(merchant_id, assigned_staff_id)" in case_ddl


def test_migration_refuses_a_destructive_downgrade():
    migration = load_migration(MIGRATION_PATH, "staff_case_migration")

    with pytest.raises(RuntimeError, match="history destruction is disabled"):
        migration.downgrade()


def test_escalation_reason_migration_grants_only_the_required_column(
    monkeypatch: pytest.MonkeyPatch,
):
    migration = load_migration(REASON_MIGRATION_PATH, "escalation_reason_migration")
    statements = []

    class OfflineBind:
        def exec_driver_sql(self, statement: str) -> None:
            statements.append(statement)

    monkeypatch.setattr(migration.op, "get_bind", lambda: OfflineBind())
    migration.upgrade()

    sql = " ".join(statements[0].lower().split())
    assert statements == [REASON_MIGRATION_PATH.with_suffix(".sql").read_text(encoding="utf-8")]
    assert migration.revision == "0008_escalation_reason"
    assert migration.down_revision == "0007_staff_case_workflow"
    assert sql == "grant update (reason) on support_escalations to m1_runtime;"


def test_escalation_reason_migration_refuses_downgrade():
    migration = load_migration(REASON_MIGRATION_PATH, "escalation_reason_migration")

    with pytest.raises(RuntimeError, match="forward-only"):
        migration.downgrade()
