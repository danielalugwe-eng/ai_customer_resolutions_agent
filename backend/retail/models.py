from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Identified:
    id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4())
    )


class Merchant(Identified, Base):
    __tablename__ = "merchants"
    slug: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(100))


class SourceRecord(Base):
    __tablename__ = "source_records"
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    table_name: Mapped[str] = mapped_column(String(80))
    source_hash: Mapped[str] = mapped_column(String(64))
    record: Mapped[dict[str, Any]] = mapped_column(JSONB)


class Product(Identified, Base):
    __tablename__ = "products"
    __table_args__ = (UniqueConstraint("merchant_id", "id"),)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    category: Mapped[str] = mapped_column(String(50))
    description: Mapped[str] = mapped_column(Text, default="")


class ProductImage(Base):
    __tablename__ = "product_images"
    __table_args__ = (
        UniqueConstraint("merchant_id", "product_id", "subject_id"),
        UniqueConstraint("product_id"),
        UniqueConstraint("filename"),
        ForeignKeyConstraint(
            ["merchant_id", "product_id"], ["products.merchant_id", "products.id"]
        ),
        CheckConstraint(
            "NOT eligible OR (visual_status = 'approved' AND rights_status = 'verified' AND sha256 IS NOT NULL)"
        ),
    )
    subject_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    merchant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    product_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    filename: Mapped[str] = mapped_column(String(200))
    alt_text: Mapped[str] = mapped_column(String(200))
    visual_status: Mapped[str] = mapped_column(String(30), default="pending")
    rights_status: Mapped[str] = mapped_column(String(30), default="pending")
    sha256: Mapped[str | None] = mapped_column(String(64))
    eligible: Mapped[bool] = mapped_column(Boolean, default=False)


class Variant(Identified, Base):
    __tablename__ = "product_variants"
    __table_args__ = (
        UniqueConstraint("merchant_id", "id"),
        UniqueConstraint("merchant_id", "sku"),
        ForeignKeyConstraint(
            ["merchant_id", "product_id", "image_subject_id"],
            [
                "product_images.merchant_id",
                "product_images.product_id",
                "product_images.subject_id",
            ],
        ),
        CheckConstraint("price_minor >= 0"),
        CheckConstraint("currency = 'USD'"),
    )
    merchant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    product_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    image_subject_id: Mapped[str] = mapped_column(String(80))
    sku: Mapped[str] = mapped_column(String(100))
    attributes: Mapped[dict[str, Any]] = mapped_column(JSONB)
    price_minor: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3))


class Inventory(Identified, Base):
    __tablename__ = "inventory"
    __table_args__ = (
        UniqueConstraint("merchant_id", "variant_id"),
        ForeignKeyConstraint(
            ["merchant_id", "variant_id"], ["product_variants.merchant_id", "product_variants.id"]
        ),
        CheckConstraint("on_hand >= 0 AND reserved >= 0 AND reserved <= on_hand"),
    )
    merchant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    variant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    on_hand: Mapped[int] = mapped_column(Integer)
    reserved: Mapped[int] = mapped_column(Integer, default=0)


class User(Identified, Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("merchant_id", "id"),
        UniqueConstraint("merchant_id", "email"),
        CheckConstraint("kind IN ('customer', 'staff', 'demo')"),
    )
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id"), index=True)
    email: Mapped[str] = mapped_column(String(254))
    display_name: Mapped[str] = mapped_column(String(80))
    password_hash: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(12), default="customer")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    senior: Mapped[bool] = mapped_column(Boolean, server_default=false())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SessionRecord(Identified, Base):
    __tablename__ = "sessions"
    __table_args__ = (
        ForeignKeyConstraint(["merchant_id", "user_id"], ["users.merchant_id", "users.id"]),
        CheckConstraint("audience IN ('customer', 'staff', 'demo')"),
    )
    merchant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    user_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_hash: Mapped[str] = mapped_column(String(64))
    audience: Mapped[str] = mapped_column(String(12))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Cart(Identified, Base):
    __tablename__ = "carts"
    __table_args__ = (
        UniqueConstraint("merchant_id", "id"),
        UniqueConstraint("merchant_id", "customer_id"),
        ForeignKeyConstraint(["merchant_id", "customer_id"], ["users.merchant_id", "users.id"]),
        CheckConstraint("version >= 1"),
    )
    merchant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    customer_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    version: Mapped[int] = mapped_column(Integer, default=1)


class CartItem(Identified, Base):
    __tablename__ = "cart_items"
    __table_args__ = (
        UniqueConstraint("cart_id", "variant_id"),
        ForeignKeyConstraint(["merchant_id", "cart_id"], ["carts.merchant_id", "carts.id"]),
        ForeignKeyConstraint(
            ["merchant_id", "variant_id"], ["product_variants.merchant_id", "product_variants.id"]
        ),
        CheckConstraint("quantity > 0", name="positive_cart_quantity"),
        CheckConstraint("reviewed_price_minor >= 0"),
    )
    merchant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    cart_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    variant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    quantity: Mapped[int] = mapped_column(Integer)
    reviewed_price_minor: Mapped[int] = mapped_column(Integer)


class Checkout(Identified, Base):
    __tablename__ = "checkouts"
    __table_args__ = (
        UniqueConstraint("merchant_id", "id"),
        UniqueConstraint("cart_id", "cart_version"),
        ForeignKeyConstraint(["merchant_id", "cart_id"], ["carts.merchant_id", "carts.id"]),
        ForeignKeyConstraint(["merchant_id", "customer_id"], ["users.merchant_id", "users.id"]),
    )
    merchant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    customer_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    cart_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    cart_version: Mapped[int] = mapped_column(Integer)


class Order(Identified, Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("merchant_id", "id"),
        UniqueConstraint("reference"),
        UniqueConstraint("checkout_id"),
        ForeignKeyConstraint(["merchant_id", "customer_id"], ["users.merchant_id", "users.id"]),
        ForeignKeyConstraint(
            ["merchant_id", "checkout_id"], ["checkouts.merchant_id", "checkouts.id"]
        ),
        CheckConstraint("status IN ('processing','shipped','delivered')"),
        CheckConstraint("total_minor >= 0"),
        CheckConstraint(
            "policy_context IS NULL OR policy_context = "
            "jsonb_build_object('binding_state', 'UNBOUND_DEMO', "
            "'policy_bundle_id', NULL, 'policy_version', NULL, "
            "'policy_content_sha256', NULL, 'human_review_required', true)",
            name="valid_order_policy_context",
        ),
    )
    merchant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    customer_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    checkout_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    reference: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="processing")
    total_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    policy_context: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    next_transition_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OrderItem(Identified, Base):
    __tablename__ = "order_items"
    __table_args__ = (
        ForeignKeyConstraint(["merchant_id", "order_id"], ["orders.merchant_id", "orders.id"]),
        ForeignKeyConstraint(
            ["merchant_id", "variant_id"], ["product_variants.merchant_id", "product_variants.id"]
        ),
        UniqueConstraint("merchant_id", "order_id", "id"),
        CheckConstraint("quantity > 0 AND unit_price_minor >= 0"),
        CheckConstraint(
            "(returned_at IS NULL OR cancelled_at IS NULL)"
            " AND ((returned_at IS NULL) = (return_reason IS NULL))",
            name="order_items_return_states_check",
        ),
    )
    merchant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    order_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    variant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    product_name: Mapped[str] = mapped_column(String(160))
    sku: Mapped[str] = mapped_column(String(100))
    attributes: Mapped[dict[str, Any]] = mapped_column(JSONB)
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price_minor: Mapped[int] = mapped_column(Integer)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    returned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    return_reason: Mapped[str | None] = mapped_column(String(300), default=None)


class Payment(Identified, Base):
    __tablename__ = "payments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["merchant_id", "checkout_id"], ["checkouts.merchant_id", "checkouts.id"]
        ),
        ForeignKeyConstraint(["merchant_id", "order_id"], ["orders.merchant_id", "orders.id"]),
        CheckConstraint("status IN ('captured','failed')"),
        CheckConstraint("provider = 'simulation'"),
        CheckConstraint("amount_minor >= 0"),
        CheckConstraint(
            "(status = 'captured' AND order_id IS NOT NULL) OR (status = 'failed' AND order_id IS NULL)"
        ),
    )
    merchant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    checkout_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    order_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False), unique=True)
    provider: Mapped[str] = mapped_column(String(20), default="simulation")
    status: Mapped[str] = mapped_column(String(20))
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))


class ActionExecution(Identified, Base):
    __tablename__ = "action_executions"
    __table_args__ = (
        UniqueConstraint("merchant_id", "customer_id", "idempotency_key"),
        ForeignKeyConstraint(["merchant_id", "customer_id"], ["users.merchant_id", "users.id"]),
    )
    merchant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    customer_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    idempotency_key: Mapped[str] = mapped_column(String(100))
    request_hash: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict[str, Any]] = mapped_column(JSONB)


class FulfilmentEvent(Identified, Base):
    __tablename__ = "fulfilment_events"
    __table_args__ = (
        ForeignKeyConstraint(["merchant_id", "order_id"], ["orders.merchant_id", "orders.id"]),
        UniqueConstraint("order_id", "to_state"),
        CheckConstraint(
            "(from_state IS NULL AND to_state = 'placed') OR (from_state IS NOT NULL AND ((from_state = 'placed' AND to_state = 'processing') OR (from_state = 'processing' AND to_state = 'shipped') OR (from_state = 'shipped' AND to_state = 'delivered')))",
            name="valid_fulfilment_transition",
        ),
    )
    merchant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    order_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    from_state: Mapped[str | None] = mapped_column(String(20))
    to_state: Mapped[str] = mapped_column(String(20))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AuditEvent(Identified, Base):
    __tablename__ = "audit_events"
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id"), index=True)
    actor_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    event: Mapped[str] = mapped_column(String(80))
    target_ref: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SimulationEvent(Identified, Base):
    __tablename__ = "simulation_events"
    __table_args__ = (
        UniqueConstraint("merchant_id", "stable_key"),
        ForeignKeyConstraint(["merchant_id", "order_id"], ["orders.merchant_id", "orders.id"]),
    )
    merchant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    order_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    stable_key: Mapped[str] = mapped_column(String(100))
    to_state: Mapped[str] = mapped_column(String(20))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AuthLimit(Base):
    __tablename__ = "auth_limits"
    key_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id"), index=True)
    bucket: Mapped[int] = mapped_column(Integer)
    attempts: Mapped[int] = mapped_column(Integer)


class RefundRequest(Identified, Base):
    """One refund, from request to payment. The database keeps the people in it apart."""

    __tablename__ = "refund_requests"
    __table_args__ = (
        UniqueConstraint("merchant_id", "id"),
        UniqueConstraint("merchant_id", "request_id"),
        ForeignKeyConstraint(["merchant_id", "order_id"], ["orders.merchant_id", "orders.id"]),
        ForeignKeyConstraint(
            ["merchant_id", "order_id", "order_item_id"],
            ["order_items.merchant_id", "order_items.order_id", "order_items.id"],
            name="refund_requests_order_item_fkey",
        ),
        Index(
            "refund_requests_one_per_item",
            "merchant_id",
            "order_item_id",
            unique=True,
            postgresql_where=text("state <> 'rejected'"),
            sqlite_where=text("state <> 'rejected'"),
        ),
        ForeignKeyConstraint(["merchant_id", "created_by"], ["users.merchant_id", "users.id"]),
        ForeignKeyConstraint(["merchant_id", "checked_by"], ["users.merchant_id", "users.id"]),
        ForeignKeyConstraint(["merchant_id", "paid_by"], ["users.merchant_id", "users.id"]),
        CheckConstraint("amount_minor > 0"),
        CheckConstraint("currency = 'USD'"),
        CheckConstraint("cause IN ('change_of_mind','shop_mistake')"),
        CheckConstraint("length(reason) BETWEEN 10 AND 300"),
        CheckConstraint("length(check_note) BETWEEN 10 AND 300"),
        CheckConstraint("state IN ('requested','checked_yes','paid','rejected')"),
        CheckConstraint(
            "(checked_by IS NULL) = (state = 'requested')", name="checked_after_request"
        ),
        CheckConstraint(
            "(checked_by IS NULL) = (checked_at IS NULL)"
            " AND (checked_by IS NULL) = (check_note IS NULL)",
            name="check_is_complete",
        ),
        CheckConstraint("created_by <> checked_by", name="creator_cannot_check"),
        CheckConstraint("paid_by <> checked_by", name="checker_cannot_pay"),
        CheckConstraint("paid_by <> created_by", name="creator_cannot_pay"),
        CheckConstraint(
            "(paid_by IS NOT NULL) = (state = 'paid') AND (paid_by IS NULL) = (paid_at IS NULL)",
            name="paid_is_complete",
        ),
    )
    merchant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    order_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    order_item_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False), default=None)
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    request_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    cause: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(300))
    state: Mapped[str] = mapped_column(String(12), default="requested")
    created_by: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    checked_by: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    check_note: Mapped[str | None] = mapped_column(String(300))
    paid_by: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RefundPayment(Identified, Base):
    """The simulated payment of one refund. At most one row per refund, and per key in a shop."""

    __tablename__ = "refund_payments"
    __table_args__ = (
        UniqueConstraint("merchant_id", "refund_id"),
        UniqueConstraint("merchant_id", "idempotency_key"),
        ForeignKeyConstraint(
            ["merchant_id", "refund_id"], ["refund_requests.merchant_id", "refund_requests.id"]
        ),
        ForeignKeyConstraint(["merchant_id", "paid_by"], ["users.merchant_id", "users.id"]),
        CheckConstraint("provider = 'simulation'"),
        CheckConstraint("status IN ('simulated')"),
        CheckConstraint("amount_minor > 0"),
        CheckConstraint("currency = 'USD'"),
        CheckConstraint("length(idempotency_key) BETWEEN 1 AND 100"),
    )
    merchant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    refund_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    paid_by: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    idempotency_key: Mapped[str] = mapped_column(String(100))
    provider: Mapped[str] = mapped_column(String(20), default="simulation")
    status: Mapped[str] = mapped_column(String(20), default="simulated")
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CustomerMessage(Identified, Base):
    """One message to a customer: the website bell and the pretend email share this row."""

    __tablename__ = "customer_messages"
    __table_args__ = (
        UniqueConstraint("merchant_id", "kind", "source_id"),
        ForeignKeyConstraint(["merchant_id", "customer_id"], ["users.merchant_id", "users.id"]),
        ForeignKeyConstraint(["merchant_id", "order_id"], ["orders.merchant_id", "orders.id"]),
        CheckConstraint(
            "kind IN ('order_shipped','order_delivered','refund_approved','refund_refused',"
            "'refund_paid','staff_reply','item_cancelled','return_approved')"
        ),
        CheckConstraint("(order_id IS NULL) = (kind = 'staff_reply')", name="order_is_named"),
    )
    merchant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    customer_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    # The order, refund or chat message it tells about: the same event cannot be told twice.
    source_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    order_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    subject: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
