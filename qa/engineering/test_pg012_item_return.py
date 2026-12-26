"""Session 024 on PostgreSQL: a customer returns one delivered item, and the shop's rules approve it.

Covers what SQLite cannot: the runtime role may write the two new columns, and the database accepts
the new notice kind. The rule that a row cannot be both cancelled and returned is checked on SQLite
in qa/session_024/test_item_return.py.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from retail.models import CustomerMessage, FulfilmentEvent, Merchant, Order, OrderItem, Variant
from retail.support_models import PolicyVersion
from sqlalchemy import select
from sqlalchemy.orm import Session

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


def test_a_customer_returns_one_delivered_item_and_the_database_records_it(
    engineering_environment, engine
):
    app = engineering_environment["app"]
    with Session(engine) as db, db.begin():
        merchant_id = db.scalar(select(Merchant.id).where(Merchant.slug == "juniper"))
        db.add(
            PolicyVersion(
                merchant_id=merchant_id,
                policy_key="returns",
                version="pg-2026-12-25-1",
                content="Delivered items may be returned within 30 days.",
                content_sha256="0" * 64,
                source="Fictional practice policy",
                approval_reference="OWNER-2026-12-25",
                status="approved",
                effective_from=datetime.now(UTC) - timedelta(days=1),
            )
        )
    first, second = juniper_variants(engine)
    shopper = Shopper(app, "juniper")
    shopper.register()
    assert shopper.put(first).status_code == 200
    assert shopper.put(second).status_code == 200
    result = shopper.checkout(shopper.cart()["version"], "pg024r-" + uuid4().hex)
    assert result.status_code == 200 and result.json()["order_id"], result.text
    order_id = result.json()["order_id"]

    delivered_at = datetime.now(UTC)
    with Session(engine) as db, db.begin():
        order = db.get(Order, order_id)
        order.status = "delivered"
        for row in db.scalars(select(OrderItem).where(OrderItem.order_id == order_id)).all():
            row.unit_price_minor = 4_000
        db.add(
            FulfilmentEvent(
                merchant_id=order.merchant_id,
                order_id=order.id,
                from_state="shipped",
                to_state="delivered",
                occurred_at=delivered_at,
            )
        )
        items = {
            row.variant_id: row.id
            for row in db.scalars(select(OrderItem).where(OrderItem.order_id == order_id)).all()
        }

    rules = shopper.client.get(f"{shopper.base}/orders/{order_id}/returns")
    assert rules.status_code == 200, rules.text
    assert rules.json()["policy_version"] == "pg-2026-12-25-1"

    body = {"confirmed": True, "reason": "The lid arrived cracked and does not fit."}
    url = f"{shopper.base}/orders/{order_id}/items/{items[first]}/return"
    returned = shopper.client.post(url, json=body)
    assert returned.status_code == 200, returned.text
    again = shopper.client.post(url, json=body)
    assert again.status_code == 200, again.text

    with Session(engine) as db:
        user_id = db.scalar(select(Order.customer_id).where(Order.id == order_id))
        row = db.get(OrderItem, items[first])
        assert row.returned_at is not None
        assert row.return_reason == "The lid arrived cracked and does not fit."
        assert db.get(OrderItem, items[second]).returned_at is None
        notices = db.scalars(
            select(CustomerMessage).where(
                CustomerMessage.customer_id == user_id,
                CustomerMessage.kind == "return_approved",
            )
        ).all()
    assert len(notices) == 1
