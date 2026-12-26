"""Session 024 on PostgreSQL: a customer cancels one item of a processing order.

Covers what SQLite cannot: the new column is writable by the runtime role, the new notice kind is
accepted by the database check, and the stock goes back under the row rules.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from retail.models import (
    CustomerMessage,
    Inventory,
    Merchant,
    Order,
    OrderItem,
    RefundRequest,
    User,
    Variant,
)
from retail.support_models import PolicyVersion
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from qa.engineering.pg012_helpers import signed_in_desk
from qa.milestone_1.conftest import Shopper


@pytest.fixture
def engine(engineering_environment):
    return engineering_environment["migration_engine"]


def juniper_variants(engine):
    with Session(engine) as db:
        merchant_id = db.scalar(select(Merchant.id).where(Merchant.slug == "juniper"))
        return list(
            db.scalars(
                select(Variant.id)
                .where(Variant.merchant_id == merchant_id)
                .order_by(Variant.sku)
                .limit(2)
            ).all()
        )


def stock(engine, variant_id):
    with Session(engine) as db:
        return db.scalar(select(Inventory.on_hand).where(Inventory.variant_id == variant_id))


def test_a_customer_cancels_one_item_and_the_database_records_it(engineering_environment, engine):
    app = engineering_environment["app"]
    with Session(engine) as db, db.begin():
        merchant_id = db.scalar(select(Merchant.id).where(Merchant.slug == "juniper"))
        db.add(
            PolicyVersion(
                merchant_id=merchant_id,
                policy_key="cancellation",
                version="pg-2026-12-25-1",
                content="Only one item may be cancelled before the order is sent.",
                content_sha256="0" * 64,
                source="Fictional practice policy",
                approval_reference="OWNER-2026-12-25",
                status="approved",
                effective_from=datetime.now(UTC) - timedelta(days=1),
            )
        )
    first, second = juniper_variants(engine)
    before = stock(engine, first)
    shopper = Shopper(app, "juniper")
    shopper.register()
    assert shopper.put(first).status_code == 200
    assert shopper.put(second).status_code == 200
    result = shopper.checkout(shopper.cart()["version"], "pg024-" + uuid4().hex)
    assert result.status_code == 200 and result.json()["order_id"], result.text
    order_id = result.json()["order_id"]

    with Session(engine) as db:
        items = {
            row.variant_id: row.id
            for row in db.scalars(select(OrderItem).where(OrderItem.order_id == order_id)).all()
        }
    rules = shopper.client.get(f"{shopper.base}/orders/{order_id}/cancellation")
    assert rules.status_code == 200, rules.text
    assert rules.json()["policy_version"] == "pg-2026-12-25-1"

    cancelled = shopper.client.post(
        f"{shopper.base}/orders/{order_id}/items/{items[first]}/cancel", json={"confirmed": True}
    )
    assert cancelled.status_code == 200, cancelled.text
    again = shopper.client.post(
        f"{shopper.base}/orders/{order_id}/items/{items[first]}/cancel", json={"confirmed": True}
    )
    assert again.status_code == 200, again.text

    with Session(engine) as db:
        user_id = db.scalar(select(User.id).where(User.email == shopper.email))
        assert db.get(OrderItem, items[first]).cancelled_at is not None
        assert db.get(OrderItem, items[second]).cancelled_at is None
        notices = db.scalars(
            select(CustomerMessage).where(
                CustomerMessage.customer_id == user_id, CustomerMessage.kind == "item_cancelled"
            )
        ).all()
    assert len(notices) == 1
    assert stock(engine, first) == before
    refund_is_tied_to_the_item(app, engine, order_id, items[first], items[second])


def refund_is_tied_to_the_item(app, engine, order_id, cancelled, kept):
    """Staff ask for the item's refund once, and the database itself refuses a second one."""
    with Session(engine) as db:
        reference = db.get(Order, order_id).reference
        item = db.get(OrderItem, cancelled)
        amount = item.quantity * item.unit_price_minor
    desk = signed_in_desk(app, engine)
    body = {
        "order_reference": reference,
        "amount_minor": amount,
        "cause": "change_of_mind",
        "reason": "The customer cancelled this item.",
        "order_item_id": cancelled,
    }
    asked = desk.client.post(f"{desk.base}/refunds", json=body | {"request_id": str(uuid4())})
    assert asked.status_code == 201, asked.text
    again = desk.client.post(f"{desk.base}/refunds", json=body | {"request_id": str(uuid4())})
    assert (again.status_code, again.json()["error"]["code"]) == (409, "ITEM_NOT_WAITING")

    with Session(engine) as db:
        first = db.get(RefundRequest, asked.json()["refund_id"])
        copied = {
            name: getattr(first, name)
            for name in ("merchant_id", "order_id", "amount_minor", "cause", "reason", "created_by")
        }
        other_order = db.scalar(
            select(Order.id).where(Order.merchant_id == first.merchant_id, Order.id != order_id)
        )
    wrong = [(copied | {"order_item_id": cancelled}, "refund_requests_one_per_item")]
    if other_order:
        moved = copied | {"order_id": other_order, "order_item_id": kept}
        wrong.append((moved, "refund_requests_order_item_fkey"))
    for values, rule in wrong:
        with Session(engine) as db, pytest.raises(IntegrityError, match=rule):
            db.add(RefundRequest(**values, request_id=str(uuid4()), state="requested"))
            db.flush()
