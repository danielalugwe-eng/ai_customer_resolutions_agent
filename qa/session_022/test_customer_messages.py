"""Customer messages and pretend emails over HTTP, on the SQLite stand-in.

SQLite has no row locks, column rights or row rules. Those are in
qa/engineering/test_pg012_messages.py.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from retail.cli import provision_operator, scoped_merchant, set_manager_access
from retail.models import CustomerMessage, Order, User
from retail.orders import advance_due
from retail.privacy import cleanup_merchant
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from qa.milestone_1.conftest import Shopper
from qa.session_005.standin import move_order, provision_staff, standin_app
from qa.session_021.test_refund_doors import PASSWORD, Staff

VARIANTS = {
    "juniper": "63583809-6068-5623-89ef-7149c81cd981",
    "harbor": "1c802bdc-d907-5ea2-9ab6-05323a09a10d",
}


@pytest.fixture
def shop(tmp_path):
    app, engine = standin_app(tmp_path / "messages.db", False)
    for name in ("asker", "payer", "manager"):
        provision_staff(engine, "juniper", f"{name}@example.com", PASSWORD)
    provision_staff(engine, "harbor", "neighbour@example.com", PASSWORD)
    set_manager_access(engine, "juniper", "manager@example.com", True)
    yield app, engine
    engine.dispose()


def customer(shop, slug="juniper"):
    shopper = Shopper(shop[0], slug)
    shopper.register()
    return shopper


def bought(shopper):
    assert shopper.put(VARIANTS[shopper.slug]).status_code == 200
    key = "messages-" + uuid4().hex
    order_id = shopper.checkout(shopper.cart()["version"], key).json()["order_id"]
    return shopper.client.get(f"{shopper.base}/orders/{order_id}").json()


def inbox(shopper):
    reply = shopper.client.get(shopper.base + "/messages")
    assert reply.status_code == 200, reply.text
    return reply.json()["messages"]


def kinds(shopper):
    return sorted(message["kind"] for message in inbox(shopper))


def unread(shopper):
    return shopper.client.get(shopper.base + "/messages/unread").json()["unread"]


def mark(shopper, *identifiers):
    return shopper.client.post(shopper.base + "/messages/read", json={"ids": list(identifiers)})


def ship(shop, order, state="shipped"):
    slug = order["reference"].split("-")[0].lower()
    move_order(shop[1], slug, order["reference"], state, datetime.now(UTC))


def waiting_chat(shopper):
    chat = shopper.client.post(shopper.base + "/support/conversations", json={}).json()
    asked = shopper.client.post(
        f"{shopper.base}/support/conversations/{chat['id']}/messages",
        json={"content": "I want to speak to a human", "request_id": str(uuid4())},
    )
    assert asked.json()["status"] == "escalated", asked.text
    return chat


def answer(staff, chat, kind="replies", request_id=None, content="Fictional private answer"):
    return staff.client.post(
        f"{staff.base}/cases/{chat['id']}/{kind}",
        json={"content": content, "request_id": request_id or str(uuid4())},
    )


def test_a_customer_hears_about_each_step_of_an_order(shop):
    shopper = customer(shop)
    order = bought(shopper)
    assert (inbox(shopper), unread(shopper)) == ([], 0)
    ship(shop, order)
    ship(shop, order, "delivered")
    delivered, shipped = inbox(shopper)
    assert (shipped["kind"], delivered["kind"]) == ("order_shipped", "order_delivered")
    for message in (shipped, delivered):
        assert order["reference"] in message["body"]
        assert (message["order_id"], message["read"]) == (order["id"], False)
    assert unread(shopper) == 2


def test_the_same_step_sent_again_is_told_once(shop):
    shopper = customer(shop)
    order = bought(shopper)
    staff = Staff(shop[0], "asker")
    body = {"to_state": "shipped", "stable_key": "same-step-" + uuid4().hex}
    for _ in range(2):
        moved = staff.client.post(f"{staff.base}/orders/{order['id']}/transitions", json=body)
        assert moved.status_code == 200, moved.text
    assert kinds(shopper) == ["order_shipped"]


def test_automatic_progress_is_told_too(shop):
    shopper = customer(shop)
    order = bought(shopper)
    actor_id = provision_operator(shop[1], "juniper")
    with Session(shop[1]) as db, db.begin():
        merchant = scoped_merchant(db, "juniper")
        actor = db.get_one(User, actor_id)
        # The test settings plan no next step by themselves.
        db.get_one(Order, order["id"]).next_transition_at = datetime.now(UTC)
        db.flush()
        assert advance_due(db, merchant, actor, datetime.now(UTC) + timedelta(hours=1)) == 1
    assert kinds(shopper) == ["order_shipped"]


def test_a_refund_is_told_when_approved_and_when_paid(shop):
    shopper = customer(shop)
    order = bought(shopper)
    asker, manager, payer = (Staff(shop[0], name) for name in ("asker", "manager", "payer"))
    refund_id = asker.ask(order["reference"], 1234).json()["refund_id"]
    assert inbox(shopper) == []
    assert manager.check(refund_id).status_code == 200
    key = str(uuid4())
    assert [payer.pay(refund_id, key).status_code for _ in range(2)] == [200, 200]
    paid, approved = inbox(shopper)
    assert (approved["kind"], paid["kind"]) == ("refund_approved", "refund_paid")
    assert "$12.34" in approved["body"] and "no real money moved" in paid["body"]
    # What staff wrote for each other stays with them.
    assert "cracked lid" not in str(inbox(shopper)) and "damaged" not in str(inbox(shopper))


def test_a_refused_refund_is_told_and_a_failed_step_is_not(shop):
    shopper = customer(shop)
    asker, manager = Staff(shop[0], "asker"), Staff(shop[0], "manager")
    refund_id = asker.ask(bought(shopper)["reference"]).json()["refund_id"]
    assert asker.check(refund_id).status_code == 403
    assert inbox(shopper) == []
    assert manager.check(refund_id, approve=False).status_code == 200
    assert kinds(shopper) == ["refund_refused"]


def test_a_staff_answer_is_told_without_its_text_and_a_private_note_is_not(shop):
    shopper, staff = customer(shop), Staff(shop[0], "asker")
    chat = waiting_chat(shopper)
    assert staff.client.post(f"{staff.base}/cases/{chat['id']}/claim").status_code == 200
    assert answer(staff, chat, "notes").status_code == 200
    assert inbox(shopper) == []
    request_id = str(uuid4())
    for _ in range(2):
        assert answer(staff, chat, request_id=request_id).status_code == 200
    (message,) = inbox(shopper)
    assert (message["kind"], message["order_id"]) == ("staff_reply", None)
    assert chat["reference"] in message["body"]
    assert "private answer" not in str(message)
    assert answer(staff, chat).status_code == 200
    assert kinds(shopper) == ["staff_reply"] * 2


def test_reading_marks_only_the_named_messages(shop):
    shopper = customer(shop)
    order = bought(shopper)
    ship(shop, order)
    (first,) = inbox(shopper)
    ship(shop, order, "delivered")
    assert mark(shopper, first["id"]).json() == {"unread": 1}
    assert [(m["kind"], m["read"]) for m in inbox(shopper)] == [
        ("order_delivered", False),
        ("order_shipped", True),
    ]
    assert mark(shopper).status_code == 422
    assert mark(shopper, "not-an-id").status_code == 422
    assert mark(shopper, *(str(uuid4()) for _ in range(51))).status_code == 422


def test_another_customer_and_another_shop_see_and_change_nothing(shop):
    owner, other, harbor = customer(shop), customer(shop), customer(shop, "harbor")
    ship(shop, bought(owner))
    (message,) = inbox(owner)
    for stranger in (other, harbor):
        assert inbox(stranger) == []
        assert mark(stranger, message["id"]).json() == {"unread": 0}
    assert unread(owner) == 1


def test_every_door_needs_the_right_person(shop):
    visitor, shopper, staff = Shopper(shop[0]), customer(shop), Staff(shop[0], "asker")
    for path in ("/messages", "/messages/unread", "/staff/outbox"):
        assert visitor.client.get(visitor.base + path).status_code == 401
    assert shopper.client.get(shopper.base + "/staff/outbox").status_code == 401
    assert staff.client.get(shopper.base + "/messages").status_code == 401
    shopper.client.headers.pop("X-CSRF-Token")
    assert mark(shopper, str(uuid4())).status_code == 403


def test_the_staff_list_shows_the_shops_pretend_emails_with_a_masked_address(shop):
    shopper = customer(shop)
    order = bought(shopper)
    ship(shop, order)
    found = Staff(shop[0], "payer").client.get(shopper.base + "/staff/outbox").json()
    (email,) = found["emails"]
    assert found["simulated"] is True and found["has_more"] is False
    assert email["subject"] == inbox(shopper)[0]["subject"]
    assert (email["to_name"], email["to_address"]) == ("QA shopper", "q***@example.com")
    assert shopper.email not in str(found)
    neighbour = Staff(shop[0], "neighbour", "harbor")
    assert neighbour.client.get(neighbour.base + "/outbox").json()["emails"] == []


def test_a_deleted_customer_keeps_no_message_and_gets_no_new_one(shop):
    shopper = customer(shop)
    order = bought(shopper)
    ship(shop, order)
    gone = shopper.client.request(
        "DELETE", shopper.base + "/account", json={"password": shopper.password}
    )
    assert gone.status_code == 204
    ship(shop, order, "delivered")
    with Session(shop[1]) as db:
        assert db.scalar(select(func.count()).select_from(CustomerMessage)) == 0


def test_the_clean_up_removes_only_messages_older_than_90_days(shop):
    shopper = customer(shop)
    order = bought(shopper)
    ship(shop, order)
    ship(shop, order, "delivered")
    now = datetime.now(UTC)
    with Session(shop[1]) as db, db.begin():
        for kind, days in (("order_shipped", 91), ("order_delivered", 89)):
            db.execute(
                update(CustomerMessage)
                .where(CustomerMessage.kind == kind)
                .values(created_at=now - timedelta(days=days))
            )
        counts = cleanup_merchant(db, scoped_merchant(db, "juniper"), now)
    assert counts["customer_messages_deleted"] == 1
    assert kinds(shopper) == ["order_delivered"]


def test_long_lists_are_cut_and_say_so(shop):
    shopper = customer(shop)
    now = datetime.now(UTC)
    with Session(shop[1]) as db, db.begin():
        db.add_all(
            CustomerMessage(
                merchant_id=shopper.user["merchant_id"],
                customer_id=shopper.user["id"],
                kind="staff_reply",
                source_id=str(uuid4()),
                subject=f"Number {number}",
                body="Invented",
                created_at=now + timedelta(seconds=number),
            )
            for number in range(201)
        )
    found = shopper.client.get(shopper.base + "/messages").json()
    assert (len(found["messages"]), found["has_more"]) == (50, True)
    assert found["messages"][0]["subject"] == "Number 200"
    sent = Staff(shop[0], "asker").client.get(shopper.base + "/staff/outbox").json()
    assert (len(sent["emails"]), sent["has_more"]) == (200, True)


@pytest.mark.parametrize("change", [{"kind": "advert"}, {"order_id": None}])
def test_the_table_refuses_an_unknown_or_nameless_message(shop, change):
    shopper = customer(shop)
    order = bought(shopper)
    row = {
        "merchant_id": shopper.user["merchant_id"],
        "customer_id": shopper.user["id"],
        "kind": "order_shipped",
        "source_id": order["id"],
        "order_id": order["id"],
        "subject": "Invented",
        "body": "Invented",
    }
    with Session(shop[1]) as db:
        db.add(CustomerMessage(**row | change))
        with pytest.raises(IntegrityError):
            db.flush()


def test_a_backlog_of_unread_messages_is_worked_through_in_full(shop):
    shopper = customer(shop)
    now = datetime.now(UTC)
    with Session(shop[1]) as db, db.begin():
        db.add_all(
            CustomerMessage(
                merchant_id=shopper.user["merchant_id"],
                customer_id=shopper.user["id"],
                kind="staff_reply",
                source_id=str(uuid4()),
                subject=f"Number {number}",
                body="Invented",
                created_at=now + timedelta(seconds=number),
            )
            for number in range(60)
        )
    assert unread(shopper) == 60
    first = shopper.client.get(shopper.base + "/messages").json()
    assert (len(first["messages"]), first["has_more"]) == (50, True)
    assert all(not message["read"] for message in first["messages"])
    left = mark(shopper, *[message["id"] for message in first["messages"]]).json()
    assert left["unread"] == 10
    second = shopper.client.get(shopper.base + "/messages").json()
    still_new = [message["id"] for message in second["messages"] if not message["read"]]
    assert len(still_new) == 10
    assert mark(shopper, *still_new).json()["unread"] == 0
    assert unread(shopper) == 0
