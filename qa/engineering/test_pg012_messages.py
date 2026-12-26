"""Customer messages, for what only PostgreSQL can show: rights, shop rows and two at once."""

from datetime import UTC, datetime, timedelta
from functools import partial
from uuid import uuid4

import pytest
from retail.cli import scoped_merchant
from retail.models import CustomerMessage, Merchant, Order, User
from retail.orders import advance_due, advance_order
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from qa.engineering.pg012_helpers import buy, new_staff, registered, signed_in_desk, waiting_case
from qa.engineering.test_pg012_locks import PERSON, clean_up, leave, meet_by_turns

NO_RIGHT = "42501"
UNIQUE = "23505"
ROUNDS = 6


@pytest.fixture
def app(engineering_environment):
    return engineering_environment["app"]


@pytest.fixture
def engine(engineering_environment):
    return engineering_environment["migration_engine"]


@pytest.fixture
def runtime(engineering_environment):
    return engineering_environment["runtime_engine"]


def as_application(runtime, merchant_id, step):
    with Session(runtime) as db, db.begin():
        db.execute(
            text("SELECT set_config('retail.merchant_id', :shop, true)"), {"shop": merchant_id}
        )
        return step(db)


def ship(engine, order_id, staff_id):
    with Session(engine) as db, db.begin():
        staff = db.get_one(User, staff_id)
        merchant = db.get_one(Merchant, staff.merchant_id)
        return advance_order(
            db, merchant, staff, order_id, "shipped", "pg-ship-" + order_id, datetime.now(UTC)
        )


def messages_of(engine, shopper):
    with Session(engine) as db:
        return db.scalar(
            select(func.count())
            .select_from(CustomerMessage)
            .where(CustomerMessage.customer_id == shopper.user["id"])
        )


def test_the_whole_way_through_the_website_as_the_restricted_account(app, engine):
    shopper = registered(app)
    order_id = buy(shopper)
    desk = signed_in_desk(app, engine)
    moved = desk.client.post(
        f"{desk.base}/orders/{order_id}/transitions",
        json={"to_state": "shipped", "stable_key": "pg-messages-" + uuid4().hex},
    )
    assert moved.status_code == 200, moved.text
    chat = waiting_case(shopper)
    assert desk.claim(chat) == 200 and desk.reply(chat) == 200
    found = shopper.client.get(shopper.base + "/messages").json()["messages"]
    assert [row["kind"] for row in found] == ["staff_reply", "order_shipped"]
    read = shopper.client.post(shopper.base + "/messages/read", json={"ids": [found[0]["id"]]})
    assert read.json() == {"unread": 1}
    sent = desk.client.get(desk.base + "/outbox").json()["emails"]
    assert {row["id"] for row in found} <= {row["id"] for row in sent}


def test_the_application_may_only_mark_a_message_as_read(app, engine, runtime):
    shopper = registered(app)
    ship(engine, buy(shopper), new_staff(engine)[1])
    shop = shopper.user["merchant_id"]
    for change in ("body = 'Another text'", "customer_id = id", "created_at = now()"):
        with pytest.raises(DBAPIError) as refusal:
            as_application(
                runtime,
                shop,
                lambda db, c=change: db.execute(text(f"UPDATE customer_messages SET {c}")),
            )
        assert refusal.value.orig.sqlstate == NO_RIGHT


def test_another_shop_cannot_see_write_or_delete_a_message(app, engine, runtime):
    shopper, neighbour = registered(app), registered(app, "harbor")
    order_id = buy(shopper)
    ship(engine, order_id, new_staff(engine)[1])
    other = neighbour.user["merchant_id"]
    seen = as_application(
        runtime,
        other,
        lambda db: db.scalar(
            select(func.count())
            .select_from(CustomerMessage)
            .where(CustomerMessage.customer_id == shopper.user["id"])
        ),
    )
    assert seen == 0
    as_application(runtime, other, lambda db: db.execute(text("DELETE FROM customer_messages")))
    assert messages_of(engine, shopper) == 1
    foreign = CustomerMessage(
        merchant_id=shopper.user["merchant_id"],
        customer_id=shopper.user["id"],
        kind="staff_reply",
        source_id=str(uuid4()),
        subject="Invented",
        body="Invented",
    )

    def insert(db):
        db.add(foreign)
        db.flush()

    with pytest.raises(DBAPIError) as refusal:
        as_application(runtime, other, insert)
    assert refusal.value.orig.sqlstate == NO_RIGHT


def test_the_same_event_cannot_be_told_twice(app, engine):
    shopper = registered(app)
    order_id = buy(shopper)
    ship(engine, order_id, new_staff(engine)[1])
    with Session(engine) as db, pytest.raises(DBAPIError) as refusal:
        db.add(
            CustomerMessage(
                merchant_id=shopper.user["merchant_id"],
                customer_id=shopper.user["id"],
                kind="order_shipped",
                source_id=order_id,
                order_id=order_id,
                subject="Again",
                body="Again",
            )
        )
        db.flush()
    assert refusal.value.orig.sqlstate == UNIQUE


def test_an_order_moves_while_its_customer_deletes_the_account(app, engine):
    staff_id = new_staff(engine)[1]
    for number in range(ROUNDS):
        shopper = registered(app)
        order_id = buy(shopper)
        results = meet_by_turns(
            number,
            engine,
            PERSON,
            shopper.user["id"],
            partial(ship, engine, order_id, staff_id),
            partial(leave, shopper),
        )
        assert results == ["shipped", 204]
        assert messages_of(engine, shopper) == 0
        with Session(engine) as db:
            assert db.get_one(Order, order_id).status == "shipped"


def test_the_clean_up_leaves_a_message_that_is_in_use(app, engine):
    shopper = registered(app)
    ship(engine, buy(shopper), new_staff(engine)[1])
    mine = CustomerMessage.customer_id == shopper.user["id"]
    with Session(engine) as db, db.begin():
        db.execute(
            update(CustomerMessage)
            .where(mine)
            .values(created_at=datetime.now(UTC) - timedelta(days=91))
        )
    with Session(engine) as holder, holder.begin():
        assert holder.scalar(select(CustomerMessage.id).where(mine).with_for_update())
        clean_up(engine)
    assert messages_of(engine, shopper) == 1
    clean_up(engine)
    assert messages_of(engine, shopper) == 0


def due_batch(engine, staff_id):
    with Session(engine) as db, db.begin():
        return advance_due(db, scoped_merchant(db, "juniper"), db.get_one(User, staff_id))


def test_a_due_batch_and_the_clean_up_both_finish_on_the_same_customer(app, engine):
    # Written for review finding 1. Not yet run: a PostgreSQL run needs the owner's yes.
    staff_id = new_staff(engine)[1]
    old = datetime.now(UTC) - timedelta(hours=25)
    for number in range(ROUNDS):
        shopper = registered(app)
        order_id = buy(shopper)
        with Session(engine) as db, db.begin():
            db.execute(
                update(User)
                .where(User.id == shopper.user["id"])
                .values(kind="demo", created_at=old)
            )
            db.execute(
                update(Order)
                .where(Order.id == order_id)
                .values(next_transition_at=datetime.now(UTC) - timedelta(minutes=1))
            )
        results = meet_by_turns(
            number,
            engine,
            PERSON,
            shopper.user["id"],
            partial(due_batch, engine, staff_id),
            partial(clean_up, engine),
        )
        batch_count, clean_counts = results
        assert isinstance(batch_count, int) and isinstance(clean_counts, dict), results
        with Session(engine) as db:
            assert db.get_one(Order, order_id).status != "processing"
