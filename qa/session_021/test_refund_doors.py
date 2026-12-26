"""The staff refund doors over HTTP, on the SQLite stand-in."""

from itertools import count
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from retail.cli import set_manager_access, set_staff_access
from retail.models import RefundPayment, RefundRequest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from qa.milestone_1.conftest import Shopper
from qa.session_005.standin import provision_staff, standin_app

PASSWORD = "Invented staff phrase 12"
NOTE = "The photo shows a cracked lid"
ADDRESSES = count(1)


class Staff:
    def __init__(self, app, name, slug="juniper"):
        self.base = f"/api/v1/merchants/{slug}/staff"
        self.client = TestClient(
            app,
            base_url="http://127.0.0.1:8000",
            client=(f"198.51.100.{next(ADDRESSES)}", 50000),
            headers={"Origin": "http://127.0.0.1:5173"},
        )
        token = self.client.get(self.base + "/auth/csrf").json()["csrf_token"]
        reply = self.client.post(
            self.base + "/auth/login",
            json={"email": f"{name}@example.com", "password": PASSWORD},
            headers={"X-CSRF-Token": token},
        )
        assert reply.status_code == 200, reply.text
        self.client.headers["X-CSRF-Token"] = reply.json()["csrf_token"]

    def ask(self, reference, amount=100, cause="shop_mistake", **changes):
        body = {
            "order_reference": reference,
            "amount_minor": amount,
            "cause": cause,
            "reason": "The item arrived damaged",
            "request_id": str(uuid4()),
        }
        return self.client.post(self.base + "/refunds", json=body | changes)

    def check(self, refund_id, approve=True):
        return self.client.post(
            f"{self.base}/refunds/{refund_id}/check", json={"approve": approve, "note": NOTE}
        )

    def pay(self, refund_id, key=None):
        return self.client.post(
            f"{self.base}/refunds/{refund_id}/pay", json={"idempotency_key": key or str(uuid4())}
        )

    def refunds(self):
        return self.client.get(self.base + "/refunds").json()


@pytest.fixture
def shop(tmp_path):
    app, engine = standin_app(tmp_path / "doors.db", False)
    for name in ("asker", "payer", "manager"):
        provision_staff(engine, "juniper", f"{name}@example.com", PASSWORD)
    provision_staff(engine, "harbor", "neighbour@example.com", PASSWORD)
    set_manager_access(engine, "juniper", "manager@example.com", True)
    set_manager_access(engine, "harbor", "neighbour@example.com", True)
    yield app, engine
    engine.dispose()


@pytest.fixture
def customer(shop):
    shopper = Shopper(shop[0])
    shopper.register()
    return shopper


@pytest.fixture
def reference(customer):
    variant = "63583809-6068-5623-89ef-7149c81cd981"
    assert customer.put(variant).status_code == 200
    bought = customer.checkout(customer.cart()["version"], "doors-" + uuid4().hex).json()
    order = customer.client.get(f"{customer.base}/orders/{bought['order_id']}").json()
    return order["reference"]


def code(reply):
    return reply.status_code, reply.json()["error"]["code"]


def rows(engine, model):
    with Session(engine) as db:
        return db.scalar(select(func.count()).select_from(model))


def test_ask_check_pay_and_what_each_person_may_do(shop, reference):
    asker, manager, payer = (Staff(shop[0], name) for name in ("asker", "manager", "payer"))
    asked = asker.ask(reference)
    assert asked.status_code == 201, asked.text
    refund_id = asked.json()["refund_id"]

    def may(person):
        (row,) = person.refunds()["refunds"]
        return row["can_check"], row["can_pay"]

    assert [may(person) for person in (asker, manager, payer)] == [
        (False, False),
        (True, False),
        (False, False),
    ]
    assert code(asker.check(refund_id)) == (403, "CREATOR_CANNOT_CHECK")
    assert code(payer.check(refund_id)) == (403, "MANAGER_REQUIRED")
    assert manager.check(refund_id).json()["state"] == "checked_yes"
    assert [may(person) for person in (asker, manager, payer)] == [
        (False, False),
        (False, False),
        (False, True),
    ]
    assert code(asker.pay(refund_id)) == (403, "CREATOR_CANNOT_PAY")
    assert code(manager.pay(refund_id)) == (403, "CHECKER_CANNOT_PAY")
    key = str(uuid4())
    paid = payer.pay(refund_id, key)
    assert paid.json()["simulated"] is True
    assert payer.pay(refund_id, key).json()["payment_id"] == paid.json()["payment_id"]
    assert rows(shop[1], RefundPayment) == 1
    (row,) = payer.refunds()["refunds"]
    assert (row["state"], row["order_reference"], row["check_note"]) == ("paid", reference, NOTE)
    assert "email" not in str(row)


def test_asking_again_after_a_lost_answer_makes_one_refund(shop, reference):
    asker, request_id = Staff(shop[0], "asker"), str(uuid4())
    first = asker.ask(reference, request_id=request_id)
    assert asker.ask(reference, request_id=request_id).json() == first.json()
    assert code(asker.ask(reference, 7, request_id=request_id)) == (409, "REQUEST_CONFLICT")
    assert rows(shop[1], RefundRequest) == 1


def test_private_details_are_hidden_and_new_lines_are_allowed(shop, reference):
    asker, manager = Staff(shop[0], "asker"), Staff(shop[0], "manager")
    private = "Card 4111 1111 1111 1111\nwrite to ana@example.com"
    asked = asker.ask(reference, reason=private)
    assert asked.status_code == 201, asked.text
    door = f"{manager.base}/refunds/{asked.json()['refund_id']}/check"
    assert manager.client.post(door, json={"approve": True, "note": private}).is_success
    (row,) = asker.refunds()["refunds"]
    hidden = "Card [number redacted]\nwrite to [email redacted]"
    assert (row["reason"], row["check_note"]) == (hidden, hidden)


def test_a_change_of_mind_before_delivery_is_refused(shop, reference):
    asked = Staff(shop[0], "asker").ask(reference, cause="change_of_mind")
    assert code(asked) == (409, "ORDER_NOT_DELIVERED")


@pytest.mark.parametrize(
    "changes",
    [
        {"cause": "because"},
        {"cause": None},
        {"amount": 0},
        {"amount": 1.5},
        {"reason": "short"},
        {"order_id": str(uuid4())},
        {"request_id": "again"},
    ],
)
def test_a_wrong_request_is_refused(shop, reference, changes):
    assert Staff(shop[0], "asker").ask(reference, **changes).status_code == 422
    assert rows(shop[1], RefundRequest) == 0


def test_another_shop_sees_and_touches_nothing(shop, reference):
    asker, neighbour = Staff(shop[0], "asker"), Staff(shop[0], "neighbour", "harbor")
    refund_id = asker.ask(reference).json()["refund_id"]
    assert neighbour.refunds()["refunds"] == []
    assert code(neighbour.ask(reference)) == (404, "ORDER_NOT_FOUND")
    assert code(neighbour.check(refund_id)) == (404, "REFUND_NOT_FOUND")
    assert code(neighbour.pay(refund_id)) == (404, "REFUND_NOT_FOUND")


def test_a_customer_cannot_open_any_refund_door(customer, reference):
    door = f"{customer.base}/staff/refunds"
    assert customer.client.get(door).status_code == 401
    for path, body in (
        ("", {"order_reference": reference, "amount_minor": 1, "cause": "shop_mistake"}),
        (f"/{uuid4()}/check", {"approve": True, "note": NOTE}),
        (f"/{uuid4()}/pay", {"idempotency_key": str(uuid4())}),
    ):
        body = {"reason": NOTE, "request_id": str(uuid4()), **body} if not path else body
        assert customer.client.post(door + path, json=body).status_code == 401


def test_every_changing_door_needs_the_forgery_check(shop, reference):
    asker = Staff(shop[0], "asker")
    asker.client.headers.pop("X-CSRF-Token")
    refused = [asker.ask(reference), asker.check(uuid4()), asker.pay(uuid4())]
    assert [reply.status_code for reply in refused] == [403, 403, 403]


def test_a_switched_off_manager_is_locked_out(shop, reference):
    manager = Staff(shop[0], "manager")
    refund_id = Staff(shop[0], "asker").ask(reference).json()["refund_id"]
    set_staff_access(shop[1], "juniper", "manager@example.com", False)
    assert manager.check(refund_id).status_code == 401


def test_payment_is_closed_outside_the_practice_environment(shop, reference):
    asker, manager, payer = (Staff(shop[0], name) for name in ("asker", "manager", "payer"))
    refund_id = asker.ask(reference).json()["refund_id"]
    manager.check(refund_id)
    shop[0].state.settings.environment = "production"
    assert code(payer.pay(refund_id)) == (403, "SIMULATION_DISABLED")
    assert rows(shop[1], RefundPayment) == 0


def test_a_no_ends_it_and_frees_the_amount(shop, reference):
    asker, manager = Staff(shop[0], "asker"), Staff(shop[0], "manager")
    total_ask = asker.ask(reference)
    total = asker.refunds()["refunds"][0]["order_total_minor"]
    assert code(asker.ask(reference, amount=total)) == (409, "REFUND_EXCEEDS_ORDER")
    assert manager.check(total_ask.json()["refund_id"], approve=False).json()["state"] == "rejected"
    assert asker.ask(reference, amount=total).status_code == 201
