"""Shops stay apart and a case can be taken over, with and without the row rules of PostgreSQL.

The owner of the tables skips the row rules. Migrations, the clean-up and `staff-access` use that
account, so there the shop filters in the queries are the only wall.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from retail.app import create_app
from retail.cli import scoped_merchant, set_staff_access
from retail.models import AuditEvent, Order, SessionRecord
from retail.privacy import cleanup_merchant
from retail.support_models import SupportConversation, SupportEscalation, SupportMessage
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from qa.engineering.pg012_helpers import (
    VARIANTS,
    Desk,
    buy,
    registered,
    signed_in_desk,
    waiting_case,
    write,
)


@pytest.fixture(params=["row rules and filters", "filters alone"])
def app(engineering_environment, request):
    if request.param == "row rules and filters":
        return engineering_environment["app"]
    settings = engineering_environment["app"].state.settings
    return create_app(settings, engineering_environment["migration_engine"])


@pytest.fixture
def engine(engineering_environment):
    return engineering_environment["migration_engine"]


def test_one_shop_never_reaches_the_other(app, engine):
    people = {slug: registered(app, slug) for slug in ("juniper", "harbor")}
    orders = {slug: buy(person) for slug, person in people.items()}
    chats = {slug: waiting_case(person) for slug, person in people.items()}
    desks = {slug: signed_in_desk(app, engine, slug) for slug in people}
    for own, other in (("juniper", "harbor"), ("harbor", "juniper")):
        person, desk = people[own], desks[own]
        get = person.client.get
        assert get(f"{person.base}/orders/{orders[own]}").status_code == 200
        assert get(f"{person.base}/orders/{orders[other]}").status_code == 404
        assert get(f"{person.base}/support/conversations/{chats[other]}").status_code == 404
        assert write(person, chats[other], "Hello").status_code == 404
        assert person.put(VARIANTS[other]).status_code == 404
        listed = get(f"{person.base}/orders").text
        assert orders[own] in listed and orders[other] not in listed

        cases = desk.look().text
        assert chats[own] in cases and chats[other] not in cases
        assert desk.claim(chats[other]) == 404
        assert desk.look(chats[other]).status_code == 404
        assert desk.reply(chats[other]) == 404
        move = {"to_state": "shipped", "stable_key": "pg012-" + uuid4().hex}
        path = f"{desk.base}/orders/{orders[other]}/transitions"
        assert desk.client.post(path, json=move).status_code == 404
        assert desk.claim(chats[own]) == 200
        assert desk.reply(chats[own]) == 200


def test_the_owner_of_the_tables_really_skips_the_row_rules(engineering_environment):
    """Otherwise "filters alone" above would not test the filters."""
    for slug in ("juniper", "harbor"):
        buy(registered(engineering_environment["app"], slug))
    seen = {}
    for name in ("migration_engine", "runtime_engine"):
        with Session(engineering_environment[name]) as db:
            scoped_merchant(db, "juniper")
            seen[name] = db.scalar(select(func.count(func.distinct(Order.merchant_id))))
    assert seen == {"migration_engine": 2, "runtime_engine": 1}


def test_a_colleague_takes_over_and_the_old_sign_in_is_gone(app, engine):
    chat = waiting_case(registered(app))
    first, colleague, third = (signed_in_desk(app, engine) for _ in range(3))
    stranger = signed_in_desk(app, engine, "harbor")
    assert first.claim(chat) == 200
    assert colleague.claim(chat) == 409
    set_staff_access(engine, "juniper", first.email, active=False)
    assert first.look(chat).status_code == 401
    case = next(c for c in colleague.look().json()["cases"] if c["conversation_id"] == chat)
    assert case["needs_takeover"] is True and case["assigned_to_me"] is False
    assert stranger.claim(chat) == 404
    assert colleague.claim(chat) == 200
    assert colleague.reply(chat) == 200 and colleague.reply(chat, "notes") == 200
    assert third.claim(chat) == 409
    with Session(engine) as db:
        actors = db.scalars(
            select(AuditEvent.actor_id).where(
                AuditEvent.event == "support.case_taken_over", AuditEvent.target_ref == chat
            )
        ).all()
    assert actors == [colleague.user_id]

    set_staff_access(engine, "juniper", first.email, active=True)
    assert first.look().status_code == 401
    returned = Desk(app, first.email)
    assert returned.sign_in() == 200
    assert returned.look(chat).status_code == 404


def test_switching_off_one_shops_account_leaves_the_same_address_in_the_other(app, engine):
    email = f"both-{uuid4().hex}@example.com"
    juniper = signed_in_desk(app, engine, "juniper", email)
    harbor = signed_in_desk(app, engine, "harbor", email)
    set_staff_access(engine, "juniper", email, active=False)
    assert juniper.look().status_code == 401
    assert harbor.look().status_code == 200


def test_the_clean_up_of_one_shop_leaves_the_other_alone(app, engine):
    old = datetime.now(UTC) - timedelta(days=91)
    people = {slug: registered(app, slug) for slug in ("juniper", "harbor")}
    chats = {slug: waiting_case(person) for slug, person in people.items()}
    with Session(engine) as db, db.begin():
        for model in (SupportMessage, SupportEscalation):
            db.execute(
                update(model)
                .where(model.conversation_id.in_(chats.values()))
                .values(created_at=old)
            )
        db.execute(
            update(SupportConversation)
            .where(SupportConversation.id.in_(chats.values()))
            .values(updated_at=old)
        )
        db.execute(
            update(SessionRecord)
            .where(SessionRecord.user_id.in_([p.user["id"] for p in people.values()]))
            .values(created_at=old)
        )
    with Session(engine) as db, db.begin():
        cleanup_merchant(db, scoped_merchant(db, "juniper"))

    def number_left(db, model, condition):
        return db.scalar(select(func.count()).select_from(model).where(condition))

    left = {}
    with Session(engine) as db:
        for slug, chat in chats.items():
            left[slug] = {
                "messages": number_left(db, SupportMessage, SupportMessage.conversation_id == chat),
                "requests": number_left(
                    db, SupportEscalation, SupportEscalation.conversation_id == chat
                ),
                "sign-ins": number_left(
                    db, SessionRecord, SessionRecord.user_id == people[slug].user["id"]
                ),
                "chat": db.get(SupportConversation, chat).status,
            }
    assert left == {
        "juniper": {"messages": 0, "requests": 0, "sign-ins": 0, "chat": "closed"},
        "harbor": {"messages": 2, "requests": 1, "sign-ins": 1, "chat": "escalated"},
    }
