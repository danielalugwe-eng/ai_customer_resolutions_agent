from datetime import datetime
from typing import Any

from sqlalchemy import (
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
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from retail.models import Base, Identified


class SupportConversation(Identified, Base):
    __tablename__ = "support_conversations"
    __table_args__ = (
        UniqueConstraint("merchant_id", "customer_id", "id"),
        ForeignKeyConstraint(["merchant_id", "customer_id"], ["users.merchant_id", "users.id"]),
        CheckConstraint("status IN ('open','escalated','closed')"),
    )
    merchant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    customer_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    reference: Mapped[str] = mapped_column(String(60), unique=True)
    subject: Mapped[str] = mapped_column(String(120), default="Customer support")
    status: Mapped[str] = mapped_column(String(16), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class SupportMessage(Identified, Base):
    __tablename__ = "support_messages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["merchant_id", "customer_id", "conversation_id"],
            [
                "support_conversations.merchant_id",
                "support_conversations.customer_id",
                "support_conversations.id",
            ],
        ),
        ForeignKeyConstraint(["merchant_id", "actor_id"], ["users.merchant_id", "users.id"]),
        UniqueConstraint("conversation_id", "sequence"),
        UniqueConstraint("conversation_id", "request_id", "role"),
        CheckConstraint("role IN ('customer','assistant','staff','internal_note')"),
        CheckConstraint(
            "(role IN ('customer','assistant') AND actor_id IS NULL) OR "
            "(role IN ('staff','internal_note') AND actor_id IS NOT NULL)"
        ),
        CheckConstraint("sequence > 0"),
    )
    merchant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    customer_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    conversation_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    request_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    request_hash: Mapped[str] = mapped_column(String(64))
    intent: Mapped[str] = mapped_column(String(40), default="general")
    sequence: Mapped[int] = mapped_column(Integer)
    reference: Mapped[str] = mapped_column(String(70), unique=True)
    role: Mapped[str] = mapped_column(String(20))
    actor_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    content: Mapped[str] = mapped_column(Text)
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class AgentRun(Identified, Base):
    __tablename__ = "agent_runs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["merchant_id", "customer_id", "conversation_id"],
            [
                "support_conversations.merchant_id",
                "support_conversations.customer_id",
                "support_conversations.id",
            ],
        ),
        UniqueConstraint("conversation_id", "request_id"),
    )
    merchant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    customer_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    conversation_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    request_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    trace: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class SupportEscalation(Identified, Base):
    __tablename__ = "support_escalations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["merchant_id", "customer_id", "conversation_id"],
            [
                "support_conversations.merchant_id",
                "support_conversations.customer_id",
                "support_conversations.id",
            ],
        ),
        ForeignKeyConstraint(
            ["merchant_id", "assigned_staff_id"], ["users.merchant_id", "users.id"]
        ),
        UniqueConstraint("conversation_id"),
        CheckConstraint("status = 'recorded'"),
        CheckConstraint("handling IN ('assistant','person','waiting_for_customer')"),
    )
    merchant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    customer_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    conversation_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    assigned_staff_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    reference: Mapped[str] = mapped_column(String(60), unique=True)
    reason: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(16), default="recorded")
    # Who answers the customer's next message, or that staff asked and wait for the customer.
    handling: Mapped[str] = mapped_column(String(24), server_default="assistant")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class PolicyVersion(Identified, Base):
    __tablename__ = "policy_versions"
    __table_args__ = (
        UniqueConstraint("merchant_id", "policy_key", "version"),
        CheckConstraint("status IN ('draft','approved','deprecated')"),
        CheckConstraint(
            "status != 'approved' OR (approval_reference IS NOT NULL AND length(approval_reference) > 0 AND effective_from IS NOT NULL)"
        ),
        CheckConstraint("effective_until IS NULL OR effective_until > effective_from"),
        ForeignKeyConstraint(["merchant_id", "drafted_by"], ["users.merchant_id", "users.id"]),
        ForeignKeyConstraint(["merchant_id", "approved_by"], ["users.merchant_id", "users.id"]),
        CheckConstraint(
            "approved_by IS NULL OR (drafted_by IS NOT NULL AND approved_by <> drafted_by)"
        ),
        CheckConstraint("status <> 'approved' OR drafted_by IS NULL OR approved_by IS NOT NULL"),
        Index(
            "policy_versions_one_desk_draft",
            "merchant_id",
            "policy_key",
            unique=True,
            postgresql_where=text("status = 'draft' AND drafted_by IS NOT NULL"),
            sqlite_where=text("status = 'draft' AND drafted_by IS NOT NULL"),
        ),
    )
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id"), index=True)
    policy_key: Mapped[str] = mapped_column(String(40))
    version: Mapped[str] = mapped_column(String(40))
    content: Mapped[str] = mapped_column(Text)
    content_sha256: Mapped[str] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(Text)
    approval_reference: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="draft")
    effective_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    effective_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Empty for versions that were not written at the staff desk.
    drafted_by: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    approved_by: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
