"""A customer cancels one item from a processing order, after seeing the rules and confirming.

Rules (recommended choices, 2026-12-25):
- The order must belong to the customer and must still be "processing" (not shipped).
- The item must not be cancelled already.
- At least one other item must remain on the order. Cancelling the last item is a whole-order
  matter and is not done here.
- The shop must have an approved "cancellation" policy in force now.
- The customer must confirm. The first call shows the rules; the second call cancels.

A cancel puts the item's stock back, writes an audit event and tells the customer. The refund is
not paid here: the shop team opens it in the staff refund flow, where a Manager must say yes.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from retail import messages, refund_flow
from retail.errors import BusinessError
from retail.models import AuditEvent, Inventory, Order, OrderItem, User
from retail.support_models import PolicyVersion

POLICY_KEY = "cancellation"
ALREADY_REFUNDED = "Money for this order is already being refunded. Ask the shop team."


def policy_in_force(
    db: Session, merchant_id: str, now: datetime, policy_key: str = POLICY_KEY
) -> PolicyVersion | None:
    return db.scalar(
        select(PolicyVersion)
        .where(
            PolicyVersion.merchant_id == merchant_id,
            PolicyVersion.policy_key == policy_key,
            PolicyVersion.status == "approved",
            PolicyVersion.effective_from <= now,
            or_(PolicyVersion.effective_until.is_(None), PolicyVersion.effective_until > now),
        )
        .order_by(PolicyVersion.effective_from.desc())
        .limit(1)
    )


def customer_order(
    db: Session, merchant_id: str, customer: User, order_id: str, *, lock: bool
) -> Order:
    statement = select(Order).where(
        Order.merchant_id == merchant_id, Order.id == order_id, Order.customer_id == customer.id
    )
    if lock:
        statement = statement.with_for_update()
    order = db.scalar(statement)
    if order is None:
        raise BusinessError(404, "ORDER_NOT_FOUND", "That order is unavailable.")
    return order


def _reason(
    order: Order, item: OrderItem, remaining: int, policy: PolicyVersion | None, money_left: int
) -> str | None:
    if item.cancelled_at is not None:
        return "Already cancelled."
    if order.status != "processing":
        return "This order has already been sent, so one item cannot be cancelled here."
    if remaining <= 1:
        return "This is the last item on the order. Ask the shop to cancel the whole order."
    if policy is None:
        return "The shop's cancellation rules are not in force right now."
    if item.quantity * item.unit_price_minor > money_left:
        return ALREADY_REFUNDED
    return None


def view(
    db: Session, merchant_id: str, customer: User, order_id: str, now: datetime
) -> dict[str, Any]:
    order = customer_order(db, merchant_id, customer, order_id, lock=False)
    items = db.scalars(
        select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id)
    ).all()
    remaining = sum(item.cancelled_at is None for item in items)
    policy = policy_in_force(db, merchant_id, now)
    money_left = refund_flow.money_left(db, merchant_id, order.id, order.total_minor)
    rows = []
    for item in items:
        reason = _reason(order, item, remaining, policy, money_left)
        rows.append(
            {
                "id": item.id,
                "name": item.product_name,
                "quantity": item.quantity,
                "amount_minor": item.quantity * item.unit_price_minor,
                "cancelled_at": item.cancelled_at,
                "can_cancel": reason is None,
                "reason": reason,
            }
        )
    return {
        "order_reference": order.reference,
        "status": order.status,
        "policy_version": policy.version if policy else None,
        "rules": (
            "Only this item is cancelled. Its price is refunded after the shop team checks it. "
            "The rest of the order is not changed."
        ),
        "items": rows,
    }


def cancel_item(
    db: Session,
    merchant_id: str,
    customer: User,
    order_id: str,
    item_id: str,
    *,
    confirmed: bool,
    now: datetime,
) -> dict[str, Any]:
    # A customer's own request locks the account first, as every step that also locks a chat must.
    if not messages.lock_active_customer(db, merchant_id, customer.id):
        raise BusinessError(403, "ACCOUNT_UNAVAILABLE", "This account is unavailable.")
    order = customer_order(db, merchant_id, customer, order_id, lock=True)
    item = db.scalar(
        select(OrderItem)
        .where(
            OrderItem.merchant_id == merchant_id,
            OrderItem.order_id == order.id,
            OrderItem.id == item_id,
        )
        .with_for_update()
    )
    if item is None:
        raise BusinessError(404, "ITEM_NOT_FOUND", "That item is not on this order.")
    if item.cancelled_at is not None:
        return view(db, merchant_id, customer, order_id, now)
    remaining = (
        db.scalar(
            select(func.count())
            .select_from(OrderItem)
            .where(OrderItem.order_id == order.id, OrderItem.cancelled_at.is_(None))
        )
        or 0
    )
    reason = _reason(
        order,
        item,
        remaining,
        policy_in_force(db, merchant_id, now),
        refund_flow.money_left(db, merchant_id, order.id, order.total_minor),
    )
    if reason is not None:
        raise BusinessError(409, "ITEM_NOT_CANCELLABLE", reason)
    if not confirmed:
        raise BusinessError(
            422, "CONFIRMATION_REQUIRED", "Confirm the cancellation of this one item to continue."
        )
    stock = db.scalar(
        select(Inventory)
        .where(Inventory.merchant_id == merchant_id, Inventory.variant_id == item.variant_id)
        .with_for_update()
    )
    if stock is None:
        raise BusinessError(
            409, "STOCK_RECORD_MISSING", "The stock record for this item is missing."
        )
    stock.on_hand += item.quantity
    item.cancelled_at = now
    db.add(
        AuditEvent(
            merchant_id=merchant_id,
            actor_id=customer.id,
            event="order.item_cancelled",
            target_ref=item.id,
        )
    )
    db.flush()
    messages.tell_item_cancelled(db, order, item)
    return view(db, merchant_id, customer, order_id, now)
