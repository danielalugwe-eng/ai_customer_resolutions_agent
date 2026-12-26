"""Run the older database test suites on the SQLite stand-in instead of PostgreSQL.

The tests are imported unchanged; only the fixture that supplies the database is replaced.
Tests that need a PostgreSQL feature are skipped by name, with the reason.
"""
# ruff: noqa: F403

import re

import pytest
import sqlalchemy
from qa.engineering import test_policy_context
from qa.engineering.test_engineering_features_integration import *
from qa.engineering.test_policy_context import *
from qa.image_policy_finalization_2026_11_22 import test_images_and_policy_boundaries
from qa.image_policy_finalization_2026_11_22.test_images_and_policy_boundaries import *
from qa.milestone_1.conftest import Shopper
from qa.milestone_2 import test_support_security
from qa.milestone_2.test_continuity import *
from qa.milestone_2.test_support_security import *
from qa.session_005.standin import UtcDateTime, standin_engine, standin_settings
from sqlalchemy import JSON, Uuid, bindparam

from retail.app import create_app
from retail.models import Base

NEEDS_POSTGRESQL = {
    "test_only_the_restricted_account_may_run_the_application": "database accounts",
    "test_runtime_can_update_escalation_reason_only_for_visible_merchant": "database role rights",
    "test_runtime_role_cannot_rewrite_order_policy_context": "database role rights",
    "test_runtime_rls_and_policy_write_denial": "row-level security",
    "test_policy_constraint_is_literal_ddl_without_embedded_bind_parameters": (
        "a constraint the stand-in leaves out; it runs in its own file"
    ),
    "test_database_rejects_fabricated_policy_authority": "a constraint the stand-in leaves out",
    "test_legacy_null_is_projected_for_review_without_backfill": "the migrated schema",
    "test_concurrent_same_request_creates_one_message_pair": "row locks",
}
for test_name, need in NEEDS_POSTGRESQL.items():
    globals()[test_name] = pytest.mark.skip(reason=f"Needs PostgreSQL: {need}")(
        globals()[test_name]
    )

JSON_COLUMNS = {"record", "trace"}
DATE_VALUES = {"old", "expired"}


def standin_text(sql):
    """The test's own SQL, with the types PostgreSQL would have worked out by itself."""
    rows = re.fullmatch(r"SELECT row_to_json\(t\)::text FROM (\w+) t ORDER BY id", sql)
    if rows:
        columns = ", ".join(Base.metadata.tables[rows[1]].columns.keys())
        sql = f"SELECT json_array({columns}) FROM {rows[1]} ORDER BY id"
    statement = sqlalchemy.text(sql)
    for name in re.findall(r"(?<!:):(\w+)", sql):
        if name == "id" and "subject_id" not in sql:
            statement = statement.bindparams(bindparam(name, type_=Uuid(as_uuid=False)))
        elif name in DATE_VALUES:
            statement = statement.bindparams(bindparam(name, type_=UtcDateTime()))
    selected = re.match(r"SELECT (\w+) FROM", sql)
    if selected and selected[1] in JSON_COLUMNS:
        return statement.columns(**{selected[1]: JSON})
    return statement


@pytest.fixture(autouse=True)
def typed_sql(monkeypatch):
    for module in (test_policy_context, test_images_and_policy_boundaries, test_support_security):
        monkeypatch.setattr(module, "text", standin_text)


@pytest.fixture
def qa_environment(tmp_path):
    engine = standin_engine(tmp_path / "standin.db")
    settings = standin_settings(False, ["http://127.0.0.1:5173"])
    yield {
        "app": create_app(settings, engine),
        "migration_engine": engine,
        "runtime_engine": engine,
        "settings": settings,
    }
    engine.dispose()


@pytest.fixture
def engineering_environment(qa_environment):
    return qa_environment


@pytest.fixture
def isolated_environment(qa_environment):
    return qa_environment


@pytest.fixture
def shopper(qa_environment):
    customer = Shopper(qa_environment["app"])
    customer.register()
    yield customer
    customer.close()


@pytest.fixture
def buyer(shopper):
    return shopper


@pytest.fixture
def engineering_shopper(shopper):
    return shopper
