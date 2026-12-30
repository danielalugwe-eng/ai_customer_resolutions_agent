import hashlib
import json
import secrets
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Row, delete, select
from sqlalchemy.orm import Session

from retail.catalogue import image_dto, sale_unit
from retail.errors import BusinessError
from retail.models import (
    ActionExecution,
    AuditEvent,
    Cart,
    CartItem,
    Checkout,
    FulfilmentEvent,
    Inventory,
    Merchant,
    Order,
    OrderItem,
    Payment,
    Product,
    ProductImage,
    User,
    Variant,
)
from retail.schemas import CheckoutInput
from retail.settings import Settings


def get_cart(db: Session, merchant: Merchant, user: User, lock: bool = False) -> Cart:
    query = select(Cart).where(Cart.merchant_id == merchant.id, Cart.customer_id == user.id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    cart = db.scalar(query)
    if cart is None:
        raise BusinessError(409, "CART_UNAVAILABLE", "This account has no active cart.")
    return cart


def cart_rows(
    db: Session, cart: Cart
) -> Sequence[Row[tuple[CartItem, Variant, Product, Inventory, ProductImage]]]:
    return db.execute(
        select(CartItem, Variant, Product, Inventory, ProductImage)
        .join(Variant, Variant.id == CartItem.variant_id)
        .join(Product, Product.id == Variant.product_id)
        .join(Inventory, Inventory.variant_id == Variant.id)
        .join(ProductImage, ProductImage.subject_id == Variant.image_subject_id)
        .where(
            CartItem.cart_id == cart.id,
            *(
                table.merchant_id == cart.merchant_id
                for table in (CartItem, Variant, Product, Inventory, ProductImage)
            ),
        )
        .order_by(Variant.id)
    ).all()


def cart_dto(db: Session, merchant: Merchant, cart: Cart) -> dict[str, Any]:
    items = [
        {
            "variant_id": variant.id,
            "product_id": product.id,
            "product_name": product.name,
            "sku": variant.sku,
            "attributes": variant.attributes,
            "quantity": item.quantity,
            "unit_price_minor": variant.price_minor,
            "line_total_minor": variant.price_minor * item.quantity,
            "available_quantity": inventory.on_hand - inventory.reserved,
            "sale_unit": sale_unit(variant),
            "image": image_dto(image, merchant),
        }
        for item, variant, product, inventory, image in cart_rows(db, cart)
    ]
    subtotal = sum(item["line_total_minor"] for item in items)
    return {
        "id": cart.id,
        "version": cart.version,
        "items": items,
        "subtotal_minor": subtotal,
        "total_minor": subtotal,
        "currency": "USD",
    }


def put_item(db: Session, merchant: Merchant, user: User, variant_id: str, quantity: int) -> Cart:
    cart = get_cart(db, merchant, user, lock=True)
    row = db.execute(
        select(Variant, Inventory)
        .join(Inventory, Inventory.variant_id == Variant.id)
        .where(
            Variant.id == variant_id,
            Variant.merchant_id == merchant.id,
            Inventory.merchant_id == merchant.id,
        )
    ).one_or_none()
    if row is None:
        raise BusinessError(404, "NOT_FOUND", "Variant is unavailable.")
    variant, inventory = row
    if quantity > inventory.on_hand - inventory.reserved:
        raise BusinessError(409, "INSUFFICIENT_STOCK", "This quantity is unavailable.")
    item = db.scalar(
        select(CartItem).where(
            CartItem.merchant_id == merchant.id,
            CartItem.cart_id == cart.id,
            CartItem.variant_id == variant.id,
        )
    )
    if item is None:
        db.add(
            CartItem(
                merchant_id=merchant.id,
                cart_id=cart.id,
                variant_id=variant.id,
                quantity=quantity,
                reviewed_price_minor=variant.price_minor,
            )
        )
    else:
        item.quantity = quantity
        item.reviewed_price_minor = variant.price_minor
    cart.version += 1
    db.flush()
    return cart


def remove_item(db: Session, merchant: Merchant, user: User, variant_id: str) -> Cart:
    cart = get_cart(db, merchant, user, lock=True)
    item = db.scalar(
        select(CartItem).where(
            CartItem.merchant_id == merchant.id,
            CartItem.cart_id == cart.id,
            CartItem.variant_id == variant_id,
        )
    )
    if item is None:
        raise BusinessError(404, "NOT_FOUND", "Cart item is unavailable.")
    db.delete(item)
    cart.version += 1
    db.flush()
    return cart


def checkout(
    db: Session,
    merchant: Merchant,
    user: User,
    request: CheckoutInput,
    key: str,
    settings: Settings,
) -> dict[str, Any]:
    request_hash = hashlib.sha256(
        json.dumps(request.model_dump(), sort_keys=True).encode()
    ).hexdigest()
    # A shared cart lock serializes attempts with different keys as well as concurrent retries.
    cart = get_cart(db, merchant, user, lock=True)
    previous = db.scalar(
        select(ActionExecution).where(
            ActionExecution.merchant_id == merchant.id,
            ActionExecution.customer_id == user.id,
            ActionExecution.idempotency_key == key,
        )
    )
    if previous is not None:
        if previous.request_hash != request_hash:
            raise BusinessError(
                409, "IDEMPOTENCY_CONFLICT", "This checkout key belongs to a different request."
            )
        return previous.result
    if cart.version != request.cart_version:
        raise BusinessError(409, "STALE_CART", "Your cart changed. Review it before paying.")
    rows = cart_rows(db, cart)
    if not rows:
        raise BusinessError(409, "EMPTY_CART", "Add a product before checking out.")
    inventory = {
        row.variant_id: row
        for row in db.scalars(
            select(Inventory)
            .where(
                Inventory.merchant_id == merchant.id,
                Inventory.variant_id.in_([row[1].id for row in rows]),
            )
            .order_by(Inventory.variant_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }
    for item, variant, _, _, _ in rows:
        if item.quantity > inventory[variant.id].on_hand - inventory[variant.id].reserved:
            raise BusinessError(409, "INSUFFICIENT_STOCK", "Stock changed. Review your cart.")
        if item.reviewed_price_minor != variant.price_minor:
            raise BusinessError(
                409,
                "PRICE_CHANGED",
                "A price changed. Re-add the affected product to review its price.",
            )
    total = sum(item.quantity * variant.price_minor for item, variant, _, _, _ in rows)
    operation = db.scalar(
        select(Checkout).where(
            Checkout.merchant_id == merchant.id,
            Checkout.cart_id == cart.id,
            Checkout.cart_version == cart.version,
        )
    )
    if operation is None:
        operation = Checkout(
            merchant_id=merchant.id, customer_id=user.id, cart_id=cart.id, cart_version=cart.version
        )
        db.add(operation)
        db.flush()
    result: dict[str, Any] = {
        "operation_id": operation.id,
        "status": "failed",
        "order_id": None,
        "order_ref": None,
        "total_minor": total,
        "currency": "USD",
        "policy_context": None,
        "message": "The payment did not go through. Your cart and stock are unchanged.",
    }
    if request.simulation_outcome == "failure":
        db.add(
            Payment(
                merchant_id=merchant.id,
                checkout_id=operation.id,
                order_id=None,
                status="failed",
                amount_minor=total,
                currency="USD",
            )
        )
        db.add(
            AuditEvent(
                merchant_id=merchant.id,
                actor_id=user.id,
                event="checkout.payment_failed",
                target_ref=operation.id,
            )
        )
    else:
        now = datetime.now(UTC)
        order = Order(
            merchant_id=merchant.id,
            customer_id=user.id,
            checkout_id=operation.id,
            reference=f"{merchant.slug.upper()}-{secrets.token_hex(6).upper()}",
            status="processing",
            total_minor=total,
            currency="USD",
            policy_context={
                "binding_state": "UNBOUND_DEMO",
                "policy_bundle_id": None,
                "policy_version": None,
                "policy_content_sha256": None,
                "human_review_required": True,
            },
            created_at=now,
            next_transition_at=now + timedelta(seconds=60)
            if settings.simulation_mode == "automatic"
            else None,
        )
        db.add(order)
        db.flush()
        for item, variant, product, _, _ in rows:
            db.add(
                OrderItem(
                    merchant_id=merchant.id,
                    order_id=order.id,
                    variant_id=variant.id,
                    product_name=product.name,
                    sku=variant.sku,
                    attributes=variant.attributes,
                    quantity=item.quantity,
                    unit_price_minor=variant.price_minor,
                )
            )
            inventory[variant.id].on_hand -= item.quantity
        db.add(
            Payment(
                merchant_id=merchant.id,
                checkout_id=operation.id,
                order_id=order.id,
                status="captured",
                amount_minor=total,
                currency="USD",
            )
        )
        db.add_all(
            [
                FulfilmentEvent(
                    merchant_id=merchant.id,
                    order_id=order.id,
                    from_state=None,
                    to_state="placed",
                    occurred_at=now,
                ),
                FulfilmentEvent(
                    merchant_id=merchant.id,
                    order_id=order.id,
                    from_state="placed",
                    to_state="processing",
                    occurred_at=now,
                ),
            ]
        )
        db.execute(
            delete(CartItem).where(CartItem.cart_id == cart.id, CartItem.merchant_id == merchant.id)
        )
        cart.version += 1
        db.add(
            AuditEvent(
                merchant_id=merchant.id,
                actor_id=user.id,
                event="checkout.succeeded",
                target_ref=order.id,
            )
        )
        result.update(
            status="succeeded",
            order_id=order.id,
            order_ref=order.reference,
            policy_context=order.policy_context,
            message="Your payment was successful. Your order is confirmed.",
        )
    db.add(
        ActionExecution(
            merchant_id=merchant.id,
            customer_id=user.id,
            idempotency_key=key,
            request_hash=request_hash,
            result=result,
        )
    )
    db.flush()
    return result
