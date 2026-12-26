from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import case, select
from sqlalchemy.orm import Session

from retail.catalogue import image_dto
from retail.errors import BusinessError
from retail.messages import lock_active_customer, tell_order_moved
from retail.models import (
    AuditEvent,
    FulfilmentEvent,
    Merchant,
    Order,
    OrderItem,
    ProductImage,
    SimulationEvent,
    User,
    Variant,
)


def order_dto(db: Session, order: Order) -> dict[str, Any]:
    items = db.scalars(
        select(OrderItem)
        .where(OrderItem.order_id == order.id, OrderItem.merchant_id == order.merchant_id)
        .order_by(OrderItem.sku)
    ).all()
    merchant = db.get(Merchant, order.merchant_id)
    assert merchant is not None
    images = {
        identifier: image
        for identifier, image in db.execute(
            select(Variant.id, ProductImage)
            .join(
                ProductImage,
                (ProductImage.subject_id == Variant.image_subject_id)
                & (ProductImage.product_id == Variant.product_id)
                & (ProductImage.merchant_id == Variant.merchant_id),
            )
            .where(
                Variant.merchant_id == order.merchant_id,
                Variant.id.in_([item.variant_id for item in items]),
            )
        ).all()
    }
    events = db.scalars(
        select(FulfilmentEvent)
        .where(
            FulfilmentEvent.order_id == order.id, FulfilmentEvent.merchant_id == order.merchant_id
        )
        .order_by(
            FulfilmentEvent.occurred_at,
            case(
                {"placed": 0, "processing": 1, "shipped": 2, "delivered": 3},
                value=FulfilmentEvent.to_state,
            ),
        )
    ).all()
    return {
        "id": order.id,
        "reference": order.reference,
        "status": order.status,
        "payment_status": "captured",
        "currency": order.currency,
        "total_minor": order.total_minor,
        "created_at": order.created_at.isoformat(),
        "policy_context": order.policy_context
        if order.policy_context is not None
        else {
            "binding_state": "LEGACY_UNKNOWN",
            "policy_bundle_id": None,
            "policy_version": None,
            "policy_content_sha256": None,
            "human_review_required": True,
        },
        "shipping_minor": 0,
        "tax_minor": 0,
        "items": [
            {
                "product_name": item.product_name,
                "sku": item.sku,
                "attributes": item.attributes,
                "quantity": item.quantity,
                "unit_price_minor": item.unit_price_minor,
                "line_total_minor": item.quantity * item.unit_price_minor,
                "cancelled_at": item.cancelled_at.isoformat() if item.cancelled_at else None,
                "returned_at": item.returned_at.isoformat() if item.returned_at else None,
                "sale_unit": str(item.attributes.get("sale_unit", "item")),
                "image": image_dto(images[item.variant_id], merchant)
                if item.variant_id in images
                else None,
            }
            for item in items
        ],
        "fulfilment_events": [
            {
                "from_state": event.from_state,
                "to_state": event.to_state,
                "occurred_at": event.occurred_at.isoformat(),
            }
            for event in events
        ],
    }


def owned_order(db: Session, merchant: Merchant, user: User, order_id: str) -> Order:
    order = db.scalar(
        select(Order).where(
            Order.id == order_id, Order.merchant_id == merchant.id, Order.customer_id == user.id
        )
    )
    if order is None:
        raise BusinessError(404, "NOT_FOUND", "Order is unavailable.")
    return order


def advance_order(
    db: Session,
    merchant: Merchant,
    actor: User,
    order_id: str,
    to_state: str,
    stable_key: str,
    logical_at: datetime,
) -> str:
    if actor.merchant_id != merchant.id or actor.kind != "staff" or not actor.active:
        raise BusinessError(403, "FORBIDDEN", "A merchant-scoped simulation operator is required.")
    # The customer comes before the order, as in the customer's own requests, or the two could
    # block each other.
    customer_id = db.scalar(
        select(Order.customer_id).where(Order.id == order_id, Order.merchant_id == merchant.id)
    )
    if customer_id is not None:
        lock_active_customer(db, merchant.id, customer_id)
    order = db.scalar(
        select(Order)
        .where(Order.id == order_id, Order.merchant_id == merchant.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if order is None:
        raise BusinessError(404, "NOT_FOUND", "Order is unavailable.")
    previous = db.scalar(
        select(SimulationEvent).where(
            SimulationEvent.merchant_id == merchant.id, SimulationEvent.stable_key == stable_key
        )
    )
    if previous is not None:
        if previous.order_id != order_id or previous.to_state != to_state:
            raise BusinessError(
                409, "SIMULATION_CONFLICT", "This simulation key belongs to another transition."
            )
        return previous.to_state
    if (order.status, to_state) not in {("processing", "shipped"), ("shipped", "delivered")}:
        raise BusinessError(409, "INVALID_TRANSITION", "This fulfilment transition is unavailable.")
    latest = db.scalar(
        select(FulfilmentEvent.occurred_at)
        .where(
            FulfilmentEvent.merchant_id == order.merchant_id,
            FulfilmentEvent.order_id == order.id,
        )
        .order_by(FulfilmentEvent.occurred_at.desc())
        .limit(1)
    )
    if latest is not None and logical_at < latest:
        raise BusinessError(
            409, "INVALID_CLOCK", "Simulation time cannot precede the previous event."
        )
    db.add(
        FulfilmentEvent(
            merchant_id=merchant.id,
            order_id=order.id,
            from_state=order.status,
            to_state=to_state,
            occurred_at=logical_at,
        )
    )
    db.add(
        SimulationEvent(
            merchant_id=merchant.id,
            order_id=order.id,
            stable_key=stable_key,
            to_state=to_state,
            occurred_at=logical_at,
        )
    )
    order.status = to_state
    order.next_transition_at = logical_at + timedelta(seconds=60) if to_state == "shipped" else None
    db.add(
        AuditEvent(
            merchant_id=merchant.id,
            actor_id=actor.id,
            event=f"fulfilment.{to_state}",
            target_ref=order.id,
        )
    )
    db.flush()
    tell_order_moved(db, order)
    return to_state


def advance_due(db: Session, merchant: Merchant, actor: User, now: datetime | None = None) -> int:
    clock = now or datetime.now(UTC)
    due = (
        Order.merchant_id == merchant.id,
        Order.next_transition_at <= clock,
        Order.status.in_(["processing", "shipped"]),
    )
    found = db.execute(select(Order.id, Order.customer_id).where(*due)).all()
    # Customers are locked before orders, as in their own requests, and in id order, as
    # cleanup_merchant locks them, so none of these can wait on each other.
    for customer_id in sorted({row.customer_id for row in found}):
        lock_active_customer(db, merchant.id, customer_id)
    # An order that changed meanwhile is no longer due, so the conditions are checked again.
    orders = db.scalars(
        select(Order)
        .where(*due, Order.id.in_([row.id for row in found]))
        .order_by(Order.id)
        .with_for_update(skip_locked=True)
    ).all()
    for order in orders:
        to_state = "shipped" if order.status == "processing" else "delivered"
        advance_order(db, merchant, actor, order.id, to_state, f"auto:{order.id}:{to_state}", clock)
    return len(orders)
