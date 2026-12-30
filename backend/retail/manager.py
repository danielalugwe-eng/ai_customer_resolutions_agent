"""Manager control room: an overview of one shop, and price and name edits, for its Manager only.
Shop rules are in policy_desk.

Stock, orders, refunds, support cases and recent audit events are read from the same shop
scope the rest of the staff desk uses. Every edit is written to the audit log.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from retail.errors import BusinessError
from retail.models import (
    AuditEvent,
    CustomerMessage,
    Inventory,
    Order,
    Product,
    RefundRequest,
    Variant,
)
from retail.support_models import SupportConversation

LOW_STOCK_LEVEL = 5
RECENT_EVENTS = 20


def require_manager(actor: Any) -> None:
    if actor.active is not True or actor.kind != "staff" or actor.senior is not True:
        raise BusinessError(403, "MANAGER_REQUIRED", "Only a Manager can open the control room.")


def _counts(db: Session, statement: Select[Any]) -> dict[str, int]:
    return {key: int(total) for key, total in db.execute(statement).all()}


def overview(
    db: Session,
    merchant_id: str,
    actor: Any,
    *,
    support_model_mode: str,
    environment: str,
    now: datetime,
) -> dict[str, Any]:
    require_manager(actor)
    products = db.scalar(
        select(func.count()).select_from(Product).where(Product.merchant_id == merchant_id)
    )
    variants = db.scalar(
        select(func.count()).select_from(Variant).where(Variant.merchant_id == merchant_id)
    )
    low_stock = db.execute(
        select(
            Variant.sku,
            Product.name,
            Variant.attributes,
            Inventory.on_hand,
            Inventory.reserved,
        )
        .join(Product, Product.id == Variant.product_id)
        .join(Inventory, Inventory.variant_id == Variant.id)
        .where(
            Variant.merchant_id == merchant_id,
            Inventory.merchant_id == merchant_id,
            Inventory.on_hand - Inventory.reserved <= LOW_STOCK_LEVEL,
        )
        .order_by(Variant.sku)
    ).all()
    events = db.execute(
        select(AuditEvent.event, AuditEvent.target_ref, AuditEvent.created_at)
        .where(AuditEvent.merchant_id == merchant_id)
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id)
        .limit(RECENT_EVENTS)
    ).all()
    return {
        "generated_at": now,
        "catalogue": {"products": products, "variants": variants},
        "stock": {
            "low_stock_level": LOW_STOCK_LEVEL,
            "low": [
                {
                    "sku": sku,
                    "product": name,
                    "attributes": attributes,
                    "available": on_hand - reserved,
                }
                for sku, name, attributes, on_hand, reserved in low_stock
            ],
        },
        "orders": _counts(
            db,
            select(Order.status, func.count())
            .where(Order.merchant_id == merchant_id)
            .group_by(Order.status),
        ),
        "refunds": _counts(
            db,
            select(RefundRequest.state, func.count())
            .where(RefundRequest.merchant_id == merchant_id)
            .group_by(RefundRequest.state),
        ),
        "support_cases": _counts(
            db,
            select(SupportConversation.status, func.count())
            .where(SupportConversation.merchant_id == merchant_id)
            .group_by(SupportConversation.status),
        ),
        "customer_messages": db.scalar(
            select(func.count())
            .select_from(CustomerMessage)
            .where(CustomerMessage.merchant_id == merchant_id)
        ),
        "ai": {"support_model_mode": support_model_mode, "environment": environment},
        "recent_events": [
            {"event": event, "target": target, "at": at} for event, target, at in events
        ],
    }


PRICE_MAX_MINOR = 1_000_000


def price_list(db: Session, merchant_id: str, actor: Any) -> dict[str, Any]:
    require_manager(actor)
    rows = db.execute(
        select(
            Variant.id,
            Variant.sku,
            Product.id,
            Product.name,
            Variant.attributes,
            Variant.price_minor,
        )
        .join(Product, Product.id == Variant.product_id)
        .where(Variant.merchant_id == merchant_id, Product.merchant_id == merchant_id)
        .order_by(Variant.sku)
    ).all()
    return {
        "currency": "USD",
        "variants": [
            {
                "id": variant_id,
                "sku": sku,
                "product_id": product_id,
                "product": name,
                "attributes": attributes,
                "price_minor": price,
            }
            for variant_id, sku, product_id, name, attributes, price in rows
        ],
    }


def change_price(
    db: Session, merchant_id: str, actor: Any, variant_id: str, price_minor: int
) -> dict[str, Any]:
    """A Manager sets one option's price. Orders already placed keep the price they were sold at.

    The change is written to the audit log with the old and new price. Setting the same price
    again changes nothing and writes nothing.
    """
    require_manager(actor)
    variant = db.scalar(
        select(Variant)
        .where(Variant.merchant_id == merchant_id, Variant.id == variant_id)
        .with_for_update()
    )
    if variant is None:
        raise BusinessError(404, "VARIANT_NOT_FOUND", "That product option is not in this shop.")
    if variant.price_minor != price_minor:
        old = variant.price_minor
        variant.price_minor = price_minor
        db.add(
            AuditEvent(
                merchant_id=merchant_id,
                actor_id=actor.id,
                event="catalogue.price_changed",
                target_ref=f"{variant.id}:{old}>{price_minor}",
            )
        )
        db.flush()
    return {"id": variant.id, "sku": variant.sku, "price_minor": variant.price_minor}


def rename_product(
    db: Session, merchant_id: str, actor: Any, product_id: str, name: str
) -> dict[str, Any]:
    """A Manager renames one product. Orders already placed keep the name they were sold under.

    The audit record keeps the product and the start of its previous name, as far as it fits.
    Setting the same name again changes nothing and writes nothing.
    """
    require_manager(actor)
    cleaned = name.strip()
    if not cleaned:
        raise BusinessError(422, "NAME_REQUIRED", "Type a name for the product.")
    product = db.scalar(
        select(Product)
        .where(Product.merchant_id == merchant_id, Product.id == product_id)
        .with_for_update()
    )
    if product is None:
        raise BusinessError(404, "PRODUCT_NOT_FOUND", "That product is not in this shop.")
    if product.name != cleaned:
        db.add(
            AuditEvent(
                merchant_id=merchant_id,
                actor_id=actor.id,
                event="catalogue.product_renamed",
                target_ref=f"{product.id}:{product.name}"[:100],
            )
        )
        product.name = cleaned
        db.flush()
    return {"product_id": product.id, "product": product.name}
