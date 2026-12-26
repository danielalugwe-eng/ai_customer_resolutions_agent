"""The PG012 tests may run only once on PostgreSQL. This tries their steps on SQLite first.

SQLite has no row locks, no accounts and no backup tools. So actions that should meet run one after
the other here, and backing up, restoring and upgrading do nothing. This finds mistakes in the
tests. It proves nothing about PostgreSQL.
"""
# ruff: noqa: F403

import pytest
from retail.app import create_app
from retail.models import Order
from retail.support_models import SupportEscalation
from sqlalchemy import select, text, update

from qa.engineering import test_pg012_locks, test_pg012_release_steps
from qa.engineering.test_pg012_locks import *
from qa.engineering.test_pg012_release_steps import *
from qa.engineering.test_pg012_shop_and_staff import *
from qa.engineering.test_pg012_shop_and_staff import app as either_app
from qa.session_005.standin import standin_engine, standin_settings

ONLY_POSTGRESQL = (
    "test_this_database_notices_a_deadlock",
    "test_a_sign_in_while_the_account_is_switched_off",
    "test_a_reply_a_deletion_and_the_clean_up_in_any_order",
    "test_the_owner_of_the_tables_really_skips_the_row_rules",
)
for name in ONLY_POSTGRESQL:
    globals()[name] = pytest.mark.skip(reason="Needs PostgreSQL")(globals()[name])

app = either_app


@pytest.fixture(scope="module")
def engineering_environment(tmp_path_factory):
    engine = standin_engine(tmp_path_factory.mktemp("rehearsal") / "pg012.db")
    settings = standin_settings(False, ["http://127.0.0.1:5173"])
    yield {
        "app": create_app(settings, engine),
        "migration_engine": engine,
        "runtime_engine": engine,
    }
    engine.dispose()


def one_after_the_other(engine, held, identifier, actions, free=None):
    return [action() for action in actions]


class PretendRelease:
    shared = None

    def __init__(self, name):
        self.engine = self.runtime = PretendRelease.shared
        self.at = test_pg012_release_steps.OLD

    def upgrade(self, settings, version):
        self.at = version
        if version == test_pg012_release_steps.NEW:
            # The one step of migration 0018 that changes saved rows.
            claimed = SupportEscalation.assigned_staff_id.is_not(None)
            with self.engine.begin() as db:
                db.execute(update(SupportEscalation).where(claimed).values(handling="person"))

    def version(self):
        return self.at

    def content(self):
        return {}

    def back_up(self, path):
        assert not path.exists()

    def restore(self, path):
        pass

    def orders_the_application_sees(self, merchant_id):
        with self.engine.connect() as db:
            orders = select(Order.reference).where(
                Order.merchant_id == merchant_id, Order.reference.like("OLD-%")
            )
            return set(), set(db.scalars(orders))


@pytest.fixture(autouse=True)
def without_postgresql(monkeypatch, engineering_environment):
    monkeypatch.setattr(test_pg012_locks, "meet", one_after_the_other)
    monkeypatch.setattr(test_pg012_locks, "ROUNDS", 2)
    monkeypatch.setattr(PretendRelease, "shared", engineering_environment["migration_engine"])
    monkeypatch.setattr(test_pg012_release_steps, "Release", PretendRelease)
    monkeypatch.setattr(test_pg012_release_steps, "CreateSchema", lambda name: text("SELECT 1"))
