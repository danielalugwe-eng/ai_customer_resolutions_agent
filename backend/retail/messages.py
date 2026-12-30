"""Messages from the shop to its customer: the website bell and the pretend email.

One row is both. No email leaves the program: the staff list only shows what would have been sent.
A row is written in the transaction of the event it tells about, so neither exists without the
other. The texts name a reference and an amount. They never repeat a chat or a staff note, because
an email is read outside the shop's sign-in.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from retail.models import CustomerMessage, Merchant, Order, OrderItem, RefundRequest, User

PAGE_LIMIT = 50
OUTBOX_LIMIT = 200
KEEP_DAYS = 90


def lock_active_customer(db: Session, merchant_id: str, customer_id: str) -> bool:
    """Hold off an account deletion until this transaction ends. False when it came first.

    A customer's own request locks the account before anything else. A step that also locks a chat
    must therefore call this first, or the two could block each other.
    """
    return bool(
        db.scalar(
            select(User.active)
            .where(User.id == customer_id, User.merchant_id == merchant_id)
            .with_for_update(read=True)
        )
    )


def _tell(
    db: Session,
    merchant_id: str,
    customer_id: str,
    kind: str,
    source_id: str,
    subject: str,
    body: str,
    order_id: str | None = None,
) -> None:
    if not lock_active_customer(db, merchant_id, customer_id):
        return
    db.add(
        CustomerMessage(
            merchant_id=merchant_id,
            customer_id=customer_id,
            kind=kind,
            source_id=source_id,
            order_id=order_id,
            subject=subject,
            body=body,
            created_at=datetime.now(UTC),
        )
    )
    db.flush()


def tell_order_moved(db: Session, order: Order) -> None:
    text = {
        "shipped": ("is on its way", "has left the shop and is on its way to you."),
        "delivered": ("was delivered", "was delivered."),
    }[order.status]
    _tell(
        db,
        order.merchant_id,
        order.customer_id,
        f"order_{order.status}",
        order.id,
        f"Your order {text[0]}",
        f"Order {order.reference} {text[1]} Delivery is simulated in this shop.",
        order.id,
    )


def tell_item_cancelled(db: Session, order: Order, item: OrderItem) -> None:
    total = item.quantity * item.unit_price_minor
    amount = f"${total // 100:,}.{total % 100:02d}"
    _tell(
        db,
        order.merchant_id,
        order.customer_id,
        "item_cancelled",
        item.id,
        "An item was cancelled",
        f"We cancelled {item.product_name} from order {order.reference}. The shop team checks"
        f" the refund of its price, {amount}, and sends you a message with the decision.",
        order_id=order.id,
    )


def tell_item_returned(db: Session, order: Order, item: OrderItem) -> None:
    total = item.quantity * item.unit_price_minor
    amount = f"${total // 100:,}.{total % 100:02d}"
    _tell(
        db,
        order.merchant_id,
        order.customer_id,
        "return_approved",
        item.id,
        "Your return was approved",
        f"We approved the return of {item.product_name} from order {order.reference}. The shop"
        f" team checks the item and the refund of its price, {amount}, and sends you a message with"
        " the decision.",
        order_id=order.id,
    )


def tell_refund_moved(db: Session, refund: RefundRequest) -> None:
    order = db.get_one(Order, refund.order_id)
    amount = f"${refund.amount_minor // 100:,}.{refund.amount_minor % 100:02d}"
    kind, subject, body = {
        "checked_yes": (
            "refund_approved",
            "Your refund was approved",
            f"The shop approved a refund of {amount} for order {order.reference}."
            " You get another message when it is paid.",
        ),
        "rejected": (
            "refund_refused",
            "Your refund was not approved",
            f"The shop did not approve a refund of {amount} for order {order.reference}."
            " You can ask about it in Support.",
        ),
        "paid": (
            "refund_paid",
            "Your refund was paid",
            f"The shop paid a refund of {amount} for order {order.reference}."
            " This is a simulation: no real money moved.",
        ),
    }[refund.state]
    _tell(
        db, order.merchant_id, order.customer_id, kind, refund.id, subject, body, order_id=order.id
    )


def tell_staff_replied(
    db: Session,
    merchant_id: str,
    customer_id: str,
    message_id: str,
    chat_reference: str,
    *,
    asks: bool,
) -> None:
    subject, news = (
        ("The shop team has a question for you", "a question for you")
        if asks
        else ("A person answered your question", "a new answer")
    )
    _tell(
        db,
        merchant_id,
        customer_id,
        "staff_reply",
        message_id,
        subject,
        f"There is {news} in your support chat {chat_reference}. Sign in to read it.",
    )


def unread(db: Session, customer: User) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(CustomerMessage)
            .where(
                CustomerMessage.merchant_id == customer.merchant_id,
                CustomerMessage.customer_id == customer.id,
                CustomerMessage.read_at.is_(None),
            )
        )
        or 0
    )


def list_for_customer(db: Session, customer: User) -> dict[str, Any]:
    rows = db.scalars(
        select(CustomerMessage)
        .where(
            CustomerMessage.merchant_id == customer.merchant_id,
            CustomerMessage.customer_id == customer.id,
        )
        # Unread first, so a long backlog is worked through instead of hiding the older messages.
        .order_by(
            CustomerMessage.read_at.is_(None).desc(),
            CustomerMessage.created_at.desc(),
            CustomerMessage.id,
        )
        .limit(PAGE_LIMIT + 1)
    ).all()
    return {
        "has_more": len(rows) > PAGE_LIMIT,
        "messages": [
            {
                "id": row.id,
                "kind": row.kind,
                "subject": row.subject,
                "body": row.body,
                "order_id": row.order_id,
                "created_at": row.created_at,
                "read": row.read_at is not None,
            }
            for row in rows[:PAGE_LIMIT]
        ],
    }


def mark_read(db: Session, customer: User, identifiers: list[str]) -> int:
    """Only the named ones, so a message that arrived meanwhile stays new. Returns what is left."""
    db.execute(
        update(CustomerMessage)
        .where(
            CustomerMessage.merchant_id == customer.merchant_id,
            CustomerMessage.customer_id == customer.id,
            CustomerMessage.id.in_(identifiers),
            CustomerMessage.read_at.is_(None),
        )
        .values(read_at=datetime.now(UTC))
    )
    return unread(db, customer)


def _masked(email: str) -> str:
    name, _, domain = email.partition("@")
    return f"{name[0]}***@{domain}"


def outbox(db: Session, merchant: Merchant) -> dict[str, Any]:
    """The pretend emails of one shop, newest first. Staff see a masked address."""
    rows = db.execute(
        select(CustomerMessage, User.display_name, User.email)
        .join(
            User,
            (User.id == CustomerMessage.customer_id)
            & (User.merchant_id == CustomerMessage.merchant_id),
        )
        .where(CustomerMessage.merchant_id == merchant.id)
        .order_by(CustomerMessage.created_at.desc(), CustomerMessage.id)
        .limit(OUTBOX_LIMIT + 1)
    ).all()
    return {
        "simulated": True,
        "has_more": len(rows) > OUTBOX_LIMIT,
        "emails": [
            {
                "id": message.id,
                "to_name": name,
                "to_address": _masked(email),
                "from_name": merchant.name,
                "subject": message.subject,
                "body": message.body,
                "created_at": message.created_at,
            }
            for message, name, email in rows[:OUTBOX_LIMIT]
        ],
    }


def erase(db: Session, customer: User) -> None:
    db.execute(
        delete(CustomerMessage).where(
            CustomerMessage.merchant_id == customer.merchant_id,
            CustomerMessage.customer_id == customer.id,
        )
    )


def clean_up(db: Session, merchant_id: str, clock: datetime) -> int:
    # A row that its customer is using right now waits for the next clean-up.
    old = (
        select(CustomerMessage.id)
        .where(
            CustomerMessage.merchant_id == merchant_id,
            CustomerMessage.created_at < clock - timedelta(days=KEEP_DAYS),
        )
        .with_for_update(skip_locked=True)
    )
    removed = db.scalars(
        delete(CustomerMessage)
        .where(CustomerMessage.merchant_id == merchant_id, CustomerMessage.id.in_(old))
        .returning(CustomerMessage.id)
    ).all()
    return len(removed)
