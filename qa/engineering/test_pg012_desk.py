"""Session 024 on PostgreSQL: people on a chat, and shop rules approved by two Managers.

Covers what SQLite cannot: the column permissions and row rules of migration 0018.
"""

import sys
from importlib import import_module
from uuid import uuid4

import pytest
from retail.models import Base, User
from retail.settings import ROOT
from retail.support_models import PolicyVersion
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from qa.engineering.pg012_helpers import registered, signed_in_desk, waiting_case, write

TEXT = "Fictional shipping rules for this test only. "


@pytest.fixture
def app(engineering_environment):
    return engineering_environment["app"]


@pytest.fixture
def engine(engineering_environment):
    return engineering_environment["migration_engine"]


def test_a_person_takes_over_asks_and_hands_back(app, engine):
    shopper, desk = registered(app), signed_in_desk(app, engine)
    chat = waiting_case(shopper)
    assert desk.claim(chat) == 200
    assert desk.reply(chat, "questions") == 200
    assert desk.look(chat).json()["handling"] == "waiting_for_customer"
    answered = write(shopper, chat, "The blue one.").json()
    assert (answered["handling"], answered["messages"][-1]["role"]) == ("person", "customer")
    hand_back = f"{desk.cases}/{chat}/hand-back"
    assert desk.client.post(hand_back).status_code == 409
    assert desk.reply(chat) == 200
    assert desk.client.post(hand_back).status_code == 200
    answered = write(shopper, chat, "Where is my order?").json()
    assert (answered["handling"], answered["messages"][-1]["role"]) == ("assistant", "assistant")


def manager(app, engine):
    desk = signed_in_desk(app, engine)
    with Session(engine) as db, db.begin():
        db.execute(update(User).where(User.id == desk.user_id).values(senior=True))
    return desk


def test_a_manager_takes_over_from_a_working_colleague(app, engine):
    chat = waiting_case(registered(app))
    desk, boss = signed_in_desk(app, engine), manager(app, engine)
    assert desk.claim(chat) == 200
    assert signed_in_desk(app, engine).claim(chat) == 409
    assert boss.claim(chat) == 200
    assert desk.reply(chat) == 404


def test_the_upgrade_program_counts_every_table_and_sees_other_programs(engine, monkeypatch):
    monkeypatch.setattr(sys, "path", [str(ROOT / "scripts/m1"), *sys.path])
    program = import_module("upgrade_demo_database")
    with engine.connect() as db, engine.connect() as other:
        other.execute(text("SELECT 1"))
        # Without this option the driver reads the %I in the question as a value to fill in.
        whole = {"no_parameters": True}
        counted = db.exec_driver_sql(program.COUNTS, execution_options=whole).scalar_one()
        assert int(db.exec_driver_sql(program.OTHER_CONNECTIONS).scalar_one()) >= 1
        for name, table in Base.metadata.tables.items():
            rows = db.scalar(select(func.count()).select_from(table))
            assert int(counted[name]) == rows, name


def draft(desk, content):
    reply = desk.client.post(
        desk.base + "/manager/policies", json={"policy_key": "shipping", "content": content}
    )
    assert reply.status_code == 201, reply.text
    (rules,) = (row for row in reply.json()["policies"] if row["key"] == "shipping")
    return next(row["id"] for row in rules["versions"] if row["state"] == "draft")


def approve(desk, policy_id):
    return desk.client.post(f"{desk.base}/manager/policies/{policy_id}/approve", json={})


def test_two_managers_change_the_rules_and_the_database_guards_them(
    engineering_environment, app, engine
):
    ann, ben = manager(app, engine), manager(app, engine)
    first = draft(ann, TEXT + "One.")
    assert approve(ann, first).status_code == 403
    assert approve(ben, first).status_code == 200
    second = draft(ben, TEXT + "Two.")
    assert approve(ann, second).status_code == 200
    with Session(engine) as db:
        old, new = db.get(PolicyVersion, first), db.get(PolicyVersion, second)
        shop = old.merchant_id
    try:
        assert old.effective_until == new.effective_from and new.effective_until is None
        waiting = draft(ann, TEXT + "Three.")
        with Session(engine) as db, db.begin():
            seeded = PolicyVersion(
                merchant_id=shop,
                policy_key="shipping",
                version="no-author-" + uuid4().hex[:8],
                content=TEXT + "Nobody signed this.",
                content_sha256="0" * 64,
                source="Fictional test text",
                status="draft",
            )
            db.add(seeded)
            db.flush()
            unauthored = seeded.id
        columns = "id, merchant_id, policy_key, version, content, content_sha256, source, status"
        forged = (
            f"INSERT INTO policy_versions ({columns}, approval_reference, effective_from)"
            " VALUES (:id, :shop, 'shipping', 'forged', 'x', 'x', 'x', 'approved', 'x', now())"
        )
        for statement, rule in (
            (forged, "row-level security"),
            ("UPDATE policy_versions SET content = 'x' WHERE id = :id", "permission denied"),
            ("DELETE FROM policy_versions WHERE id = :id", "permission denied"),
            (
                "UPDATE policy_versions SET status = 'approved', approval_reference = 'x',"
                " effective_from = now() WHERE id = :id",
                "policy_versions_desk_approval_check",
            ),
            (
                "UPDATE policy_versions SET approved_by = drafted_by WHERE id = :id",
                "policy_versions_two_people_check",
            ),
        ):
            with app.state.engine.connect() as db:
                db.execute(text("SELECT set_config('retail.merchant_id', :s, true)"), {"s": shop})
                values = {"id": str(uuid4()) if statement == forged else waiting, "shop": shop}
                if ":shop" not in statement:
                    del values["shop"]
                with pytest.raises(DBAPIError, match=rule):
                    db.execute(text(statement), values)
        with app.state.engine.connect() as db:
            # A row that a rule hides from an UPDATE is left alone, without an error.
            db.execute(text("SELECT set_config('retail.merchant_id', :s, true)"), {"s": shop})
            change = text("UPDATE policy_versions SET status = 'deprecated' WHERE id = :id")
            assert db.execute(change, {"id": unauthored}).rowcount == 0
            assert db.execute(change, {"id": waiting}).rowcount == 1
        second_draft = ann.client.post(
            ann.base + "/manager/policies",
            json={"policy_key": "shipping", "content": TEXT + "Four."},
        )
        assert second_draft.json()["error"]["code"] == "DRAFT_WAITING"
    finally:
        # The database is shared by every test in the run, so no rule may stay in force.
        with Session(engine) as db, db.begin():
            db.execute(
                update(PolicyVersion)
                .where(PolicyVersion.content.startswith(TEXT))
                .values(status="deprecated")
            )
    with Session(engine) as db:
        assert (
            db.scalars(
                select(PolicyVersion.status).where(PolicyVersion.id.in_([first, second, waiting]))
            ).all()
            == ["deprecated"] * 3
        )
