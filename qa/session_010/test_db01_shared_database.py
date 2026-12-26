"""The DB01 database tests, in DB01's order, over ONE shared database as DB01 does.

DB01 runs once and creates one database for all its tests. The Session 008 stand-in gives each
test a new database, so it cannot show a test that expects an empty one. This file can, offline.
It was added after the independent review found such a test (F1-17).

Run:  backend/.venv/Scripts/python.exe -B -X utf8 -m pytest -p no:cacheprovider -q qa/session_010
"""
# ruff: noqa: F403

import pytest
from retail.app import create_app

from qa.engineering import test_policy_context
from qa.engineering.test_engineering_features_integration import *
from qa.engineering.test_policy_context import *
from qa.milestone_1.conftest import Shopper
from qa.session_005.standin import standin_engine, standin_settings
from qa.session_008 import test_database_suites_on_standin as session_008

for name in session_008.NEEDS_POSTGRESQL:
    if name in globals():
        globals()[name] = pytest.mark.skip(reason="Needs PostgreSQL")(globals()[name])


@pytest.fixture(autouse=True)
def typed_sql(monkeypatch):
    monkeypatch.setattr(test_policy_context, "text", session_008.standin_text)


@pytest.fixture(scope="session")
def engineering_environment(tmp_path_factory):
    engine = standin_engine(tmp_path_factory.mktemp("shared") / "db01.db")
    settings = standin_settings(False, ["http://127.0.0.1:5173"])
    yield {
        "app": create_app(settings, engine),
        "migration_engine": engine,
        "runtime_engine": engine,
        "schema": "shared",
    }
    engine.dispose()


@pytest.fixture(scope="module")
def isolated_environment(engineering_environment):
    return engineering_environment


@pytest.fixture
def engineering_shopper(engineering_environment):
    shopper = Shopper(engineering_environment["app"])
    shopper.register()
    yield shopper
    shopper.close()
