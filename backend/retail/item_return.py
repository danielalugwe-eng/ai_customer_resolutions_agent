"""A customer asks to return one delivered item. The shop's rules approve it on the spot when they allow it.

Rules (recommended choices, 2026-12-25):
- The order must belong to the customer and be "delivered".
- The order must be within the return period counted from delivery (refund_flow.RETURN_DAYS).
- Orders placed before the rules started are too old for this instant return; the shop team decides.
- The item must not be cancelled or returned already.
- The item's price must be at most RETURN_LIMIT_MINOR. Above that, the shop team decides.
- The shop must have an approved "returns" policy in force now.
- The customer gives a reason of 10 to 300 characters and confirms.

An approved return writes the reason and an audit event, and tells the customer. It does not put
stock back: the shop team checks the item when it arrives. It does not pay anything: the refund is
opened in the staff refund flow, where a Manager must say yes.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from retail import messages, refund_flow
from retail.errors import BusinessError
from retail.item_cancellation import ALREADY_REFUNDED, customer_order, policy_in_force
from retail.models import AuditEvent, Order, OrderItem, User
from retail.support import redact_message
from retail.support_models import PolicyVersion

POLICY_KEY = "returns"
RETURN_LIMIT_MINOR = 10_000
REASON_MIN = 10
REASON_MAX = 300


def _refusal(
    order: Order,
    item: OrderItem,
    dates: dict[str, Any],
    amount_minor: int,
    policy: PolicyVersion | None,
    money_left: int,
) -> str | None:
    if item.returned_at is not None:
        return "Already returned."
    if item.cancelled_at is not None:
        return "This item was cancelled, so there is nothing to return."
    if order.status != "delivered" or dates["delivered_on"] is None:
        return "This item has not been delivered yet, so it cannot be returned here."
    if dates["older_order"]:
        return "This order is too old for an instant return. Ask the shop team."
    if dates["asked_late"]:
        return f"The {refund_flow.RETURN_DAYS} days to return this order have ended."
    if amount_minor > RETURN_LIMIT_MINOR:
        return "This item is over the limit for an instant return. Ask the shop team."
    if policy is None:
        return "The shop's return rules are not in force right now."
    if amount_minor > money_left:
        return ALREADY_REFUNDED
    return None


def _dates(db: Session, merchant_id: str, order: Order, now: datetime) -> dict[str, Any]:
    return refund_flow.return_dates(
        order.created_at, refund_flow.order_delivered_at(db, merchant_id, order.id), now
    )


def view(
    db: Session, merchant_id: str, customer: User, order_id: str, now: datetime
) -> dict[str, Any]:
    order = customer_order(db, merchant_id, customer, order_id, lock=False)
    dates = _dates(db, merchant_id, order, now)
    policy = policy_in_force(db, merchant_id, now, POLICY_KEY)
    money_left = refund_flow.money_left(db, merchant_id, order.id, order.total_minor)
    items = db.scalars(
        select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id)
    ).all()
    rows = []
    for item in items:
        amount = item.quantity * item.unit_price_minor
        reason = _refusal(order, item, dates, amount, policy, money_left)
        rows.append(
            {
                "id": item.id,
                "name": item.product_name,
                "quantity": item.quantity,
                "amount_minor": amount,
                "returned_at": item.returned_at,
                "can_return": reason is None,
                "reason": reason,
            }
        )
    last_day = dates["last_return_day"]
    return {
        "order_reference": order.reference,
        "status": order.status,
        "policy_version": policy.version if policy else None,
        "return_limit_minor": RETURN_LIMIT_MINOR,
        "last_return_day": last_day.isoformat() if last_day else None,
        "rules": (
            f"Items up to ${RETURN_LIMIT_MINOR // 100:,} can be returned here within"
            f" {refund_flow.RETURN_DAYS} days of delivery. The shop team checks the item and"
            " decides on the refund."
        ),
        "items": rows,
    }


def return_item(
    db: Session,
    merchant_id: str,
    customer: User,
    order_id: str,
    item_id: str,
    *,
    confirmed: bool,
    reason: str,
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
    if item.returned_at is not None:
        return view(db, merchant_id, customer, order_id, now)
    amount = item.quantity * item.unit_price_minor
    refusal = _refusal(
        order,
        item,
        _dates(db, merchant_id, order, now),
        amount,
        policy_in_force(db, merchant_id, now, POLICY_KEY),
        refund_flow.money_left(db, merchant_id, order.id, order.total_minor),
    )
    if refusal is not None:
        raise BusinessError(409, "ITEM_NOT_RETURNABLE", refusal)
    text = redact_message(reason)
    if not REASON_MIN <= len(text) <= REASON_MAX:
        raise BusinessError(
            422, "REASON_REQUIRED", f"Tell us why in {REASON_MIN} to {REASON_MAX} characters."
        )
    if not confirmed:
        raise BusinessError(
            422, "CONFIRMATION_REQUIRED", "Confirm the return of this one item to continue."
        )
    item.returned_at = now
    item.return_reason = text
    db.add(
        AuditEvent(
            merchant_id=merchant_id,
            actor_id=customer.id,
            event="order.item_return_approved",
            target_ref=item.id,
        )
    )
    db.flush()
    messages.tell_item_returned(db, order, item)
    return view(db, merchant_id, customer, order_id, now)
