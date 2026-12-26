"""Session 024: a customer cancels one item from a processing order, after confirming.

Runs on the SQLite stand-in. Run on its own:
    backend/.venv/Scripts/python.exe -B -X utf8 -m pytest -p no:cacheprovider -q qa/session_024/test_item_cancellation.py
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from retail.models import (
    AuditEvent,
    CustomerMessage,
    Inventory,
    Merchant,
    Order,
    OrderItem,
    Variant,
)
from retail.support_models import PolicyVersion
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from qa.milestone_1.conftest import Shopper
from qa.session_005.standin import standin_app

SLUG = "juniper"


@pytest.fixture
def standin(tmp_path_factory):
    app, engine = standin_app(tmp_path_factory.mktemp("cancel") / "cancel.db", inspector=False)
    yield app, engine
    engine.dispose()


def two_variants(engine):
    with Session(engine) as db:
        merchant_id = db.scalar(select(Merchant.id).where(Merchant.slug == SLUG))
        rows = db.scalars(
            select(Variant.id)
            .where(Variant.merchant_id == merchant_id)
            .order_by(Variant.sku)
            .limit(2)
        ).all()
        return list(rows)


def approve_cancellation_policy(engine):
    with Session(engine) as db, db.begin():
        merchant_id = db.scalar(select(Merchant.id).where(Merchant.slug == SLUG))
        db.add(
            PolicyVersion(
                merchant_id=merchant_id,
                policy_key="cancellation",
                version="2026-12-25-1",
                content="Only one item may be cancelled before the order is sent.",
                content_sha256="0" * 64,
                source="Fictional practice policy",
                approval_reference="OWNER-2026-12-25",
                status="approved",
                effective_from=datetime.now(UTC) - timedelta(days=1),
            )
        )


def placed_order(app, engine):
    shopper = Shopper(app, SLUG)
    shopper.register()
    first, second = two_variants(engine)
    assert shopper.put(first).status_code == 200
    assert shopper.put(second).status_code == 200
    result = shopper.checkout(shopper.cart()["version"], "s24-" + uuid4().hex)
    assert result.status_code == 200 and result.json()["order_id"], result.text
    return shopper, result.json()["order_id"], first, second


def item_ids(engine, order_id):
    with Session(engine) as db:
        return {
            row.variant_id: row.id
            for row in db.scalars(select(OrderItem).where(OrderItem.order_id == order_id)).all()
        }


def stock_on_hand(engine, variant_id):
    with Session(engine) as db:
        return db.scalar(select(Inventory.on_hand).where(Inventory.variant_id == variant_id))


def count_events(engine, event):
    with Session(engine) as db:
        return len(db.scalars(select(AuditEvent.id).where(AuditEvent.event == event)).all())


def item_messages(engine, customer_id):
    with Session(engine) as db:
        return db.scalars(
            select(CustomerMessage).where(
                CustomerMessage.customer_id == customer_id, CustomerMessage.kind == "item_cancelled"
            )
        ).all()


def test_without_an_approved_policy_nothing_is_cancelled(standin):
    app, engine = standin
    shopper, order_id, first, _ = placed_order(app, engine)
    rules = shopper.client.get(f"{shopper.base}/orders/{order_id}/cancellation").json()
    assert all(not item["can_cancel"] for item in rules["items"])
    assert rules["policy_version"] is None
    ids = item_ids(engine, order_id)
    reply = shopper.client.post(
        f"{shopper.base}/orders/{order_id}/items/{ids[first]}/cancel", json={"confirmed": True}
    )
    assert reply.status_code == 409
    assert reply.json()["error"]["code"] == "ITEM_NOT_CANCELLABLE"


def test_the_rules_show_both_items_and_the_policy_version(standin):
    app, engine = standin
    approve_cancellation_policy(engine)
    shopper, order_id, _, _ = placed_order(app, engine)
    rules = shopper.client.get(f"{shopper.base}/orders/{order_id}/cancellation").json()
    assert rules["policy_version"] == "2026-12-25-1"
    assert len(rules["items"]) == 2
    assert all(item["can_cancel"] for item in rules["items"])


def test_cancelling_needs_the_customer_to_confirm(standin):
    app, engine = standin
    approve_cancellation_policy(engine)
    shopper, order_id, first, _ = placed_order(app, engine)
    ids = item_ids(engine, order_id)
    reply = shopper.client.post(
        f"{shopper.base}/orders/{order_id}/items/{ids[first]}/cancel", json={"confirmed": False}
    )
    assert reply.status_code == 422
    assert reply.json()["error"]["code"] == "CONFIRMATION_REQUIRED"
    with Session(engine) as db:
        assert db.get(OrderItem, ids[first]).cancelled_at is None


def test_one_item_is_cancelled_and_the_other_is_left_alone(standin):
    app, engine = standin
    approve_cancellation_policy(engine)
    shopper, order_id, first, second = placed_order(app, engine)
    ids = item_ids(engine, order_id)
    stock_before = stock_on_hand(engine, first)
    reply = shopper.client.post(
        f"{shopper.base}/orders/{order_id}/items/{ids[first]}/cancel", json={"confirmed": True}
    )
    assert reply.status_code == 200, reply.text
    with Session(engine) as db:
        assert db.get(OrderItem, ids[first]).cancelled_at is not None
        assert db.get(OrderItem, ids[second]).cancelled_at is None
        assert db.get(Order, order_id).status == "processing"
    assert stock_on_hand(engine, first) == stock_before + 1
    assert len(item_messages(engine, shopper.user["id"])) == 1
    assert count_events(engine, "order.item_cancelled") == 1


def test_a_second_press_changes_nothing(standin):
    app, engine = standin
    approve_cancellation_policy(engine)
    shopper, order_id, first, _ = placed_order(app, engine)
    ids = item_ids(engine, order_id)
    url = f"{shopper.base}/orders/{order_id}/items/{ids[first]}/cancel"
    assert shopper.client.post(url, json={"confirmed": True}).status_code == 200
    stock_after_first = stock_on_hand(engine, first)
    again = shopper.client.post(url, json={"confirmed": True})
    assert again.status_code == 200
    assert stock_on_hand(engine, first) == stock_after_first
    assert len(item_messages(engine, shopper.user["id"])) == 1
    assert count_events(engine, "order.item_cancelled") == 1


def test_the_last_item_cannot_be_cancelled_here(standin):
    app, engine = standin
    approve_cancellation_policy(engine)
    shopper, order_id, first, second = placed_order(app, engine)
    ids = item_ids(engine, order_id)
    assert (
        shopper.client.post(
            f"{shopper.base}/orders/{order_id}/items/{ids[first]}/cancel",
            json={"confirmed": True},
        ).status_code
        == 200
    )
    reply = shopper.client.post(
        f"{shopper.base}/orders/{order_id}/items/{ids[second]}/cancel",
        json={"confirmed": True},
    )
    assert reply.status_code == 409
    assert "last item" in reply.json()["error"]["message"]


def test_a_sent_order_cannot_lose_an_item(standin):
    app, engine = standin
    approve_cancellation_policy(engine)
    shopper, order_id, first, _ = placed_order(app, engine)
    with Session(engine) as db, db.begin():
        db.execute(update(Order).where(Order.id == order_id).values(status="shipped"))
    ids = item_ids(engine, order_id)
    reply = shopper.client.post(
        f"{shopper.base}/orders/{order_id}/items/{ids[first]}/cancel", json={"confirmed": True}
    )
    assert reply.status_code == 409
    assert "already been sent" in reply.json()["error"]["message"]


def test_another_customer_cannot_see_or_cancel_the_order(standin):
    app, engine = standin
    approve_cancellation_policy(engine)
    shopper, order_id, first, _ = placed_order(app, engine)
    ids = item_ids(engine, order_id)
    stranger = Shopper(app, SLUG)
    stranger.register()
    assert stranger.client.get(f"{stranger.base}/orders/{order_id}/cancellation").status_code == 404
    reply = stranger.client.post(
        f"{stranger.base}/orders/{order_id}/items/{ids[first]}/cancel", json={"confirmed": True}
    )
    assert reply.status_code == 404
    with Session(engine) as db:
        assert db.get(OrderItem, ids[first]).cancelled_at is None


def test_an_item_from_another_order_is_refused(standin):
    app, engine = standin
    approve_cancellation_policy(engine)
    shopper, order_id, _, _ = placed_order(app, engine)
    other_shopper, other_order, first_other, _ = placed_order(app, engine)
    other_ids = item_ids(engine, other_order)
    reply = shopper.client.post(
        f"{shopper.base}/orders/{order_id}/items/{other_ids[first_other]}/cancel",
        json={"confirmed": True},
    )
    assert reply.status_code == 404
    assert reply.json()["error"]["code"] == "ITEM_NOT_FOUND"
