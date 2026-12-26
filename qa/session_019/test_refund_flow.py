"""Refund check-then-pay: a Manager's yes, then another person's payment. No HTTP routes.

Runs on the SQLite stand-in. The stand-in cannot run PostgreSQL row locks (SQLite ignores
FOR UPDATE), row-level security or the migration itself. The two-thread tests therefore rely on
SQLite's single-writer lock. The PostgreSQL checks live in qa/engineering/test_pg012_refunds.py.
Run on its own:
    backend/.venv/Scripts/python.exe -B -X utf8 -m pytest -p no:cacheprovider -q qa/session_019/test_refund_flow.py
"""

import threading
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from retail import agents, refund_flow
from retail.cli import scoped_merchant
from retail.errors import BusinessError
from retail.models import (
    AuditEvent,
    Cart,
    Checkout,
    FulfilmentEvent,
    Order,
    RefundPayment,
    RefundRequest,
    User,
)
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from qa.session_005.standin import standin_engine

SLUG = "juniper"
NOW = datetime(2026, 12, 24, 10, 0, tzinfo=UTC)
REASON = "Customer received a damaged item"
EVIDENCE = "Photo shows a cracked lid, order record matches"
ORDER_TOTAL_MINOR = 300000


@pytest.fixture
def engine(tmp_path):
    engine = standin_engine(tmp_path / "refund_flow.db")
    yield engine
    engine.dispose()


@pytest.fixture
def world(engine):
    return shop_world(engine, SLUG)


@pytest.fixture
def harbor(engine):
    return shop_world(engine, "harbor")


def shop_world(engine, slug: str) -> SimpleNamespace:
    """One shop, one order, a creator, a payer, a plain staff member and two Managers."""
    with Session(engine) as db, db.begin():
        merchant = scoped_merchant(db, slug)
        customer = _user(db, merchant.id, kind="customer")
        cart = Cart(merchant_id=merchant.id, customer_id=customer)
        db.add(cart)
        db.flush()
        checkout = Checkout(
            merchant_id=merchant.id, customer_id=customer, cart_id=cart.id, cart_version=1
        )
        db.add(checkout)
        db.flush()
        order = Order(
            merchant_id=merchant.id,
            customer_id=customer,
            checkout_id=checkout.id,
            reference=f"REF-{uuid4().hex[:8]}",
            total_minor=ORDER_TOTAL_MINOR,
            currency="USD",
        )
        db.add(order)
        db.flush()
        return SimpleNamespace(
            engine=engine,
            merchant_id=merchant.id,
            order_id=order.id,
            creator=_user(db, merchant.id),
            payer=_user(db, merchant.id),
            plain_staff=_user(db, merchant.id),
            manager=_user(db, merchant.id, senior=True),
            other_manager=_user(db, merchant.id, senior=True),
        )


def _user(db: Session, merchant_id: str, *, kind: str = "staff", senior: bool = False) -> str:
    user = User(
        merchant_id=merchant_id,
        email=f"{uuid4().hex[:10]}@example.com",
        display_name="Test person",
        password_hash="not-used-in-these-tests",
        kind=kind,
        active=True,
        senior=senior,
    )
    db.add(user)
    db.flush()
    return user.id


def call(engine, step, *args):
    """One service call in its own transaction, as a route would run it."""
    with Session(engine) as db, db.begin():
        return step(db, *args)


def request(world, amount_minor: int, at: datetime = NOW) -> str:
    answer = call(
        world.engine,
        refund_flow.create_request,
        world.merchant_id,
        world.creator,
        world.order_id,
        amount_minor,
        "shop_mistake",
        REASON,
        at,
        str(uuid4()),
    )
    return answer["refund_id"]


def check(world, checker: str, refund_id: str, approve=True, note=EVIDENCE, at=NOW) -> dict:
    return call(
        world.engine,
        refund_flow.check,
        world.merchant_id,
        checker,
        refund_id,
        approve,
        note,
        at,
    )


def pay(world, payer: str, refund_id: str, key: str = "pay-key-1", at=NOW) -> dict:
    return call(world.engine, refund_flow.pay, world.merchant_id, payer, refund_id, key, at)


def refused(world, status: int, code: str, step, *args) -> None:
    with pytest.raises(BusinessError) as error:
        call(world.engine, step, *args)
    assert (error.value.status, error.value.code) == (status, code)


def refused_check(world, person: str, refund_id: str, status: int, code: str) -> None:
    refused(
        world,
        status,
        code,
        refund_flow.check,
        world.merchant_id,
        person,
        refund_id,
        True,
        EVIDENCE,
        NOW,
    )


def refused_pay(world, person: str, refund_id: str, status: int, code: str) -> None:
    refused(
        world,
        status,
        code,
        refund_flow.pay,
        world.merchant_id,
        person,
        refund_id,
        "pay-key-1",
        NOW,
    )


def count(engine, model) -> int:
    with Session(engine) as db:
        return len(db.scalars(select(model)).all())


def audit_count(engine, event: str) -> int:
    with Session(engine) as db:
        return len(db.scalars(select(AuditEvent).where(AuditEvent.event == event)).all())


def refund_state(engine, refund_id: str) -> str:
    with Session(engine) as db:
        return db.get(RefundRequest, refund_id).state


# --- The normal path ----------------------------------------------------------------------------


@pytest.mark.parametrize("amount_minor", [1, 100000, 250000, ORDER_TOTAL_MINOR])
def test_one_manager_yes_then_another_person_pays_for_any_amount(world, amount_minor):
    refund_id = request(world, amount_minor)
    assert refund_state(world.engine, refund_id) == "requested"
    assert check(world, world.manager, refund_id)["state"] == "checked_yes"
    assert pay(world, world.payer, refund_id)["state"] == "paid"
    assert count(world.engine, RefundPayment) == 1
    assert audit_count(world.engine, "refund.requested") == 1
    assert audit_count(world.engine, "refund.checked") == 1
    assert audit_count(world.engine, "refund.paid") == 1


def test_the_check_keeps_its_evidence_note_and_checker(world):
    refund_id = request(world, 2000)
    check(world, world.manager, refund_id)
    with Session(world.engine) as db:
        stored = db.get(RefundRequest, refund_id)
        assert (stored.checked_by, stored.check_note) == (world.manager, EVIDENCE)


def test_the_request_is_dated_by_the_callers_clock(world):
    refund_id = request(world, 2000, at=NOW)
    with Session(world.engine) as db:
        assert db.get(RefundRequest, refund_id).created_at.replace(tzinfo=UTC) == NOW


def test_simulated_payment_is_marked_simulated(world):
    refund_id = request(world, 2000)
    check(world, world.manager, refund_id)
    paid = pay(world, world.payer, refund_id)
    assert paid["provider"] == "simulation"
    assert paid["simulated"] is True
    with Session(world.engine) as db:
        row = db.scalar(select(RefundPayment).where(RefundPayment.refund_id == refund_id))
        assert (row.provider, row.status) == ("simulation", "simulated")


def test_a_yes_does_not_expire(world):
    refund_id = request(world, 2000)
    check(world, world.manager, refund_id, at=NOW)
    assert pay(world, world.payer, refund_id, at=NOW + timedelta(days=400))["state"] == "paid"


def test_a_yes_still_counts_after_the_manager_loses_the_role(world):
    refund_id = request(world, 2000)
    check(world, world.manager, refund_id)
    with Session(world.engine) as db, db.begin():
        db.get(User, world.manager).senior = False
    assert pay(world, world.payer, refund_id)["state"] == "paid"


# --- Who may say yes -----------------------------------------------------------------------------


def test_a_plain_staff_member_cannot_check(world):
    refund_id = request(world, 2000)
    refused_check(world, world.plain_staff, refund_id, 403, "MANAGER_REQUIRED")
    assert refund_state(world.engine, refund_id) == "requested"


def test_the_person_who_asked_cannot_check_even_as_a_manager(world):
    with Session(world.engine) as db, db.begin():
        db.get(User, world.creator).senior = True
    refund_id = request(world, 2000)
    refused_check(world, world.creator, refund_id, 403, "CREATOR_CANNOT_CHECK")
    assert refund_state(world.engine, refund_id) == "requested"


def test_a_manager_who_lost_the_role_cannot_check(world):
    refund_id = request(world, 2000)
    with Session(world.engine) as db, db.begin():
        db.get(User, world.manager).senior = False
    refused_check(world, world.manager, refund_id, 403, "MANAGER_REQUIRED")


def test_a_second_manager_cannot_check_a_refund_already_checked(world):
    refund_id = request(world, 2000)
    check(world, world.manager, refund_id)
    refused_check(world, world.other_manager, refund_id, 409, "NOT_REQUESTED")


def test_a_no_ends_the_refund(world):
    refund_id = request(world, 2000)
    assert check(world, world.manager, refund_id, approve=False)["state"] == "rejected"
    refused_pay(world, world.payer, refund_id, 409, "NOT_CHECKED")
    refused_check(world, world.other_manager, refund_id, 409, "NOT_REQUESTED")
    assert audit_count(world.engine, "refund.rejected") == 1
    assert audit_count(world.engine, "refund.checked") == 0


# --- Who may pay ---------------------------------------------------------------------------------


def test_payment_is_refused_before_the_yes(world):
    refund_id = request(world, 2000)
    refused_pay(world, world.payer, refund_id, 409, "NOT_CHECKED")
    assert count(world.engine, RefundPayment) == 0


def test_the_person_who_checked_cannot_pay(world):
    refund_id = request(world, 2000)
    check(world, world.manager, refund_id)
    refused_pay(world, world.manager, refund_id, 403, "CHECKER_CANNOT_PAY")
    assert count(world.engine, RefundPayment) == 0


def test_the_person_who_asked_cannot_pay(world):
    refund_id = request(world, 2000)
    check(world, world.manager, refund_id)
    refused_pay(world, world.creator, refund_id, 403, "CREATOR_CANNOT_PAY")
    assert count(world.engine, RefundPayment) == 0


def test_pay_twice_with_the_same_key_pays_once(world):
    refund_id = request(world, 2000)
    check(world, world.manager, refund_id)
    first = pay(world, world.payer, refund_id, key="same-key")
    second = pay(world, world.payer, refund_id, key="same-key")
    assert second == first
    assert count(world.engine, RefundPayment) == 1
    assert audit_count(world.engine, "refund.paid") == 1


def test_a_paid_refund_cannot_be_paid_again_with_a_new_key(world):
    refund_id = request(world, 2000)
    check(world, world.manager, refund_id)
    pay(world, world.payer, refund_id, key="first-key")
    refused(
        world,
        409,
        "ALREADY_PAID",
        refund_flow.pay,
        world.merchant_id,
        world.payer,
        refund_id,
        "second-key",
        NOW,
    )
    assert count(world.engine, RefundPayment) == 1


def test_a_key_used_for_one_refund_cannot_pay_another(world):
    first, second = request(world, 1), request(world, 2)
    check(world, world.manager, first)
    pay(world, world.payer, first, key="pay-key-1")
    check(world, world.manager, second)
    refused(
        world,
        409,
        "IDEMPOTENCY_KEY_REUSED",
        refund_flow.pay,
        world.merchant_id,
        world.payer,
        second,
        "pay-key-1",
        NOW,
    )
    assert refund_state(world.engine, second) == "checked_yes"
    assert count(world.engine, RefundPayment) == 1


def test_two_payments_at_the_same_moment_pay_once(world):
    refund_id = request(world, 2000)
    check(world, world.manager, refund_id)
    barrier = threading.Barrier(2)
    answers: list[dict] = []
    errors: list[BaseException] = []

    def pay_once() -> None:
        try:
            barrier.wait()
            answers.append(pay(world, world.payer, refund_id, key="race-key"))
        except BaseException as error:  # collected here and asserted empty below
            errors.append(error)

    threads = [threading.Thread(target=pay_once) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert errors == []
    assert len(answers) == 2
    assert answers[0] == answers[1]
    assert count(world.engine, RefundPayment) == 1
    assert audit_count(world.engine, "refund.paid") == 1


# --- Outsiders and other shops -------------------------------------------------------------------


@pytest.fixture(params=["customer", "switched_off"])
def outsider(request, world):
    """Marked as a Manager, so that only the rule under test can refuse them."""
    with Session(world.engine) as db, db.begin():
        kind = "customer" if request.param == "customer" else "staff"
        person = _user(db, world.merchant_id, kind=kind, senior=True)
        db.get(User, person).active = request.param != "switched_off"
        return person


def test_an_outsider_cannot_ask_check_or_pay(world, outsider):
    refund_id = request(world, 2000)
    refused(
        world,
        403,
        "STAFF_ACCESS_DENIED",
        refund_flow.create_request,
        world.merchant_id,
        outsider,
        world.order_id,
        1,
        "shop_mistake",
        REASON,
        NOW,
        str(uuid4()),
    )
    refused_check(world, outsider, refund_id, 403, "STAFF_ACCESS_DENIED")
    check(world, world.manager, refund_id)
    refused_pay(world, outsider, refund_id, 403, "STAFF_ACCESS_DENIED")
    assert refund_state(world.engine, refund_id) == "checked_yes"


def test_a_shop_cannot_touch_another_shops_order_or_refund(world, harbor):
    refund_id = request(world, 2000)
    refused(
        world,
        404,
        "ORDER_NOT_FOUND",
        refund_flow.create_request,
        harbor.merchant_id,
        harbor.creator,
        world.order_id,
        1,
        "shop_mistake",
        REASON,
        NOW,
        str(uuid4()),
    )
    refused_check(harbor, harbor.manager, refund_id, 404, "REFUND_NOT_FOUND")
    check(world, world.manager, refund_id)
    refused_pay(harbor, harbor.payer, refund_id, 404, "REFUND_NOT_FOUND")
    assert refund_state(world.engine, refund_id) == "checked_yes"


# --- Requests, notes and totals ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("amount_minor", "reason", "code"),
    [
        (0, REASON, "AMOUNT_NOT_POSITIVE"),
        (-1, REASON, "AMOUNT_NOT_POSITIVE"),
        (1, "too short", "REASON_LENGTH"),
        (1, " " * 40, "REASON_LENGTH"),
        (1, "x" * 301, "REASON_LENGTH"),
    ],
)
def test_a_request_needs_an_amount_and_a_real_reason(world, amount_minor, reason, code):
    refused(
        world,
        422,
        code,
        refund_flow.create_request,
        world.merchant_id,
        world.creator,
        world.order_id,
        amount_minor,
        "shop_mistake",
        reason,
        NOW,
        str(uuid4()),
    )
    assert count(world.engine, RefundRequest) == 0


def test_the_reason_is_saved_without_surrounding_spaces(world):
    answer = call(
        world.engine,
        refund_flow.create_request,
        world.merchant_id,
        world.creator,
        world.order_id,
        2000,
        "shop_mistake",
        "   Customer received a damaged item   ",
        NOW,
        str(uuid4()),
    )
    with Session(world.engine) as db:
        assert db.get(RefundRequest, answer["refund_id"]).reason == REASON


@pytest.mark.parametrize("note", ["", "too short", " " * 40, "x" * 301])
def test_a_check_without_a_real_evidence_note_is_refused(world, note):
    refund_id = request(world, 2000)
    refused(
        world,
        422,
        "EVIDENCE_LENGTH",
        refund_flow.check,
        world.merchant_id,
        world.manager,
        refund_id,
        True,
        note,
        NOW,
    )
    assert refund_state(world.engine, refund_id) == "requested"


def test_refunds_on_one_order_cannot_add_up_to_more_than_it_cost(world):
    request(world, ORDER_TOTAL_MINOR - 1)
    refused(
        world,
        409,
        "REFUND_EXCEEDS_ORDER",
        refund_flow.create_request,
        world.merchant_id,
        world.creator,
        world.order_id,
        2,
        "shop_mistake",
        REASON,
        NOW,
        str(uuid4()),
    )


def test_splitting_a_refund_does_not_get_past_the_total(world):
    first = request(world, 150000)
    second = request(world, 150000)
    assert first != second
    refused(
        world,
        409,
        "REFUND_EXCEEDS_ORDER",
        refund_flow.create_request,
        world.merchant_id,
        world.creator,
        world.order_id,
        1,
        "shop_mistake",
        REASON,
        NOW,
        str(uuid4()),
    )


def test_a_rejected_refund_gives_its_amount_back(world):
    first = request(world, ORDER_TOTAL_MINOR)
    check(world, world.manager, first, approve=False)
    assert request(world, ORDER_TOTAL_MINOR) != first


def test_refunds_on_another_order_do_not_count(world):
    request(world, ORDER_TOTAL_MINOR)
    other = shop_world(world.engine, SLUG)
    answer = call(
        world.engine,
        refund_flow.create_request,
        world.merchant_id,
        world.creator,
        other.order_id,
        2000,
        "shop_mistake",
        REASON,
        NOW,
        str(uuid4()),
    )
    assert answer["state"] == "requested"


# --- Rules the database itself enforces ----------------------------------------------------------


def test_the_database_refuses_a_creator_who_checks(world):
    refund_id = request(world, 2000)
    with pytest.raises(IntegrityError), Session(world.engine) as db, db.begin():
        db.execute(
            update(RefundRequest)
            .where(RefundRequest.id == refund_id)
            .values(
                state="checked_yes", checked_by=world.creator, checked_at=NOW, check_note=EVIDENCE
            )
        )


@pytest.mark.parametrize("payer", ["checker", "creator"])
def test_the_database_refuses_a_checker_or_creator_who_pays(world, payer):
    refund_id = request(world, 2000)
    check(world, world.manager, refund_id)
    person = {"checker": world.manager, "creator": world.creator}[payer]
    with pytest.raises(IntegrityError), Session(world.engine) as db, db.begin():
        db.execute(
            update(RefundRequest)
            .where(RefundRequest.id == refund_id)
            .values(state="paid", paid_by=person, paid_at=NOW)
        )
    assert refund_state(world.engine, refund_id) == "checked_yes"


def test_the_database_refuses_a_payment_without_a_yes(world):
    refund_id = request(world, 2000)
    with pytest.raises(IntegrityError), Session(world.engine) as db, db.begin():
        db.execute(
            update(RefundRequest)
            .where(RefundRequest.id == refund_id)
            .values(state="paid", paid_by=world.payer, paid_at=NOW)
        )


@pytest.mark.parametrize("repeated", ["refund_id", "idempotency_key"])
def test_the_database_refuses_a_second_payment(world, repeated):
    first, second = request(world, 1), request(world, 2)
    row = {"refund_id": first, "idempotency_key": "key-1"}
    other = {"refund_id": second, "idempotency_key": "key-2"} | {repeated: row[repeated]}
    for values, allowed in ((row, True), (other, False)):
        payment = RefundPayment(
            merchant_id=world.merchant_id,
            paid_by=world.payer,
            amount_minor=1,
            paid_at=NOW,
            **values,
        )
        with Session(world.engine) as db:
            db.add(payment)
            if allowed:
                db.commit()
            else:
                with pytest.raises(IntegrityError):
                    db.commit()


# --- The AI has no path in -----------------------------------------------------------------------


def test_ai_has_no_path_to_check_or_pay():
    decision_names = {"create_request", "check", "pay"}
    assert not decision_names & set(agents.TOOL_SOURCES)
    assert not decision_names & set(vars(agents.ReadOnlyTools))
    assert not any(
        getattr(value, "__name__", "") == "retail.refund_flow" for value in vars(agents).values()
    )


def test_a_manager_of_another_shop_cannot_act_in_this_shop(world, harbor):
    """The shop named in the request is not enough: the actor must belong to that shop too."""
    refund_id = request(world, 2000)
    refused(
        world,
        403,
        "STAFF_ACCESS_DENIED",
        refund_flow.check,
        world.merchant_id,
        harbor.manager,
        refund_id,
        True,
        EVIDENCE,
        NOW,
    )
    check(world, world.manager, refund_id)
    refused(
        world,
        403,
        "STAFF_ACCESS_DENIED",
        refund_flow.pay,
        world.merchant_id,
        harbor.payer,
        refund_id,
        "pay-key-1",
        NOW,
    )
    assert refund_state(world.engine, refund_id) == "checked_yes"


def test_a_different_payer_repeating_a_paid_key_gets_no_payment_record(world, harbor):
    """The first payer's key answers only the first payer. Anyone else learns only "already paid"."""
    refund_id = request(world, 2000)
    check(world, world.manager, refund_id)
    pay(world, world.payer, refund_id, key="shared-key")
    refused(
        world,
        409,
        "ALREADY_PAID",
        refund_flow.pay,
        world.merchant_id,
        world.other_manager,
        refund_id,
        "shared-key",
        NOW,
    )
    assert count(world.engine, RefundPayment) == 1


# --- Why the money goes back, and the 30 days ----------------------------------------------------


def order_dates(world, ordered, delivered=None):
    with Session(world.engine) as db, db.begin():
        db.get(Order, world.order_id).created_at = ordered
        if delivered:
            db.add(
                FulfilmentEvent(
                    merchant_id=world.merchant_id,
                    order_id=world.order_id,
                    from_state="shipped",
                    to_state="delivered",
                    occurred_at=delivered,
                )
            )


def changed_mind(world, at):
    return (
        refund_flow.create_request,
        world.merchant_id,
        world.creator,
        world.order_id,
        2000,
        "change_of_mind",
        "The customer does not like the colour",
        at,
        str(uuid4()),
    )


# The owner's example: delivered 1 March at 10:00, last day 31 March until midnight in Chicago.
# Chicago is UTC-6 on 1 March 2027 and UTC-5 on 31 March: the clocks change in between.
DELIVERED = datetime(2027, 3, 1, 16, 0, tzinfo=UTC)
LAST_MOMENT = datetime(2027, 4, 1, 4, 59, 59, tzinfo=UTC)
ORDERED = datetime(2027, 2, 25, 12, 0, tzinfo=UTC)


def test_a_change_of_mind_is_accepted_until_midnight_of_the_30th_day(world):
    order_dates(world, ORDERED, DELIVERED)
    assert call(world.engine, *changed_mind(world, LAST_MOMENT))["state"] == "requested"


def test_a_change_of_mind_is_refused_from_midnight_on(world):
    order_dates(world, ORDERED, DELIVERED)
    late = LAST_MOMENT + timedelta(seconds=1)
    refused(world, 409, "RETURN_PERIOD_ENDED", *changed_mind(world, late))
    assert count(world.engine, RefundRequest) == 0


def test_the_delivery_day_is_read_on_the_chicago_clock(world):
    """02:00 in UTC on 2 March is still the evening of 1 March in Chicago."""
    order_dates(world, ORDERED, datetime(2027, 3, 2, 2, 0, tzinfo=UTC))
    refused(
        world,
        409,
        "RETURN_PERIOD_ENDED",
        *changed_mind(world, LAST_MOMENT + timedelta(seconds=1)),
    )


def test_a_change_of_mind_needs_a_delivered_order(world):
    order_dates(world, ORDERED)
    refused(world, 409, "ORDER_NOT_DELIVERED", *changed_mind(world, LAST_MOMENT))


def test_our_own_mistake_has_no_last_day(world):
    order_dates(world, ORDERED, DELIVERED)
    assert request(world, 2000, at=LAST_MOMENT + timedelta(days=200))


def test_an_order_from_before_the_rules_goes_to_a_person(world):
    """Placed 22 December at 23:59 in Chicago: older. One minute later the new rules hold."""
    before = datetime(2026, 12, 23, 5, 59, tzinfo=UTC)
    late = datetime(2027, 6, 1, tzinfo=UTC)
    order_dates(world, before, DELIVERED)
    assert call(world.engine, *changed_mind(world, late))["state"] == "requested"
    order_dates(world, before + timedelta(minutes=1))
    refused(world, 409, "RETURN_PERIOD_ENDED", *changed_mind(world, late))


def test_the_database_refuses_an_unknown_cause(world):
    with pytest.raises(IntegrityError):
        call(
            world.engine,
            refund_flow.create_request,
            world.merchant_id,
            world.creator,
            world.order_id,
            2000,
            "because",
            REASON,
            NOW,
            str(uuid4()),
        )


def test_the_same_request_sent_twice_is_one_refund(world):
    request_id = str(uuid4())

    def ask(amount_minor=200000, creator=world.creator, at=NOW):
        return call(
            world.engine,
            refund_flow.create_request,
            world.merchant_id,
            creator,
            world.order_id,
            amount_minor,
            "shop_mistake",
            REASON,
            at,
            request_id,
        )

    first = ask()
    assert ask(at=NOW + timedelta(days=2)) == first
    for changes in ({"amount_minor": 1}, {"creator": world.payer}):
        with pytest.raises(BusinessError) as refused:
            ask(**changes)
        assert refused.value.code == "REQUEST_CONFLICT"
    with Session(world.engine) as db:
        assert len(db.scalars(select(RefundRequest)).all()) == 1
        asked = select(AuditEvent).where(AuditEvent.event == "refund.requested")
        assert len(db.scalars(asked).all()) == 1
