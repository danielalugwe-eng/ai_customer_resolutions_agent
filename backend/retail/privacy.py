import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from retail import messages
from retail.auth import PASSWORDS, verify_password
from retail.errors import BusinessError
from retail.models import (
    AuditEvent,
    AuthLimit,
    Cart,
    CartItem,
    Merchant,
    Order,
    OrderItem,
    SessionRecord,
    User,
)
from retail.support import cleanup_support, erase_customer_support


def anonymize_account(db: Session, merchant: Merchant, user: User, password: str) -> None:
    if not verify_password(password, user.password_hash):
        raise BusinessError(401, "INVALID_CREDENTIALS", "Account verification failed.")
    anonymize_user(db, merchant, user)


def anonymize_user(db: Session, merchant: Merchant, user: User) -> None:
    erase_customer_support(db, merchant, user)
    messages.erase(db, user)
    # The row must keep a reason beside its return date, so the customer's words are replaced.
    db.execute(
        update(OrderItem)
        .where(
            OrderItem.merchant_id == merchant.id,
            OrderItem.return_reason.is_not(None),
            OrderItem.order_id.in_(
                select(Order.id).where(
                    Order.merchant_id == merchant.id, Order.customer_id == user.id
                )
            ),
        )
        .values(return_reason="Removed when the account was deleted.")
    )
    user.email = f"deleted-{user.id}@example.invalid"
    user.display_name = "Deleted customer"
    user.password_hash = PASSWORDS.hash(secrets.token_urlsafe(48))
    user.active = False
    db.execute(
        update(SessionRecord)
        .where(SessionRecord.merchant_id == merchant.id, SessionRecord.user_id == user.id)
        .values(revoked_at=datetime.now(UTC))
    )
    cart = db.scalar(
        select(Cart).where(Cart.merchant_id == merchant.id, Cart.customer_id == user.id)
    )
    if cart is not None:
        db.execute(
            delete(CartItem).where(CartItem.merchant_id == merchant.id, CartItem.cart_id == cart.id)
        )
        cart.version += 1
    db.add(
        AuditEvent(
            merchant_id=merchant.id,
            actor_id=user.id,
            event="account.anonymized",
            target_ref=user.id,
        )
    )


def cleanup_merchant(
    db: Session, merchant: Merchant, now: datetime | None = None
) -> dict[str, int]:
    clock = now or datetime.now(UTC)
    expired_demos = db.scalars(
        select(User)
        .where(
            User.merchant_id == merchant.id,
            User.kind == "demo",
            User.active.is_(True),
            User.created_at <= clock - timedelta(hours=24),
        )
        .order_by(User.id)
        .with_for_update()
    ).all()
    for user in expired_demos:
        anonymize_user(db, merchant, user)
    # Chats come before sign-ins, as when a customer deletes an account: two orders could block
    # each other.
    support_counts = cleanup_support(db, merchant, clock)
    sessions = db.scalars(
        delete(SessionRecord)
        .where(
            SessionRecord.merchant_id == merchant.id,
            (SessionRecord.expires_at <= clock)
            | (SessionRecord.created_at <= clock - timedelta(hours=24)),
        )
        .returning(SessionRecord.id)
    ).all()
    audits = db.scalars(
        delete(AuditEvent)
        .where(
            AuditEvent.merchant_id == merchant.id,
            AuditEvent.created_at < clock - timedelta(days=365),
        )
        .returning(AuditEvent.id)
    ).all()
    db.execute(
        delete(AuthLimit).where(
            AuthLimit.merchant_id == merchant.id,
            AuthLimit.bucket < int(clock.timestamp() // 300) - 288,
        )
    )
    return {
        **support_counts,
        "customer_messages_deleted": messages.clean_up(db, merchant.id, clock),
        "sessions_deleted": len(sessions),
        "audits_deleted": len(audits),
        "demo_accounts_anonymized": len(expired_demos),
    }
