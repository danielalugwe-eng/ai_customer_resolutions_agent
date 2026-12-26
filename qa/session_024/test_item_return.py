"""Session 024: a customer asks to return one delivered item, and the shop's rules approve it.

Runs on the SQLite stand-in. Run on its own:
    backend/.venv/Scripts/python.exe -B -X utf8 -m pytest -p no:cacheprovider -q qa/session_024/test_item_return.py

Setup note: these tests mark an order delivered by writing the order status and one fulfilment
event straight into the stand-in database. The shop's own delivery step is not used here.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from retail.models import (
    AuditEvent,
    CustomerMessage,
    FulfilmentEvent,
    Inventory,
    Merchant,
    Order,
    OrderItem,
    Variant,
)
from retail.support_models import PolicyVersion
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from qa.milestone_1.conftest import Shopper
from qa.session_005.standin import standin_app

SLUG = "juniper"
GOOD_REASON = "The lid arrived cracked and it does not fit the jar."


@pytest.fixture
def standin(tmp_path_factory):
    app, engine = standin_app(tmp_path_factory.mktemp("return") / "return.db", inspector=False)
    yield app, engine
    engine.dispose()


def two_variants(engine):
    with Session(engine) as db:
        merchant_id = db.scalar(select(Merchant.id).where(Merchant.slug == SLUG))
        return list(
            db.scalars(
                select(Variant.id)
                .where(Variant.merchant_id == merchant_id)
                .order_by(Variant.sku)
                .limit(2)
            ).all()
        )


def approve_policy(engine, policy_key="returns"):
    with Session(engine) as db, db.begin():
        merchant_id = db.scalar(select(Merchant.id).where(Merchant.slug == SLUG))
        db.add(
            PolicyVersion(
                merchant_id=merchant_id,
                policy_key=policy_key,
                version="2026-12-25-1",
                content="Delivered items may be returned within 30 days.",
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
    result = shopper.checkout(shopper.cart()["version"], "s24r-" + uuid4().hex)
    assert result.status_code == 200 and result.json()["order_id"], result.text
    return shopper, result.json()["order_id"], first, second


def mark_delivered(engine, order_id, when):
    with Session(engine) as db, db.begin():
        order = db.get(Order, order_id)
        order.status = "delivered"
        db.add(
            FulfilmentEvent(
                merchant_id=order.merchant_id,
                order_id=order.id,
                from_state="shipped",
                to_state="delivered",
                occurred_at=when,
            )
        )


def item_ids(engine, order_id):
    with Session(engine) as db:
        return {
            row.variant_id: row.id
            for row in db.scalars(select(OrderItem).where(OrderItem.order_id == order_id)).all()
        }


def return_url(shopper, order_id, item_id):
    return f"{shopper.base}/orders/{order_id}/items/{item_id}/return"


def return_notices(engine, customer_id):
    with Session(engine) as db:
        return db.scalars(
            select(CustomerMessage).where(
                CustomerMessage.customer_id == customer_id,
                CustomerMessage.kind == "return_approved",
            )
        ).all()


def delivered_order(standin, when=None):
    app, engine = standin
    approve_policy(engine)
    shopper, order_id, first, second = placed_order(app, engine)
    # Test setup: both items cost $40, so the $100 limit does not decide these tests.
    with Session(engine) as db, db.begin():
        for row in db.scalars(select(OrderItem).where(OrderItem.order_id == order_id)).all():
            row.unit_price_minor = 4_000
    mark_delivered(engine, order_id, when or datetime.now(UTC))
    return shopper, engine, order_id, item_ids(engine, order_id), first, second


def test_an_order_not_yet_delivered_cannot_be_returned(standin):
    app, engine = standin
    approve_policy(engine)
    shopper, order_id, first, _ = placed_order(app, engine)
    rules = shopper.client.get(f"{shopper.base}/orders/{order_id}/returns").json()
    assert all(not item["can_return"] for item in rules["items"])
    ids = item_ids(engine, order_id)
    reply = shopper.client.post(
        return_url(shopper, order_id, ids[first]),
        json={"confirmed": True, "reason": GOOD_REASON},
    )
    assert reply.status_code == 409
    assert reply.json()["error"]["code"] == "ITEM_NOT_RETURNABLE"


def test_without_an_approved_returns_policy_nothing_is_returned(standin):
    app, engine = standin
    shopper, order_id, first, _ = placed_order(app, engine)
    mark_delivered(engine, order_id, datetime.now(UTC))
    rules = shopper.client.get(f"{shopper.base}/orders/{order_id}/returns").json()
    assert rules["policy_version"] is None
    ids = item_ids(engine, order_id)
    reply = shopper.client.post(
        return_url(shopper, order_id, ids[first]),
        json={"confirmed": True, "reason": GOOD_REASON},
    )
    assert reply.status_code == 409
    assert reply.json()["error"]["code"] == "ITEM_NOT_RETURNABLE"


def test_the_rules_show_the_limit_and_the_last_day(standin):
    shopper, engine, order_id, _, _, _ = delivered_order(standin)
    rules = shopper.client.get(f"{shopper.base}/orders/{order_id}/returns").json()
    assert rules["policy_version"] == "2026-12-25-1"
    assert rules["return_limit_minor"] == 10_000
    assert rules["last_return_day"] is not None
    assert all(item["can_return"] for item in rules["items"])


def test_a_delivered_item_is_returned_with_a_reason_and_a_notice(standin):
    shopper, engine, order_id, ids, first, second = delivered_order(standin)
    with Session(engine) as db:
        stock_before = db.scalar(select(Inventory.on_hand).where(Inventory.variant_id == first))
    reply = shopper.client.post(
        return_url(shopper, order_id, ids[first]),
        json={"confirmed": True, "reason": f"  {GOOD_REASON}  "},
    )
    assert reply.status_code == 200, reply.text
    with Session(engine) as db:
        returned = db.get(OrderItem, ids[first])
        other = db.get(OrderItem, ids[second])
        stock_after = db.scalar(select(Inventory.on_hand).where(Inventory.variant_id == first))
        audits = db.scalars(
            select(AuditEvent.id).where(AuditEvent.event == "order.item_return_approved")
        ).all()
        customer_id = db.scalar(select(Order.customer_id).where(Order.id == order_id))
    assert returned.returned_at is not None
    assert returned.return_reason == GOOD_REASON
    assert other.returned_at is None
    assert stock_after == stock_before
    assert len(audits) == 1
    assert len(return_notices(engine, customer_id)) == 1


def test_a_blank_or_short_reason_is_refused(standin):
    shopper, engine, order_id, ids, first, _ = delivered_order(standin)
    for reason in ["", "   ", "too short"]:
        reply = shopper.client.post(
            return_url(shopper, order_id, ids[first]), json={"confirmed": True, "reason": reason}
        )
        assert reply.status_code == 422, reason
        assert reply.json()["error"]["code"] == "REASON_REQUIRED"
    with Session(engine) as db:
        assert db.get(OrderItem, ids[first]).returned_at is None


def test_the_return_needs_the_customer_to_confirm(standin):
    shopper, engine, order_id, ids, first, _ = delivered_order(standin)
    reply = shopper.client.post(
        return_url(shopper, order_id, ids[first]),
        json={"confirmed": False, "reason": GOOD_REASON},
    )
    assert reply.status_code == 422
    assert reply.json()["error"]["code"] == "CONFIRMATION_REQUIRED"
    with Session(engine) as db:
        assert db.get(OrderItem, ids[first]).returned_at is None


def test_an_item_over_the_limit_is_left_to_the_shop_team(standin):
    shopper, engine, order_id, ids, first, _ = delivered_order(standin)
    with Session(engine) as db, db.begin():
        db.get(OrderItem, ids[first]).unit_price_minor = 20_000
    reply = shopper.client.post(
        return_url(shopper, order_id, ids[first]),
        json={"confirmed": True, "reason": GOOD_REASON},
    )
    assert reply.status_code == 409
    assert "over the limit" in reply.json()["error"]["message"]


def test_a_return_after_the_thirty_days_is_refused(standin):
    shopper, engine, order_id, ids, first, _ = delivered_order(
        standin, when=datetime.now(UTC) - timedelta(days=31)
    )
    reply = shopper.client.post(
        return_url(shopper, order_id, ids[first]),
        json={"confirmed": True, "reason": GOOD_REASON},
    )
    assert reply.status_code == 409
    assert reply.json()["error"]["code"] == "ITEM_NOT_RETURNABLE"


def test_an_order_placed_before_the_rules_started_is_left_to_the_shop_team(standin):
    shopper, engine, order_id, ids, first, _ = delivered_order(standin)
    with Session(engine) as db, db.begin():
        db.get(Order, order_id).created_at = datetime(2026, 12, 1, tzinfo=UTC)
    reply = shopper.client.post(
        return_url(shopper, order_id, ids[first]),
        json={"confirmed": True, "reason": GOOD_REASON},
    )
    assert reply.status_code == 409
    assert "too old" in reply.json()["error"]["message"]


def test_a_cancelled_item_cannot_also_be_returned(standin):
    shopper, engine, order_id, ids, first, _ = delivered_order(standin)
    with Session(engine) as db, db.begin():
        db.get(OrderItem, ids[first]).cancelled_at = datetime.now(UTC)
    reply = shopper.client.post(
        return_url(shopper, order_id, ids[first]),
        json={"confirmed": True, "reason": GOOD_REASON},
    )
    assert reply.status_code == 409
    assert "cancelled" in reply.json()["error"]["message"]


def test_a_second_press_changes_nothing(standin):
    shopper, engine, order_id, ids, first, _ = delivered_order(standin)
    url = return_url(shopper, order_id, ids[first])
    body = {"confirmed": True, "reason": GOOD_REASON}
    assert shopper.client.post(url, json=body).status_code == 200
    again = shopper.client.post(url, json=body)
    assert again.status_code == 200, again.text
    with Session(engine) as db:
        customer_id = db.scalar(select(Order.customer_id).where(Order.id == order_id))
    assert len(return_notices(engine, customer_id)) == 1


def test_a_row_cannot_be_both_cancelled_and_returned(standin):
    shopper, engine, order_id, ids, first, _ = delivered_order(standin)
    with pytest.raises(IntegrityError):
        with Session(engine) as db, db.begin():
            row = db.get(OrderItem, ids[first])
            row.cancelled_at = datetime.now(UTC)
            row.returned_at = datetime.now(UTC)
            row.return_reason = GOOD_REASON
