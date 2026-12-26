import runpy
from pathlib import Path

import pytest
from retail.models import Order
from sqlalchemy.dialects.postgresql.psycopg import PGDialect_psycopg

from qa.engineering.conftest import guarded_test_url
from qa.engineering.run_disposable_engineering_tests import DATABASE


@pytest.mark.parametrize(
    "query",
    [
        "host=192.0.2.30&dbname=retail_m1_dev&user=unexpected_role",
        "hostaddr=192.0.2.30",
        "service=unapproved_service",
        "options=-csearch_path%3Dpublic",
    ],
)
def test_query_cannot_replace_checked_test_connection_identity(query: str) -> None:
    raw = f"postgresql+psycopg://m1_migrator@127.0.0.1:55433/{DATABASE}?" + query
    with pytest.raises(ValueError):
        guarded_test_url(raw, "m1_migrator")


@pytest.mark.parametrize("role", ["m1_migrator", "m1_runtime"])
def test_canonical_guard_matches_effective_dialect_identity(role: str) -> None:
    url = guarded_test_url(
        f"postgresql+psycopg://{role}@127.0.0.1:55433/{DATABASE}", role
    )
    _, effective = PGDialect_psycopg().create_connect_args(url)
    assert (
        effective["host"],
        effective["dbname"],
        effective["user"],
        effective["port"],
    ) == (
        "127.0.0.1",
        DATABASE,
        role,
        55433,
    )


def test_legacy_order_metadata_has_no_generated_policy_binding() -> None:
    column = Order.__table__.c.policy_context
    assert column.nullable
    assert column.default is None
    assert column.server_default is None


def test_policy_history_downgrade_fails_closed_without_database_access() -> None:
    migration = (
        Path(__file__).resolve().parents[2]
        / "backend/migrations/versions/0006_order_policy_context.py"
    )
    namespace = runpy.run_path(str(migration))
    with pytest.raises(RuntimeError, match="history destruction is disabled"):
        namespace["downgrade"]()
