"""Session 024 review fixes: money, records and privacy after an item is cancelled or returned."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from retail import refund_flow
from retail.models import FulfilmentEvent, Merchant, Order, OrderItem, User
from retail.privacy import anonymize_user
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from qa.session_021.test_refund_doors import Staff, shop  # noqa: F401
from qa.session_024.test_chat_item_actions import ask
from qa.session_024.test_item_return import (
    GOOD_REASON,
    approve_policy,
    mark_delivered,
    placed_order,
    return_url,
)

PRICE = 4_000


class Case:
    """An order of two $40 items; the tests cancel or return the first."""

    def __init__(self, shop):  # noqa: F811
        self.app, self.engine = shop
        approve_policy(self.engine, "cancellation")
        approve_policy(self.engine, "returns")
        self.shopper, self.order_id, *_ = placed_order(self.app, self.engine)
        with Session(self.engine) as db, db.begin():
            items = db.scalars(select(OrderItem).where(OrderItem.order_id == self.order_id)).all()
            for item in items:
                item.unit_price_minor = PRICE
            self.first, self.second = (item.id for item in items)
        self.set_total(2 * PRICE)
        self.reference = self.order()["reference"]

    def set_total(self, amount):
        with Session(self.engine) as db, db.begin():
            db.execute(update(Order).where(Order.id == self.order_id).values(total_minor=amount))

    def order(self):
        return self.shopper.client.get(f"{self.shopper.base}/orders/{self.order_id}").json()

    def cancel(self, item):
        return self.shopper.client.post(
            f"{self.shopper.base}/orders/{self.order_id}/items/{item}/cancel",
            json={"confirmed": True},
        )

    def give_back(self, item, reason=GOOD_REASON):
        return self.shopper.client.post(
            return_url(self.shopper, self.order_id, item),
            json={"confirmed": True, "reason": reason},
        )

    def refund_item(self, staff, item, amount=PRICE, cause="change_of_mind"):
        return staff.ask(self.reference, amount, cause, order_item_id=item)


@pytest.fixture
def case(shop):  # noqa: F811
    return Case(shop)


@pytest.fixture
def asker(case):
    return Staff(case.app, "asker")


def code(reply):
    return reply.json()["error"]["code"]


def test_a_cancelled_item_can_be_refunded_before_delivery_and_only_once(case, asker):
    assert case.cancel(case.first).status_code == 200
    (waiting,) = asker.refunds()["waiting_items"]
    assert (waiting["order_item_id"], waiting["amount_minor"], waiting["kind"]) == (
        case.first,
        PRICE,
        "cancelled",
    )
    asked = case.refund_item(asker, case.first)
    assert asked.status_code == 201, asked.text
    assert asker.refunds()["waiting_items"] == []
    assert code(case.refund_item(asker, case.first)) == "ITEM_NOT_WAITING"
    manager, payer = Staff(case.app, "manager"), Staff(case.app, "payer")
    assert manager.check(asked.json()["refund_id"]).status_code == 200
    assert payer.pay(asked.json()["refund_id"]).status_code == 200


def test_a_return_made_in_time_is_refunded_after_the_period_ends(case, asker):
    mark_delivered(case.engine, case.order_id, datetime.now(UTC))
    assert case.give_back(case.first).status_code == 200
    with Session(case.engine) as db, db.begin():
        db.execute(
            update(FulfilmentEvent)
            .where(
                FulfilmentEvent.order_id == case.order_id, FulfilmentEvent.to_state == "delivered"
            )
            .values(occurred_at=datetime.now(UTC) - timedelta(days=31))
        )
    assert code(asker.ask(case.reference, PRICE, "change_of_mind")) == "RETURN_PERIOD_ENDED"
    assert case.refund_item(asker, case.first).status_code == 201
    assert asker.refunds()["refunds"][0]["asked_late"] is False


def test_a_refused_item_refund_can_be_asked_for_again(case, asker):
    case.cancel(case.first)
    refund = case.refund_item(asker, case.first).json()["refund_id"]
    assert Staff(case.app, "manager").check(refund, approve=False).status_code == 200
    listed = asker.refunds()
    assert (listed["waiting_items"], listed["refunds"][0]["can_ask_again"]) == ([], True)
    assert case.refund_item(asker, case.first).status_code == 201
    assert [row["can_ask_again"] for row in asker.refunds()["refunds"]] == [False, False]


@pytest.mark.parametrize("gives_back", [False, True], ids=["cancelled", "returned"])
def test_no_message_promises_a_refund_that_a_manager_can_still_refuse(case, asker, gives_back):
    if gives_back:
        mark_delivered(case.engine, case.order_id, datetime.now(UTC))
        assert case.give_back(case.first).status_code == 200
    else:
        assert case.cancel(case.first).status_code == 200
    refund = case.refund_item(asker, case.first).json()["refund_id"]
    assert Staff(case.app, "manager").check(refund, approve=False).status_code == 200
    inbox = case.shopper.client.get(case.shopper.base + "/messages").json()["messages"]
    told = {message["kind"]: message["body"] for message in inbox}
    first = told["return_approved" if gives_back else "item_cancelled"]
    assert "will be refunded" not in first
    assert "the decision" in first
    assert "refund_refused" in told


def test_a_refused_item_refund_no_longer_keeps_money_back(case, asker):
    case.cancel(case.first)
    refund = case.refund_item(asker, case.first).json()["refund_id"]
    Staff(case.app, "manager").check(refund, approve=False)
    assert asker.ask(case.reference, 2 * PRICE).status_code == 201
    assert code(case.refund_item(asker, case.first)) == "REFUND_EXCEEDS_ORDER"


def test_the_same_item_request_sent_twice_gets_the_first_answer(case, asker):
    case.cancel(case.first)
    same = str(uuid4())
    first, again = (
        asker.ask(
            case.reference, PRICE, "change_of_mind", order_item_id=case.first, request_id=same
        )
        for _ in range(2)
    )
    assert (first.status_code, again.status_code) == (201, 201)
    assert first.json() == again.json()
    assert len(asker.refunds()["refunds"]) == 1


def test_staff_see_that_the_order_already_has_another_refund(case, asker):
    asker.ask(case.reference, 1_500)
    case.cancel(case.first)
    assert asker.refunds()["waiting_items"][0]["other_refunds_minor"] == 1_500


def test_a_refused_item_refund_shows_what_was_refunded_since(case, asker):
    case.cancel(case.first)
    refused = case.refund_item(asker, case.first).json()["refund_id"]
    Staff(case.app, "manager").check(refused, approve=False)
    whole = asker.ask(case.reference, 1_500).json()["refund_id"]
    sums = {row["refund_id"]: row["other_refunds_minor"] for row in asker.refunds()["refunds"]}
    assert sums == {refused: 1_500, whole: 0}


def test_a_refund_to_ask_again_comes_before_finished_ones(case, asker):
    case.cancel(case.first)
    askable = case.refund_item(asker, case.first).json()["refund_id"]
    manager = Staff(case.app, "manager")
    manager.check(askable, approve=False)
    later = asker.ask(case.reference, 1_500).json()["refund_id"]
    manager.check(later, approve=False)
    assert [row["refund_id"] for row in asker.refunds()["refunds"]] == [askable, later]


def test_a_long_waiting_list_says_that_more_wait(case, asker, monkeypatch):
    mark_delivered(case.engine, case.order_id, datetime.now(UTC))
    case.give_back(case.first)
    case.give_back(case.second)
    assert asker.refunds()["waiting_has_more"] is False
    monkeypatch.setattr(refund_flow, "LIST_LIMIT", 1)
    listed = asker.refunds()
    assert (len(listed["waiting_items"]), listed["waiting_has_more"]) == (1, True)


def test_an_item_refund_is_exactly_the_price_of_a_cancelled_or_returned_item(case, asker):
    assert code(case.refund_item(asker, case.first)) == "ITEM_NOT_WAITING"
    case.cancel(case.first)
    assert code(case.refund_item(asker, case.first, PRICE - 1)) == "ITEM_REFUND_MISMATCH"
    assert (
        code(case.refund_item(asker, case.first, PRICE, "shop_mistake")) == "ITEM_REFUND_MISMATCH"
    )
    assert code(case.refund_item(asker, case.second)) == "ITEM_NOT_WAITING"


def test_money_for_a_cancelled_item_is_kept_from_other_refunds(case, asker):
    case.cancel(case.first)
    assert code(asker.ask(case.reference, PRICE + 1)) == "REFUND_EXCEEDS_ORDER"
    assert asker.ask(case.reference, PRICE).status_code == 201
    assert case.refund_item(asker, case.first).status_code == 201


def test_nothing_is_cancelled_or_returned_after_a_full_refund(case, asker):
    assert asker.ask(case.reference, 2 * PRICE).status_code == 201
    refused = case.cancel(case.first)
    assert (refused.status_code, code(refused)) == (409, "ITEM_NOT_CANCELLABLE")
    mark_delivered(case.engine, case.order_id, datetime.now(UTC))
    refused = case.give_back(case.first)
    assert (refused.status_code, code(refused)) == (409, "ITEM_NOT_RETURNABLE")


def test_the_order_and_the_chat_say_the_item_was_cancelled(case):
    case.cancel(case.first)
    assert [bool(row["cancelled_at"]) for row in case.order()["items"]].count(True) == 1
    _, chat = ask(case.shopper, f"Where is my order {case.reference}?")
    assert chat["messages"][-1]["content"].count(" - cancelled") == 1


def test_a_return_reason_is_redacted_and_leaves_with_the_account(case):
    mark_delivered(case.engine, case.order_id, datetime.now(UTC))
    reason = "It does not fit, write to buyer@example.com please."
    assert case.give_back(case.first, reason).status_code == 200

    def saved():
        with Session(case.engine) as db:
            return db.get(OrderItem, case.first)

    assert "buyer@example.com" not in saved().return_reason
    with Session(case.engine) as db, db.begin():
        user = db.scalars(select(User).where(User.kind.in_(["customer", "demo"]))).first()
        anonymize_user(db, db.get(Merchant, user.merchant_id), user)
    assert saved().return_reason == "Removed when the account was deleted."
