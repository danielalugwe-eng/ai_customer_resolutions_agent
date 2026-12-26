"""Two people act on the same case at the same moment. Only PostgreSQL has the locks for this.

A separate connection first holds one row. Each action starts and must be seen waiting before the
next one starts, so the meeting is certain and its order is known. Then the row is let go.
"""

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from functools import partial
from threading import Barrier
from uuid import uuid4

import pytest
from retail.cli import scoped_merchant, set_staff_access
from retail.item_cancellation import policy_in_force
from retail.models import AuditEvent, OrderItem, SessionRecord, User, Variant
from retail.privacy import cleanup_merchant
from retail.support_models import (
    PolicyVersion,
    SupportConversation,
    SupportEscalation,
    SupportMessage,
)
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from qa.engineering.pg012_helpers import (
    Desk,
    assign,
    new_staff,
    registered,
    signed_in_desk,
    waiting_case,
    write,
)

ROUNDS = 20
CHAT = "SELECT id FROM support_conversations WHERE id = :id FOR UPDATE"
REQUEST = "SELECT id FROM support_escalations WHERE conversation_id = :id FOR UPDATE"
PERSON = "SELECT id FROM users WHERE id = :id FOR UPDATE"
# These two find nothing while somebody else holds the row.
FREE_REQUEST = REQUEST + " SKIP LOCKED"
FREE_ORDER = "SELECT id FROM orders WHERE id = :id FOR UPDATE SKIP LOCKED"
FREE_SIGN_IN = "SELECT id FROM sessions WHERE id = :id FOR UPDATE SKIP LOCKED"
WAITING = text(
    "SELECT count(DISTINCT l.pid) FROM pg_locks l JOIN pg_stat_activity a ON a.pid = l.pid"
    " WHERE NOT l.granted AND a.usename IN ('m1_migrator', 'm1_runtime')"
)


@pytest.fixture
def app(engineering_environment):
    return engineering_environment["app"]


@pytest.fixture
def engine(engineering_environment):
    return engineering_environment["migration_engine"]


def wait_for(engine, number, started):
    end = time.monotonic() + 20
    # Inside one transaction PostgreSQL would show the same list of connections again and again.
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as watcher:
        while watcher.scalar(WAITING) < number:
            finished = [task.result() for task in started if task.done()]
            assert not finished, f"An action did not wait: {finished}"
            assert time.monotonic() < end, "Nobody waits for the held row"
            time.sleep(0.02)


def meet(engine, held, identifier, actions, free=None):
    """Hold a row, let every action reach it in this order, then let go."""
    with ThreadPoolExecutor(len(actions)) as pool, engine.connect() as holder:
        started = []
        try:
            assert holder.execute(text(held), {"id": identifier}).all()
            for action in actions:
                started.append(pool.submit(action))
                wait_for(engine, len(started), started)
            if free is not None:
                query, row = free
                # Whoever waits for the first row must not already hold the second one.
                assert holder.execute(text(query), {"id": row}).all()
        finally:
            holder.rollback()
        return [task.result(timeout=30) for task in started]


def meet_by_turns(number, engine, held, identifier, one, two, free=None):
    """In odd rounds the second action arrives first. The results keep the order of the actions."""
    if number % 2 == 0:
        return meet(engine, held, identifier, [one, two], free)
    return meet(engine, held, identifier, [two, one], free)[::-1]


def clean_up(engine):
    with Session(engine) as db, db.begin():
        return cleanup_merchant(db, scoped_merchant(db, "juniper"))


def leave(shopper):
    body = {"password": shopper.password}
    return shopper.client.request("DELETE", shopper.base + "/account", json=body).status_code


def make_old(engine, model, chat, column):
    match = model.id if model is SupportConversation else model.conversation_id
    old = datetime.now(UTC) - timedelta(days=91)
    with Session(engine) as db, db.begin():
        db.execute(update(model).where(match == chat).values({column: old}))


def number_of_chats(engine, shopper):
    with Session(engine) as db:
        return db.scalar(
            select(func.count())
            .select_from(SupportConversation)
            .where(SupportConversation.customer_id == shopper.user["id"])
        )


def owner_of(engine, chat):
    with Session(engine) as db:
        return db.scalar(
            select(SupportEscalation.assigned_staff_id).where(
                SupportEscalation.conversation_id == chat
            )
        )


def test_this_database_notices_a_deadlock(app, engine):
    """The control: two people take the same two rows in opposite order."""
    chat = {"id": waiting_case(registered(app))}
    codes = []
    with ThreadPoolExecutor(1) as pool, engine.connect() as one, engine.connect() as two:
        one.execute(text(CHAT), chat)
        two.execute(text(REQUEST), chat)
        other = pool.submit(one.execute, text(REQUEST), chat)
        try:
            wait_for(engine, 1, [other])
            try:
                two.execute(text(CHAT), chat)
            except DBAPIError as error:
                codes.append(error.orig.sqlstate)
        finally:
            two.rollback()
        try:
            other.result(timeout=30)
        except DBAPIError as error:
            codes.append(error.orig.sqlstate)
        one.rollback()
    assert codes == ["40P01"]


def test_only_one_of_two_colleagues_takes_the_case_over(app, engine):
    _, gone = new_staff(engine, active=False)
    ann, ben = signed_in_desk(app, engine), signed_in_desk(app, engine)
    for number in range(ROUNDS):
        chat = waiting_case(registered(app))
        assign(engine, chat, gone)
        results = meet_by_turns(
            number, engine, REQUEST, chat, partial(ann.claim, chat), partial(ben.claim, chat)
        )
        winner = ann if number % 2 == 0 else ben
        assert results == ([200, 409] if winner is ann else [409, 200])
        with Session(engine) as db:
            actors = db.scalars(
                select(AuditEvent.actor_id).where(
                    AuditEvent.event == "support.case_taken_over", AuditEvent.target_ref == chat
                )
            ).all()
        assert owner_of(engine, chat) == winner.user_id and actors == [winner.user_id]


def test_a_reply_and_an_account_deletion(app, engine):
    desk = signed_in_desk(app, engine)
    for number in range(ROUNDS):
        shopper = registered(app)
        chat = waiting_case(shopper)
        assert desk.claim(chat) == 200
        reply, delete = partial(desk.reply, chat), partial(leave, shopper)
        results = meet_by_turns(number, engine, CHAT, chat, reply, delete, (FREE_REQUEST, chat))
        assert results == [200 if number % 2 == 0 else 404, 204]
        assert number_of_chats(engine, shopper) == 0


def test_a_reply_and_the_clean_up_of_an_old_request(app, engine):
    desk = signed_in_desk(app, engine)
    for number in range(ROUNDS):
        chat = waiting_case(registered(app))
        assert desk.claim(chat) == 200
        make_old(engine, SupportEscalation, chat, "created_at")
        make_old(engine, SupportConversation, chat, "updated_at")
        reply, clean = partial(desk.reply, chat), partial(clean_up, engine)
        answer, counts = meet_by_turns(
            number, engine, CHAT, chat, reply, clean, (FREE_REQUEST, chat)
        )
        # A reply that comes first makes the chat active again, so its request stays.
        assert answer == (200 if number % 2 == 0 else 404)
        assert counts["support_escalations_deleted"] == number % 2


def test_the_clean_up_of_an_idle_chat_and_an_account_deletion(app, engine):
    """The customer also has an expired sign-in, which both actions want as well."""
    for number in range(ROUNDS):
        shopper = registered(app)
        chat = waiting_case(shopper)
        make_old(engine, SupportConversation, chat, "updated_at")
        make_old(engine, SupportMessage, chat, "created_at")
        expired, now = str(uuid4()), datetime.now(UTC)
        with Session(engine) as db, db.begin():
            db.add(
                SessionRecord(
                    id=expired,
                    merchant_id=shopper.user["merchant_id"],
                    user_id=shopper.user["id"],
                    token_hash=uuid4().hex * 2,
                    csrf_hash=uuid4().hex * 2,
                    audience="customer",
                    created_at=now - timedelta(days=2),
                    expires_at=now - timedelta(days=1),
                )
            )
        clean, delete = partial(clean_up, engine), partial(leave, shopper)
        counts, answer = meet_by_turns(
            number, engine, CHAT, chat, clean, delete, (FREE_SIGN_IN, expired)
        )
        assert answer == 204
        assert counts["conversations_closed"] == (1 if number % 2 == 0 else 0)
        assert number_of_chats(engine, shopper) == 0
        with Session(engine) as db:
            assert db.get(SessionRecord, expired) is None


def test_a_reply_and_the_customer_asking_for_a_person(app, engine):
    desk = signed_in_desk(app, engine)
    for number in range(ROUNDS):
        shopper = registered(app)
        chat = waiting_case(shopper)
        assert desk.claim(chat) == 200
        reply = partial(desk.reply, chat)
        ask = partial(write, shopper, chat, "I want to speak to a human")
        answer, asked = meet_by_turns(number, engine, CHAT, chat, reply, ask, (FREE_REQUEST, chat))
        assert (answer, asked.status_code) == (200, 200)
        with Session(engine) as db:
            numbers = db.scalars(
                select(SupportMessage.sequence)
                .where(SupportMessage.conversation_id == chat)
                .order_by(SupportMessage.sequence)
            ).all()
        # A person has the case, so the assistant adds no answer of its own.
        assert numbers == [1, 2, 3, 4]


def test_a_cancelled_item_and_the_order_being_sent(app, engine):
    """The customer's request and the staff step both want the account first, then the order."""
    version = "pg-locks-" + uuid4().hex[:8]
    with Session(engine) as db, db.begin():
        shop = scoped_merchant(db, "juniper")
        if policy_in_force(db, shop.id, datetime.now(UTC)) is None:
            db.add(
                PolicyVersion(
                    merchant_id=shop.id,
                    policy_key="cancellation",
                    version=version,
                    content="Only one item may be cancelled before the order is sent.",
                    content_sha256="0" * 64,
                    source="Fictional practice policy",
                    approval_reference="OWNER-2026-12-25",
                    status="approved",
                    effective_from=datetime.now(UTC) - timedelta(days=1),
                )
            )
        lamp, other = db.scalars(
            select(Variant.id)
            .where(Variant.merchant_id == shop.id)
            .order_by(Variant.sku.desc())
            .limit(2)
        ).all()
    try:
        desk = signed_in_desk(app, engine)
        for number in range(4):
            shopper = registered(app)
            for variant in (lamp, other):
                assert shopper.put(variant).status_code == 200
            bought = shopper.checkout(shopper.cart()["version"], "pg024-" + uuid4().hex)
            order = bought.json()["order_id"]
            with Session(engine) as db:
                item = db.scalar(select(OrderItem.id).where(OrderItem.order_id == order).limit(1))
            cancel = partial(
                shopper.client.post,
                f"{shopper.base}/orders/{order}/items/{item}/cancel",
                json={"confirmed": True},
            )
            send = partial(
                desk.client.post,
                f"{desk.base}/orders/{order}/transitions",
                json={"to_state": "shipped", "stable_key": uuid4().hex},
            )
            cancelled, sent = meet_by_turns(
                number, engine, PERSON, shopper.user["id"], cancel, send, (FREE_ORDER, order)
            )
            assert sent.status_code == 200, sent.text
            assert cancelled.status_code == (200 if number % 2 == 0 else 409), cancelled.text
    finally:
        # The database is shared by every test in the run, so this rule does not stay in force.
        with Session(engine) as db, db.begin():
            db.execute(
                update(PolicyVersion)
                .where(PolicyVersion.version == version)
                .values(status="deprecated")
            )


def test_a_claim_while_the_account_is_switched_off(app, engine):
    for number in range(ROUNDS):
        desk = signed_in_desk(app, engine)
        chat = waiting_case(registered(app))
        claim = partial(desk.claim, chat)
        switch_off = partial(set_staff_access, engine, "juniper", desk.email, False)
        answer, _ = meet_by_turns(number, engine, PERSON, desk.user_id, claim, switch_off)
        claimed = number % 2 == 0
        assert answer == (200 if claimed else 401)
        assert owner_of(engine, chat) == (desk.user_id if claimed else None)
        assert desk.look().status_code == 401
        set_staff_access(engine, "juniper", desk.email, True)
        assert desk.look().status_code == 401


def test_a_sign_in_while_the_account_is_switched_off(app, engine):
    for number in range(ROUNDS):
        email, identifier = new_staff(engine)
        desk = Desk(app, email)
        switch_off = partial(set_staff_access, engine, "juniper", email, False)
        # The password was checked while the account was still on.
        answer, _ = meet_by_turns(number, engine, PERSON, identifier, desk.sign_in, switch_off)
        assert answer == 200
        assert desk.look().status_code == 401
        set_staff_access(engine, "juniper", email, True)
        assert desk.look().status_code == 401
        with Session(engine) as db:
            assert db.get(User, identifier).active is True
            still_open = (
                select(func.count())
                .select_from(SessionRecord)
                .where(SessionRecord.user_id == identifier, SessionRecord.revoked_at.is_(None))
            )
            assert db.scalar(still_open) == 0


def test_a_reply_a_deletion_and_the_clean_up_in_any_order(app, engine):
    """Nothing is held here, so the three meet as they happen to."""
    desk = signed_in_desk(app, engine)

    def together(gate, action):
        gate.wait(timeout=20)
        return action()

    for _ in range(ROUNDS):
        shopper = registered(app)
        chat = waiting_case(shopper)
        assert desk.claim(chat) == 200
        make_old(engine, SupportEscalation, chat, "created_at")
        make_old(engine, SupportMessage, chat, "created_at")
        actions = (partial(desk.reply, chat), partial(leave, shopper), partial(clean_up, engine))
        gate = Barrier(len(actions))
        with ThreadPoolExecutor(len(actions)) as pool:
            tasks = [pool.submit(together, gate, action) for action in actions]
            answer, deleted, _ = [task.result(timeout=60) for task in tasks]
        assert answer in {200, 404} and deleted == 204
        assert number_of_chats(engine, shopper) == 0
