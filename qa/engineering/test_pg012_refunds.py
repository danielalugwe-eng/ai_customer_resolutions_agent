"""Refund rules that only PostgreSQL can show: column rights, triggers, shop rows and locks.

Every step runs as the application's own database role, as a route would run it.
"""

from datetime import UTC, datetime
from functools import partial
from types import SimpleNamespace
from uuid import uuid4

import pytest
from retail import refund_flow
from retail.cli import set_staff_access
from retail.errors import BusinessError
from retail.models import Merchant, Order, RefundPayment, RefundRequest, User
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from qa.engineering.pg012_helpers import buy, new_staff, registered, signed_in_desk
from qa.engineering.test_pg012_locks import PERSON, meet

NOTE = "The photo shows a cracked lid"
REASON = "The item arrived damaged"
HELD_REFUND = "SELECT id FROM refund_requests WHERE id = :id FOR UPDATE"
HELD_ORDER = "SELECT id FROM orders WHERE id = :id FOR UPDATE"
NO_RIGHT = "42501"
RAISED = "P0001"


@pytest.fixture
def engine(engineering_environment):
    return engineering_environment["migration_engine"]


@pytest.fixture
def shop(engineering_environment, engine):
    """One order, and four people: the asker, a payer, and two Managers."""
    order_id = buy(registered(engineering_environment["app"]))
    people = {
        name: new_staff(engine)[1] for name in ("creator", "payer", "manager", "other_manager")
    }
    with Session(engine) as db, db.begin():
        order = db.get_one(Order, order_id)
        db.execute(
            update(User)
            .where(User.id.in_([people["manager"], people["other_manager"]]))
            .values(senior=True)
        )
        return SimpleNamespace(
            runtime=engineering_environment["runtime_engine"],
            merchant_id=order.merchant_id,
            order_id=order_id,
            total=order.total_minor,
            **people,
        )


def as_application(shop, step, merchant_id=None):
    """One transaction of the application's role, inside one shop."""
    with Session(shop.runtime) as db, db.begin():
        db.execute(
            text("SELECT set_config('retail.merchant_id', :shop, true)"),
            {"shop": merchant_id or shop.merchant_id},
        )
        return step(db)


def ask(shop, amount_minor, request_id=None):
    return as_application(
        shop,
        lambda db: refund_flow.create_request(
            db,
            shop.merchant_id,
            shop.creator,
            shop.order_id,
            amount_minor,
            "shop_mistake",
            REASON,
            datetime.now(UTC),
            request_id or str(uuid4()),
        ),
    )["refund_id"]


def check(shop, manager, refund_id, approve=True):
    return as_application(
        shop,
        lambda db: refund_flow.check(
            db, shop.merchant_id, manager, refund_id, approve, NOTE, datetime.now(UTC)
        ),
    )["state"]


def pay(shop, payer, refund_id, key):
    return as_application(
        shop,
        lambda db: refund_flow.pay(db, shop.merchant_id, payer, refund_id, key, datetime.now(UTC)),
    )["payment_id"]


def answer(action, *arguments):
    """The result, or the name of the refusal."""
    try:
        return action(*arguments)
    except BusinessError as error:
        return error.code


def refused_sql(shop, statement, state, /, **values):
    with pytest.raises(DBAPIError) as refusal:
        as_application(shop, lambda db: db.execute(text(statement), values))
    assert refusal.value.orig.sqlstate == state


def paid_refund(shop):
    refund_id = ask(shop, 2)
    assert check(shop, shop.manager, refund_id) == "checked_yes"
    pay(shop, shop.payer, refund_id, uuid4().hex)
    return refund_id


def test_a_manager_yes_then_another_person_pays(shop, engine):
    refund_id = paid_refund(shop)
    with Session(engine) as db:
        assert db.get_one(RefundRequest, refund_id).state == "paid"


@pytest.mark.parametrize(
    "change",
    [
        "state = 'checked_yes', paid_by = NULL, paid_at = NULL",
        "check_note = 'A different story, written later'",
    ],
)
def test_a_paid_refund_cannot_be_rewritten(shop, change):
    refused_sql(
        shop, f"UPDATE refund_requests SET {change} WHERE id = :id", RAISED, id=paid_refund(shop)
    )


def test_the_check_cannot_be_rewritten_after_the_yes(shop):
    refund_id = ask(shop, 2)
    check(shop, shop.manager, refund_id)
    refused_sql(
        shop,
        "UPDATE refund_requests SET check_note = 'A different story' WHERE id = :id",
        RAISED,
        id=refund_id,
    )


def test_a_refund_only_moves_forward(shop):
    refund_id = ask(shop, 2)
    check(shop, shop.manager, refund_id)
    refused_sql(
        shop, "UPDATE refund_requests SET state = 'requested' WHERE id = :id", RAISED, id=refund_id
    )


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE refund_requests SET amount_minor = 1",
        "UPDATE refund_requests SET created_by = checked_by",
        "UPDATE refund_requests SET cause = 'shop_mistake'",
        "UPDATE refund_requests SET request_id = id",
        "UPDATE refund_payments SET amount_minor = 1",
        "UPDATE users SET senior = true",
        "DELETE FROM refund_requests",
        "DELETE FROM refund_payments",
    ],
)
def test_the_application_role_has_no_right_to(shop, statement):
    refused_sql(shop, statement, NO_RIGHT)


def test_the_same_request_sent_twice_is_one_refund(shop):
    request_id = str(uuid4())
    assert ask(shop, 2, request_id) == ask(shop, 2, request_id)


def test_a_refund_cannot_be_born_checked(shop):
    refused_sql(
        shop,
        "INSERT INTO refund_requests (id, merchant_id, order_id, amount_minor, currency, request_id,"
        " cause, reason, state, created_by, checked_by, checked_at, check_note)"
        " VALUES (:id, :shop, :order, 1, 'USD', :id, 'shop_mistake', :reason, 'checked_yes', :creator,"
        " :manager, now(), :note)",
        RAISED,
        id=uuid4(),
        shop=shop.merchant_id,
        order=shop.order_id,
        reason=REASON,
        creator=shop.creator,
        manager=shop.manager,
        note=NOTE,
    )


def test_a_payment_needs_a_refund_that_was_paid(shop):
    refused_sql(
        shop,
        "INSERT INTO refund_payments (id, merchant_id, refund_id, paid_by, idempotency_key,"
        " provider, status, amount_minor, currency, paid_at)"
        " VALUES (:id, :shop, :refund, :payer, :key, 'simulation', 'simulated', 1, 'USD', now())",
        RAISED,
        id=uuid4(),
        shop=shop.merchant_id,
        refund=ask(shop, 1),
        payer=shop.payer,
        key=uuid4().hex,
    )


def test_another_shop_sees_no_refund_rows(shop, engine):
    paid_refund(shop)
    with Session(engine) as db:
        harbor = db.scalar(select(Merchant.id).where(Merchant.slug == "harbor"))
    for model in (RefundRequest, RefundPayment):
        count = select(func.count()).select_from(model)
        assert as_application(shop, lambda db, query=count: db.scalar(query)) > 0
        assert as_application(shop, lambda db, query=count: db.scalar(query), harbor) == 0


def test_two_payments_at_the_same_moment_pay_once(shop, engine):
    refund_id = ask(shop, 1)
    check(shop, shop.manager, refund_id)
    act = partial(answer, pay, shop, shop.payer, refund_id, uuid4().hex)
    first, second = meet(engine, HELD_REFUND, refund_id, [act, act])
    assert first == second
    with Session(engine) as db:
        rows = select(func.count()).where(RefundPayment.refund_id == refund_id)
        assert db.scalar(rows) == 1


def test_two_managers_at_the_same_moment_only_one_yes_counts(shop, engine):
    refund_id = ask(shop, 2)
    acts = [
        partial(answer, check, shop, person, refund_id)
        for person in (shop.manager, shop.other_manager)
    ]
    results = meet(engine, HELD_REFUND, refund_id, acts)
    assert sorted(results) == ["NOT_REQUESTED", "checked_yes"]


def test_two_requests_at_the_same_moment_stay_within_the_order_total(shop, engine):
    act = partial(answer, ask, shop, shop.total)
    results = meet(engine, HELD_ORDER, shop.order_id, [act, act])
    assert results.count("REFUND_EXCEEDS_ORDER") == 1


def test_paying_cannot_rewrite_the_check_note_in_the_same_step(shop):
    """The trigger's own rule: the first check stays exactly as it was when the refund is paid."""
    refund_id = ask(shop, 2)
    check(shop, shop.manager, refund_id)
    refused_sql(
        shop,
        "UPDATE refund_requests SET state = 'paid', paid_by = :payer, paid_at = now(),"
        " check_note = 'rewritten later' WHERE id = :id",
        RAISED,
        id=refund_id,
        payer=shop.payer,
    )


def check_or_pay(shop, engine, step):
    """A refund ready for one step, the person who takes it, the step, and their switch-off."""
    refund_id = ask(shop, 1)
    if step == "check":
        person, act = shop.manager, partial(answer, check, shop, shop.manager, refund_id)
    else:
        check(shop, shop.manager, refund_id)
        person = shop.payer
        act = partial(answer, pay, shop, person, refund_id, uuid4().hex)
    with Session(engine) as db:
        email = db.get_one(User, person).email
    return refund_id, person, act, partial(set_staff_access, engine, "juniper", email, False)


@pytest.mark.parametrize(("step", "state"), [("check", "checked_yes"), ("pay", "paid")])
def test_a_switch_off_waits_for_a_step_already_begun(shop, engine, step, state):
    refund_id, person, act, switch_off = check_or_pay(shop, engine, step)
    # `meet` fails if the switch-off does not wait, so this proves the lock on the person's row.
    meet(engine, HELD_REFUND, refund_id, [act, switch_off])
    with Session(engine) as db:
        assert db.get_one(RefundRequest, refund_id).state == state
        assert db.get_one(User, person).active is False


@pytest.mark.parametrize(("step", "state"), [("check", "requested"), ("pay", "checked_yes")])
def test_a_step_after_a_switch_off_is_refused(shop, engine, step, state):
    refund_id, person, act, switch_off = check_or_pay(shop, engine, step)
    _, result = meet(engine, PERSON, person, [switch_off, act])
    assert result == "STAFF_ACCESS_DENIED"
    with Session(engine) as db:
        assert db.get_one(RefundRequest, refund_id).state == state


def test_the_staff_doors_work_for_the_application_role(engineering_environment, engine):
    """The whole path over HTTP, with the real rights and shop rows."""
    app = engineering_environment["app"]
    asker, payer, manager = (signed_in_desk(app, engine) for _ in range(3))
    with Session(engine) as db, db.begin():
        db.get_one(User, manager.user_id).senior = True
        reference = db.get_one(Order, buy(registered(app))).reference
    doors = asker.base + "/refunds"
    body = {
        "order_reference": reference,
        "amount_minor": 2,
        "cause": "shop_mistake",
        "reason": REASON,
        "request_id": str(uuid4()),
    }
    asked = asker.client.post(doors, json=body)
    assert asked.status_code == 201, asked.text
    door = f"{doors}/{asked.json()['refund_id']}"
    assert manager.client.post(door + "/check", json={"approve": True, "note": NOTE}).is_success
    assert payer.client.post(door + "/pay", json={"idempotency_key": str(uuid4())}).is_success
    rows = payer.client.get(doors).json()["refunds"]
    assert {row["order_reference"]: row["state"] for row in rows}[reference] == "paid"
