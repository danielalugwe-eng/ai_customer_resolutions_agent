"""Refund check-then-pay: a request, a Manager's yes or no, then another person's payment.

Owner rules: every refund needs one Manager's yes, with a note of the evidence. A different active
staff member pays, after the yes. The person who asked cannot check or pay it, and a checker cannot
pay it. Refunds on one order cannot add up to more than the customer paid. A yes does not expire.
After a change of mind, the refund must be asked for within 30 days of delivery, on Chicago's
calendar. The shop's own mistake has no such limit, and neither has an order placed before the rules
began: the Manager sees the dates and decides.
A refund for one item the customer cancelled or returned is tied to that item, for exactly its price
and only once. The return period was checked when the customer asked, so it is not checked again.
Money owed for such items is kept back from other refunds on the order until a Manager says no.
After a no, the item leaves the waiting list, and staff can still ask for it again.
The AI has no path into this module. Payments are simulated only.

Each step starts with one guarded UPDATE whose WHERE clause holds the rules, so the database
decides races: a row lock on PostgreSQL, or SQLite's single writer. Only when that UPDATE changes
nothing is the refusal read back, so each refusal names the rule that failed. The caller owns the
transaction and rolls back on any error.
"""

from datetime import date, datetime, timedelta
from typing import Any, Literal, NoReturn
from zoneinfo import ZoneInfo

from sqlalchemy import ScalarSelect, and_, exists, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import InstrumentedAttribute, Session, aliased
from sqlalchemy.sql.elements import ColumnElement

from retail import staff_access
from retail.errors import BusinessError
from retail.messages import tell_refund_moved
from retail.models import (
    AuditEvent,
    FulfilmentEvent,
    Merchant,
    Order,
    OrderItem,
    RefundPayment,
    RefundRequest,
    User,
)
from retail.support import redact_message

REASON_MIN_LENGTH = 10
REASON_MAX_LENGTH = 300
NOTE_MIN_LENGTH = 10
NOTE_MAX_LENGTH = 300
KEY_MAX_LENGTH = 100
CURRENCY = "USD"
PROVIDER = "simulation"
CHANGE_OF_MIND = "change_of_mind"
Cause = Literal["change_of_mind", "shop_mistake"]
SHOP_CLOCK = ZoneInfo("America/Chicago")
RULES_START = date(2026, 12, 23)
RETURN_DAYS = 30
LIST_LIMIT = 200


def _active_staff(actor_id: str, merchant_id: str, *, senior: bool = False) -> ColumnElement[bool]:
    actor = exists().where(
        User.id == actor_id,
        User.merchant_id == merchant_id,
        User.kind == "staff",
        User.active.is_(True),
    )
    return actor.where(User.senior.is_(True)) if senior else actor


def _require_active_staff(db: Session, merchant_id: str, actor_id: str) -> User:
    # A shared lock on the actor's row holds a switch-off until this transaction ends,
    # so a Manager switched off in parallel cannot still land a yes or a payment.
    actor = db.scalar(
        select(User)
        .where(User.id == actor_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    merchant = db.get(Merchant, merchant_id)
    if actor is None or merchant is None:
        raise BusinessError(403, "STAFF_ACCESS_DENIED", "This staff action is not permitted.")
    staff_access.require_staff_scope(actor, merchant)
    return actor


def _refund(db: Session, merchant_id: str, refund_id: str) -> RefundRequest:
    refund = db.scalar(
        select(RefundRequest).where(
            RefundRequest.merchant_id == merchant_id, RefundRequest.id == refund_id
        )
    )
    if refund is None:
        raise BusinessError(404, "REFUND_NOT_FOUND", "That refund is unavailable.")
    return refund


def order_delivered_at(db: Session, merchant_id: str, order_id: str) -> datetime | None:
    return db.scalar(
        select(FulfilmentEvent.occurred_at).where(
            FulfilmentEvent.merchant_id == merchant_id,
            FulfilmentEvent.order_id == order_id,
            FulfilmentEvent.to_state == "delivered",
        )
    )


def return_dates(
    ordered_at: datetime, delivered_at: datetime | None, asked_at: datetime
) -> dict[str, Any]:
    """The return period in the shop's calendar days. The last day counts until midnight."""
    delivered = delivered_at.astimezone(SHOP_CLOCK).date() if delivered_at else None
    last_day = delivered + timedelta(days=RETURN_DAYS) if delivered else None
    return {
        "older_order": ordered_at.astimezone(SHOP_CLOCK).date() < RULES_START,
        "delivered_on": delivered,
        "last_return_day": last_day,
        "asked_late": last_day is not None and asked_at.astimezone(SHOP_CLOCK).date() > last_day,
    }


def _items_without_refund(
    merchant_id: str, *, refused_count: bool
) -> tuple[ColumnElement[bool], ...]:
    """Cancelled or returned items with no refund. A refused one is a refund only if it counts."""
    refund = exists().where(
        RefundRequest.merchant_id == merchant_id, RefundRequest.order_item_id == OrderItem.id
    )
    if not refused_count:
        refund = refund.where(RefundRequest.state != "rejected")
    return (
        OrderItem.merchant_id == merchant_id,
        or_(OrderItem.cancelled_at.is_not(None), OrderItem.returned_at.is_not(None)),
        OrderItem.unit_price_minor > 0,
        ~refund,
    )


def money_left(
    db: Session, merchant_id: str, order_id: str, total_minor: int, for_item: str | None = None
) -> int:
    """What can still be refunded on an order. The caller holds the order's lock to rely on it."""
    asked = db.scalar(
        select(func.sum(RefundRequest.amount_minor)).where(
            RefundRequest.merchant_id == merchant_id,
            RefundRequest.order_id == order_id,
            RefundRequest.state != "rejected",
        )
    )
    owed = select(func.sum(OrderItem.quantity * OrderItem.unit_price_minor)).where(
        *_items_without_refund(merchant_id, refused_count=True), OrderItem.order_id == order_id
    )
    if for_item is not None:
        owed = owed.where(OrderItem.id != for_item)
    return total_minor - int(asked or 0) - int(db.scalar(owed) or 0)


def _check_item(
    db: Session, merchant_id: str, order_id: str, item_id: str, amount_minor: int, cause: Cause
) -> None:
    item = db.scalar(
        select(OrderItem).where(
            *_items_without_refund(merchant_id, refused_count=False),
            OrderItem.order_id == order_id,
            OrderItem.id == item_id,
        )
    )
    if item is None:
        raise BusinessError(
            409, "ITEM_NOT_WAITING", "This item is not waiting for a refund. Refresh the list."
        )
    if cause != CHANGE_OF_MIND or amount_minor != item.quantity * item.unit_price_minor:
        raise BusinessError(
            422, "ITEM_REFUND_MISMATCH", "The refund for this item must be exactly its price."
        )


def _request_view(refund: RefundRequest) -> dict[str, Any]:
    return {
        "refund_id": refund.id,
        "order_id": refund.order_id,
        "amount_minor": refund.amount_minor,
        "currency": refund.currency,
        "state": refund.state,
    }


def _payment_view(payment: RefundPayment) -> dict[str, Any]:
    return {
        "state": "paid",
        "refund_id": payment.refund_id,
        "payment_id": payment.id,
        "paid_by": payment.paid_by,
        "paid_at": payment.paid_at,
        "amount_minor": payment.amount_minor,
        "currency": payment.currency,
        "provider": payment.provider,
        "simulated": payment.provider == PROVIDER,
    }


def create_request(
    db: Session,
    merchant_id: str,
    creator_id: str,
    order_id: str,
    amount_minor: int,
    cause: Cause,
    reason: str,
    now: datetime,
    request_id: str,
    order_item_id: str | None = None,
) -> dict[str, Any]:
    """Ask for a refund. The same request sent again gets the first answer, not a second refund."""
    if amount_minor <= 0:
        raise BusinessError(422, "AMOUNT_NOT_POSITIVE", "The refund amount must be more than zero.")
    reason = redact_message(reason)
    if not REASON_MIN_LENGTH <= len(reason) <= REASON_MAX_LENGTH:
        raise BusinessError(422, "REASON_LENGTH", "The reason must be 10 to 300 characters.")
    _require_active_staff(db, merchant_id, creator_id)
    # Locking the order serialises requests on it, so the sums below cannot miss each other.
    order = db.execute(
        select(Order.total_minor, Order.created_at)
        .where(Order.merchant_id == merchant_id, Order.id == order_id)
        .with_for_update()
    ).one_or_none()
    if order is None:
        raise BusinessError(404, "ORDER_NOT_FOUND", "That order is unavailable.")
    earlier = db.scalar(
        select(RefundRequest).where(
            RefundRequest.merchant_id == merchant_id, RefundRequest.request_id == request_id
        )
    )
    if earlier is not None:
        first = (
            earlier.created_by,
            earlier.order_id,
            earlier.amount_minor,
            earlier.cause,
            earlier.reason,
            earlier.order_item_id,
        )
        if first == (creator_id, order_id, amount_minor, cause, reason, order_item_id):
            return _request_view(earlier)
        raise BusinessError(
            409,
            "REQUEST_CONFLICT",
            "This form already asked for a refund with other details. Look at the list below, then"
            " reload the page to ask for another.",
        )
    if order_item_id is not None:
        _check_item(db, merchant_id, order_id, order_item_id, amount_minor, cause)
    elif cause == CHANGE_OF_MIND:
        dates = return_dates(order.created_at, order_delivered_at(db, merchant_id, order_id), now)
        if not dates["older_order"] and dates["delivered_on"] is None:
            raise BusinessError(
                409,
                "ORDER_NOT_DELIVERED",
                "This order has not been delivered, so nothing can return.",
            )
        if not dates["older_order"] and dates["asked_late"]:
            raise BusinessError(
                409,
                "RETURN_PERIOD_ENDED",
                f"The {RETURN_DAYS} days to return this order after a change of mind have ended.",
            )
    # Refunds on one order are added together, so splitting one does not get past the total.
    if amount_minor > money_left(db, merchant_id, order_id, order.total_minor, order_item_id):
        raise BusinessError(
            409,
            "REFUND_EXCEEDS_ORDER",
            "Refunds on an order cannot be more than the order cost. Money for cancelled or"
            " returned items is kept for those items.",
        )
    refund = RefundRequest(
        merchant_id=merchant_id,
        order_id=order_id,
        order_item_id=order_item_id,
        amount_minor=amount_minor,
        currency=CURRENCY,
        request_id=request_id,
        cause=cause,
        reason=reason,
        state="requested",
        created_by=creator_id,
        created_at=now,
    )
    db.add(refund)
    db.flush()
    db.add(
        AuditEvent(
            merchant_id=merchant_id,
            actor_id=creator_id,
            event="refund.requested",
            target_ref=refund.id,
        )
    )
    return _request_view(refund)


def check(
    db: Session,
    merchant_id: str,
    checker_id: str,
    refund_id: str,
    approve: bool,
    note: str,
    now: datetime,
) -> dict[str, Any]:
    """A Manager's yes or no, with what they saw. A no ends the refund."""
    note = redact_message(note)
    if not NOTE_MIN_LENGTH <= len(note) <= NOTE_MAX_LENGTH:
        raise BusinessError(
            422, "EVIDENCE_LENGTH", "The note about the evidence must be 10 to 300 characters."
        )
    _require_active_staff(db, merchant_id, checker_id)
    checked = db.execute(
        update(RefundRequest)
        .where(
            RefundRequest.merchant_id == merchant_id,
            RefundRequest.id == refund_id,
            RefundRequest.state == "requested",
            RefundRequest.created_by != checker_id,
            _active_staff(checker_id, merchant_id, senior=True),
        )
        .values(
            state="checked_yes" if approve else "rejected",
            checked_by=checker_id,
            checked_at=now,
            check_note=note,
        )
        .returning(RefundRequest.id)
    ).all()
    if not checked:
        _explain_check_refusal(db, merchant_id, checker_id, refund_id)
    db.add(
        AuditEvent(
            merchant_id=merchant_id,
            actor_id=checker_id,
            event="refund.checked" if approve else "refund.rejected",
            target_ref=refund_id,
        )
    )
    refund = _refund(db, merchant_id, refund_id)
    tell_refund_moved(db, refund)
    return _request_view(refund)


def _explain_check_refusal(
    db: Session, merchant_id: str, checker_id: str, refund_id: str
) -> NoReturn:
    actor = _require_active_staff(db, merchant_id, checker_id)
    refund = _refund(db, merchant_id, refund_id)
    if refund.state != "requested":
        raise BusinessError(409, "NOT_REQUESTED", "This refund is no longer waiting for a check.")
    if refund.created_by == checker_id:
        raise BusinessError(
            403, "CREATOR_CANNOT_CHECK", "The person who asked for a refund cannot check it."
        )
    if not actor.senior:
        raise BusinessError(403, "MANAGER_REQUIRED", "Only a Manager can check a refund.")
    raise BusinessError(409, "REFUND_CHANGED", "The refund changed. Refresh and try again.")


def pay(
    db: Session,
    merchant_id: str,
    payer_id: str,
    refund_id: str,
    idempotency_key: str,
    now: datetime,
) -> dict[str, Any]:
    if not 1 <= len(idempotency_key) <= KEY_MAX_LENGTH:
        raise BusinessError(422, "IDEMPOTENCY_KEY_INVALID", "The payment key is not valid.")
    _require_active_staff(db, merchant_id, payer_id)
    paid = db.execute(
        update(RefundRequest)
        .where(
            RefundRequest.merchant_id == merchant_id,
            RefundRequest.id == refund_id,
            RefundRequest.state == "checked_yes",
            RefundRequest.created_by != payer_id,
            RefundRequest.checked_by != payer_id,
            _active_staff(payer_id, merchant_id),
        )
        .values(state="paid", paid_by=payer_id, paid_at=now)
        .returning(RefundRequest.id)
    ).all()
    if not paid:
        return _explain_pay_refusal(db, merchant_id, payer_id, refund_id, idempotency_key)
    refund = _refund(db, merchant_id, refund_id)
    payment = RefundPayment(
        merchant_id=merchant_id,
        refund_id=refund_id,
        paid_by=payer_id,
        idempotency_key=idempotency_key,
        provider=PROVIDER,
        status="simulated",
        amount_minor=refund.amount_minor,
        currency=refund.currency,
        paid_at=now,
    )
    db.add(payment)
    try:
        db.flush()
    except IntegrityError as error:
        # Only a repeated payment key means "already used"; any other constraint failure is a bug.
        if "idempotency_key" not in str(error.orig):
            raise
        raise BusinessError(
            409, "IDEMPOTENCY_KEY_REUSED", "That payment key was already used for another refund."
        ) from error
    db.add(
        AuditEvent(
            merchant_id=merchant_id,
            actor_id=payer_id,
            event="refund.paid",
            target_ref=refund_id,
        )
    )
    tell_refund_moved(db, refund)
    return _payment_view(payment)


def _explain_pay_refusal(
    db: Session, merchant_id: str, payer_id: str, refund_id: str, idempotency_key: str
) -> dict[str, Any]:
    """Nothing was paid by this call. The payer repeating their own key gets the first answer."""
    earlier = db.scalar(
        select(RefundPayment).where(
            RefundPayment.merchant_id == merchant_id,
            RefundPayment.idempotency_key == idempotency_key,
        )
    )
    if earlier is not None:
        if earlier.refund_id != refund_id:
            raise BusinessError(
                409,
                "IDEMPOTENCY_KEY_REUSED",
                "That payment key was already used for another refund.",
            )
        if earlier.paid_by == payer_id:
            return _payment_view(earlier)
    refund = _refund(db, merchant_id, refund_id)
    if refund.state == "paid":
        raise BusinessError(409, "ALREADY_PAID", "This refund has already been paid.")
    if refund.state != "checked_yes":
        raise BusinessError(
            409, "NOT_CHECKED", "A Manager must say yes before this refund can be paid."
        )
    if refund.created_by == payer_id:
        raise BusinessError(
            403, "CREATOR_CANNOT_PAY", "The person who asked for a refund cannot pay it."
        )
    if refund.checked_by == payer_id:
        raise BusinessError(
            403, "CHECKER_CANNOT_PAY", "The person who checked this refund cannot pay it."
        )
    raise BusinessError(409, "REFUND_CHANGED", "The refund changed. Refresh and try again.")


def order_id_for(db: Session, merchant_id: str, reference: str) -> str:
    order_id = db.scalar(
        select(Order.id).where(Order.merchant_id == merchant_id, Order.reference == reference)
    )
    if order_id is None:
        raise BusinessError(404, "ORDER_NOT_FOUND", "No order in this shop has that reference.")
    return order_id


def _refunds_on_order(merchant_id: str, order_id: InstrumentedAttribute[str]) -> ScalarSelect[int]:
    """The sum of an order's refunds that nobody refused. Staff compare it before they decide."""
    refund = aliased(RefundRequest)
    return (
        select(func.coalesce(func.sum(refund.amount_minor), 0))
        .where(
            refund.merchant_id == merchant_id,
            refund.order_id == order_id,
            refund.state != "rejected",
        )
        .scalar_subquery()
    )


def waiting_items(db: Session, merchant_id: str) -> tuple[bool, list[dict[str, Any]]]:
    """Cancelled or returned items that nobody asked a refund for, oldest first, and if more wait."""
    since = func.coalesce(OrderItem.cancelled_at, OrderItem.returned_at)
    # A refund for the same trouble may exist without naming the item, so staff are shown the sum.
    rows = db.execute(
        select(OrderItem, Order.reference, _refunds_on_order(merchant_id, OrderItem.order_id))
        .join(
            Order, (Order.id == OrderItem.order_id) & (Order.merchant_id == OrderItem.merchant_id)
        )
        .where(*_items_without_refund(merchant_id, refused_count=True))
        .order_by(since, OrderItem.id)
        .limit(LIST_LIMIT + 1)
    ).all()
    return len(rows) > LIST_LIMIT, [
        {
            "order_item_id": item.id,
            "order_reference": reference,
            "product_name": item.product_name,
            "quantity": item.quantity,
            "amount_minor": item.quantity * item.unit_price_minor,
            "kind": "cancelled" if item.cancelled_at else "returned",
            "since": item.cancelled_at or item.returned_at,
            "return_reason": item.return_reason,
            "other_refunds_minor": int(other),
        }
        for item, reference, other in rows[:LIST_LIMIT]
    ]


def list_refunds(db: Session, merchant_id: str, viewer: User) -> dict[str, Any]:
    """Unfinished refunds first, then refused ones to ask again, with what this person may do."""
    creator, checker, payer = aliased(User), aliased(User), aliased(User)
    later = aliased(RefundRequest)
    asked_again = exists().where(
        later.merchant_id == RefundRequest.merchant_id,
        later.order_item_id == RefundRequest.order_item_id,
        later.id != RefundRequest.id,
        or_(later.state != "rejected", later.created_at > RefundRequest.created_at),
    )
    can_ask_again = and_(
        RefundRequest.state == "rejected", RefundRequest.order_item_id.is_not(None), ~asked_again
    )
    more_waiting, waiting = waiting_items(db, merchant_id)
    delivery = (
        select(FulfilmentEvent.occurred_at)
        .where(
            FulfilmentEvent.merchant_id == RefundRequest.merchant_id,
            FulfilmentEvent.order_id == RefundRequest.order_id,
            FulfilmentEvent.to_state == "delivered",
        )
        .scalar_subquery()
    )
    rows = db.execute(
        select(
            RefundRequest,
            Order.reference,
            Order.total_minor,
            Order.created_at,
            delivery,
            creator.display_name,
            checker.display_name,
            payer.display_name,
            OrderItem.product_name,
            can_ask_again,
            _refunds_on_order(merchant_id, RefundRequest.order_id),
        )
        .join(Order, Order.id == RefundRequest.order_id)
        .join(creator, creator.id == RefundRequest.created_by)
        .outerjoin(checker, checker.id == RefundRequest.checked_by)
        .outerjoin(payer, payer.id == RefundRequest.paid_by)
        .outerjoin(OrderItem, OrderItem.id == RefundRequest.order_item_id)
        .where(RefundRequest.merchant_id == merchant_id)
        .order_by(
            RefundRequest.state.in_(["requested", "checked_yes"]).desc(),
            can_ask_again.desc(),
            RefundRequest.created_at.desc(),
            RefundRequest.id,
        )
        .limit(LIST_LIMIT + 1)
    ).all()
    return {
        "is_manager": viewer.senior,
        "has_more": len(rows) > LIST_LIMIT,
        "waiting_items": waiting,
        "waiting_has_more": more_waiting,
        "refunds": [
            {
                **_request_view(refund),
                "order_reference": reference,
                "order_total_minor": total,
                "cause": refund.cause,
                "reason": refund.reason,
                "requested_by": asked_by,
                "requested_at": refund.created_at,
                "checked_by": checked_by,
                "check_note": refund.check_note,
                "paid_by": paid_by,
                "paid_at": refund.paid_at,
                **return_dates(ordered_at, delivered_at, refund.created_at),
                # The customer's own cancel or return was in time, whenever staff got to it.
                **({"asked_late": False} if refund.order_item_id else {}),
                "item_name": item_name,
                "order_item_id": refund.order_item_id,
                "can_ask_again": askable,
                "other_refunds_minor": int(on_order)
                - (0 if refund.state == "rejected" else refund.amount_minor),
                "can_check": refund.state == "requested"
                and viewer.senior
                and refund.created_by != viewer.id,
                "can_pay": refund.state == "checked_yes"
                and viewer.id not in {refund.created_by, refund.checked_by},
            }
            for (
                refund,
                reference,
                total,
                ordered_at,
                delivered_at,
                asked_by,
                checked_by,
                paid_by,
                item_name,
                askable,
                on_order,
            ) in rows[:LIST_LIMIT]
        ],
    }
