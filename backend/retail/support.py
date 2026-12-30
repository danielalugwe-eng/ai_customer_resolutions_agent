import hashlib
import hmac
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any, Literal
from uuid import uuid4

from sqlalchemy import (
    ColumnElement,
    ScalarSelect,
    and_,
    delete,
    exists,
    func,
    or_,
    select,
    update,
)
from sqlalchemy.orm import InstrumentedAttribute, Session

from retail.agents import (
    ORDER_IDENTIFIER,
    DeterministicProvider,
    IntentProvider,
    Investigation,
    Orchestrator,
    bought_names,
    item_request,
    requests_human_review,
    unobserved,
)
from retail.errors import BusinessError
from retail.messages import lock_active_customer, tell_staff_replied
from retail.models import AuditEvent, Merchant, User
from retail.settings import Settings
from retail.staff_access import require_staff_case_access
from retail.support_models import AgentRun, SupportConversation, SupportEscalation, SupportMessage

# Who handles a chat with a review request. Outside "assistant", the assistant does not answer.
ASSISTANT, PERSON, WAITING_FOR_CUSTOMER = "assistant", "person", "waiting_for_customer"
StaffMessage = Literal["note", "reply", "question"]
EXPIRED_SUBJECT = "Expired support conversation"
# What people type between the groups of digits of a payment card.
CARD_GAP = r"[\s./_\\\u2010-\u2015-]{0,3}"
CARD_NUMBER = (
    rf"(?<!\d)\d{{4}}{CARD_GAP}(?:\d{{4}}{CARD_GAP}\d{{4}}{CARD_GAP}\d{{1,7}}"
    rf"|\d{{6}}{CARD_GAP}\d{{5}})(?!\d)"
)


def _hide_secret(match: re.Match[str]) -> str:
    # The order someone asks about is not a secret, and without it the question is lost.
    # The first word after "is" may be the secret itself, whatever it looks like.
    return " ".join(["[secret redacted]", *ORDER_IDENTIFIER.findall(match.group("rest") or "")])


def redact_message(content: str) -> str:
    # The invisible letters removed here have no use in a message and can split a word.
    value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\xad\u200b\u2060\ufeff]", "", content).strip()
    value = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[email redacted]", value)
    # Prose disclosures have no reliable value boundary; redact their remaining text.
    value = re.sub(
        r"""(?ix)\b(?:passwords?|passphrase|passcode|pwd|my\ pin(?:\ code|\ number)?
          |api[_ -]?key|secret|token)\s*
        (?: (?:is|was)\b\s*[:=]?\s*\S*(?P<rest>[\s\S]*)
          | (?:[:=]|(?<=\s)[-\u2013\u2014](?=\s))\s*(?:"[^"]*(?:"|$)|'[^']*(?:'|$)|\S+)
          | (?<=\s)(?=\S*\d)\S{4,} )""",
        _hide_secret,
        value,
    )
    value = re.sub(
        r"(?i)\b(?:pin(?: ?code| number)?|cvv2?|cvc2?|(?:security|one[- ]time|verification|login) code)"
        r"\s*(?:(?:is|was)\b|[:=-])?\s*\d{3,8}\b",
        "[secret redacted]",
        value,
    )
    value = re.sub(r"\bsk-[A-Za-z0-9_-]{12,}\b", "[key redacted]", value)
    value = re.sub(
        rf"{ORDER_IDENTIFIER.pattern}|{CARD_NUMBER}|(?<![\w-])\+?\d[\d ()-]{{10,}}\d(?![\w-])",
        lambda match: (
            match.group() if ORDER_IDENTIFIER.fullmatch(match.group()) else "[number redacted]"
        ),
        value,
        flags=re.I,
    )
    return value


def owned_conversation(
    db: Session, merchant: Merchant, user: User, identifier: str, *, lock: bool = False
) -> SupportConversation:
    query = select(SupportConversation).where(
        SupportConversation.id == identifier,
        SupportConversation.merchant_id == merchant.id,
        SupportConversation.customer_id == user.id,
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    row = db.scalar(query)
    if row is None:
        raise BusinessError(404, "NOT_FOUND", "Conversation is unavailable.")
    return row


def summary(row: SupportConversation) -> dict[str, Any]:
    return {
        "id": row.id,
        "reference": row.reference,
        "subject": row.subject,
        "status": row.status,
        "created_at": row.created_at.astimezone(UTC).isoformat(),
        "updated_at": row.updated_at.astimezone(UTC).isoformat(),
    }


def conversation_dto(
    db: Session,
    merchant: Merchant,
    user: User,
    row: SupportConversation,
    before_sequence: int | None = None,
) -> dict[str, Any]:
    # Messages are numbered without the private notes, so a gap cannot show that one exists.
    notes = db.scalars(
        select(SupportMessage.sequence)
        .where(
            SupportMessage.merchant_id == merchant.id,
            SupportMessage.conversation_id == row.id,
            SupportMessage.role == "internal_note",
        )
        .order_by(SupportMessage.sequence)
    ).all()

    def shown_number(sequence: int) -> int:
        return sequence - sum(note < sequence for note in notes)

    query = select(SupportMessage)
    if before_sequence is not None:
        for note in notes:
            before_sequence += note <= before_sequence
        query = query.where(SupportMessage.sequence < before_sequence)
    found = db.scalars(
        query.where(
            SupportMessage.merchant_id == merchant.id,
            SupportMessage.customer_id == user.id,
            SupportMessage.conversation_id == row.id,
            SupportMessage.created_at >= datetime.now(UTC) - timedelta(days=90),
            SupportMessage.role != "internal_note",
        )
        .order_by(SupportMessage.sequence.desc())
        .limit(101)
    ).all()
    messages = found[:100]
    latest_run = db.scalar(
        select(AgentRun)
        .where(
            AgentRun.conversation_id == row.id,
            AgentRun.merchant_id == merchant.id,
            AgentRun.customer_id == user.id,
            AgentRun.created_at >= datetime.now(UTC) - timedelta(days=30),
        )
        .order_by(AgentRun.created_at.desc(), AgentRun.id)
        .limit(1)
    )
    handling = db.scalar(
        select(SupportEscalation.handling).where(
            SupportEscalation.conversation_id == row.id,
            SupportEscalation.merchant_id == merchant.id,
        )
    )
    return {
        **summary(row),
        "handling": handling or ASSISTANT,
        "execution_mode": latest_run.trace["mode"]
        if latest_run
        else "unrecorded"
        if messages
        else DeterministicProvider.mode,
        "messages": [
            {
                "id": item.id,
                "reference": item.reference,
                "request_id": item.request_id,
                "sequence": shown_number(item.sequence),
                "role": item.role,
                "content": item.content,
                "created_at": item.created_at.astimezone(UTC).isoformat(),
                "evidence": item.evidence,
                **({"verified_staff": True} if item.role == "staff" else {}),
            }
            for item in reversed(messages)
        ],
        "history_limit": 100,
        "has_older_messages": len(found) > 100,
        "older_before_sequence": shown_number(messages[-1].sequence) if len(found) > 100 else None,
    }


def _last_visible_role(
    merchant_id: str, conversation_id: ColumnElement[str] | InstrumentedAttribute[str] | str
) -> ScalarSelect[str]:
    """Who wrote the newest message that the customer can see."""
    return (
        select(SupportMessage.role)
        .where(
            SupportMessage.merchant_id == merchant_id,
            SupportMessage.conversation_id == conversation_id,
            SupportMessage.role != "internal_note",
        )
        .order_by(SupportMessage.sequence.desc())
        .limit(1)
        .scalar_subquery()
    )


def _waits_for_person(escalation: SupportEscalation, last_visible_role: str | None) -> bool:
    """A person has the chat, and no person has answered the newest message yet."""
    return escalation.handling == PERSON and last_visible_role not in (None, "staff")


def list_staff_cases(
    db: Session, merchant: Merchant, staff: User, offset: int = 0
) -> dict[str, Any]:
    """Cases to claim and this person's own. A Manager also sees the cases of colleagues."""
    customer_wrote_at = (
        select(func.max(SupportMessage.created_at))
        .where(
            SupportMessage.merchant_id == merchant.id,
            SupportMessage.conversation_id == SupportConversation.id,
            SupportMessage.role == "customer",
        )
        .scalar_subquery()
    )
    rows = db.execute(
        select(
            SupportEscalation,
            SupportConversation,
            User.active,
            _last_visible_role(merchant.id, SupportConversation.id),
            customer_wrote_at,
        )
        .join(
            SupportConversation,
            SupportConversation.id == SupportEscalation.conversation_id,
        )
        .outerjoin(
            User,
            and_(
                User.id == SupportEscalation.assigned_staff_id,
                User.merchant_id == merchant.id,
            ),
        )
        .where(
            SupportEscalation.merchant_id == merchant.id,
            or_(
                SupportEscalation.assigned_staff_id.is_(None),
                SupportEscalation.assigned_staff_id == staff.id,
                User.active.is_(False),
                *([User.active.is_(True)] if staff.senior else []),
            ),
            SupportConversation.merchant_id == merchant.id,
            SupportConversation.status != "closed",
        )
        .order_by(SupportConversation.created_at, SupportConversation.id)
        .offset(offset)
        .limit(101)
    ).all()
    return {
        "cases": [
            {
                "conversation_id": conversation.id,
                "reference": escalation.reference,
                "subject": conversation.subject,
                "reason": escalation.reason,
                "status": conversation.status,
                "handling": escalation.handling,
                "created_at": conversation.created_at.astimezone(UTC).isoformat(),
                "assigned_to_me": escalation.assigned_staff_id == staff.id,
                "needs_takeover": escalation.assigned_staff_id not in (None, staff.id),
                "with_colleague": escalation.assigned_staff_id != staff.id
                and bool(assignee_active),
                "waiting_since": wrote_at.astimezone(UTC).isoformat()
                if wrote_at and _waits_for_person(escalation, last_role)
                else None,
            }
            for escalation, conversation, assignee_active, last_role, wrote_at in rows[:100]
        ],
        "limit": 100,
        "offset": offset,
        "has_more": len(rows) > 100,
    }


def _assigned_case(
    db: Session,
    merchant: Merchant,
    staff: User,
    conversation_id: str,
    action: str,
    *,
    lock: bool = False,
) -> SupportEscalation:
    query = select(SupportEscalation).where(
        SupportEscalation.merchant_id == merchant.id,
        SupportEscalation.conversation_id == conversation_id,
        SupportEscalation.assigned_staff_id == staff.id,
    )
    if lock:
        query = query.with_for_update()
    row = db.scalar(query)
    if row is None:
        raise BusinessError(404, "NOT_FOUND", "Support case is unavailable.")
    require_staff_case_access(
        staff,
        merchant,
        action,
        case_merchant_id=row.merchant_id,
        assigned_staff_id=row.assigned_staff_id,
    )
    return row


def claim_case(
    db: Session, merchant: Merchant, staff: User, conversation_id: str
) -> dict[str, Any]:
    escalation = db.scalar(
        select(SupportEscalation)
        .where(
            SupportEscalation.merchant_id == merchant.id,
            SupportEscalation.conversation_id == conversation_id,
        )
        .with_for_update()
    )
    if escalation is None:
        raise BusinessError(404, "NOT_FOUND", "Support case is unavailable.")
    require_staff_case_access(
        staff, merchant, "case.claim", case_merchant_id=escalation.merchant_id
    )
    # Owner decision, 2026-12-17: a colleague may take over from a switched-off account. A Manager
    # may also take over from a working one, so a customer is not left waiting for one person.
    if (
        escalation.assigned_staff_id not in (None, staff.id)
        and not staff.senior
        and db.scalar(
            select(User.active).where(
                User.id == escalation.assigned_staff_id, User.merchant_id == merchant.id
            )
        )
    ):
        raise BusinessError(409, "CASE_ALREADY_ASSIGNED", "This case is already assigned.")
    conversation = db.scalar(
        select(SupportConversation).where(
            SupportConversation.id == conversation_id,
            SupportConversation.merchant_id == merchant.id,
        )
    )
    if conversation is None:
        raise BusinessError(404, "NOT_FOUND", "Support case is unavailable.")
    if conversation.status == "closed":
        raise BusinessError(409, "CASE_CLOSED", "This support case is closed.")
    if escalation.assigned_staff_id != staff.id:
        event = (
            "support.case_claimed"
            if escalation.assigned_staff_id is None
            else "support.case_taken_over"
        )
        escalation.assigned_staff_id = staff.id
        # A question that a colleague asked still waits for the customer.
        if escalation.handling == ASSISTANT:
            escalation.handling = PERSON
        db.add(
            AuditEvent(
                merchant_id=merchant.id,
                actor_id=staff.id,
                event=event,
                target_ref=conversation_id,
            )
        )
    return {
        "conversation_id": conversation.id,
        "reference": escalation.reference,
        "assigned_to_me": True,
        "status": conversation.status,
    }


def staff_case_detail(
    db: Session, merchant: Merchant, staff: User, conversation_id: str
) -> dict[str, Any]:
    escalation = _assigned_case(db, merchant, staff, conversation_id, "case.read")
    conversation = db.scalar(
        select(SupportConversation).where(
            SupportConversation.id == conversation_id,
            SupportConversation.merchant_id == merchant.id,
            SupportConversation.customer_id == escalation.customer_id,
        )
    )
    customer = db.scalar(
        select(User).where(
            User.id == escalation.customer_id,
            User.merchant_id == merchant.id,
        )
    )
    if conversation is None or customer is None:
        raise BusinessError(404, "NOT_FOUND", "Support case is unavailable.")
    result = conversation_dto(db, merchant, customer, conversation)
    notes = db.scalars(
        select(SupportMessage)
        .where(
            SupportMessage.merchant_id == merchant.id,
            SupportMessage.conversation_id == conversation_id,
            SupportMessage.role == "internal_note",
        )
        .order_by(SupportMessage.sequence)
    ).all()
    return {
        **result,
        "case_reference": escalation.reference,
        "private_notes": [
            {
                "id": note.id,
                "content": note.content,
                "created_at": note.created_at.astimezone(UTC).isoformat(),
            }
            for note in notes
        ],
    }


def _locked_case(
    db: Session, merchant: Merchant, staff: User, conversation_id: str, action: str
) -> tuple[SupportConversation, SupportEscalation]:
    """The open chat and its case, locked so that a customer's message and this step take turns."""
    # The customer's account comes first, then the conversation, as when the customer writes: two
    # orders could block each other.
    customer_id = db.scalar(
        select(SupportConversation.customer_id).where(
            SupportConversation.id == conversation_id,
            SupportConversation.merchant_id == merchant.id,
        )
    )
    if customer_id is not None:
        lock_active_customer(db, merchant.id, customer_id)
    conversation = db.scalar(
        select(SupportConversation)
        .where(
            SupportConversation.id == conversation_id,
            SupportConversation.merchant_id == merchant.id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if conversation is None:
        raise BusinessError(404, "NOT_FOUND", "Support case is unavailable.")
    escalation = _assigned_case(db, merchant, staff, conversation_id, action, lock=True)
    if conversation.status == "closed":
        raise BusinessError(409, "CASE_CLOSED", "This support case is closed.")
    return conversation, escalation


def record_staff_message(
    db: Session,
    merchant: Merchant,
    staff: User,
    conversation_id: str,
    content: str,
    request_id: str,
    kind: StaffMessage,
    settings: Settings,
) -> dict[str, Any]:
    """Save a private note, a reply, or a question that makes the case wait for the customer."""
    role, action, event = {
        "note": ("internal_note", "case.note.add", "support.private_note_added"),
        "reply": ("staff", "case.reply", "support.staff_reply_sent"),
        "question": ("staff", "case.information.request", "support.information_requested"),
    }[kind]
    conversation, escalation = _locked_case(db, merchant, staff, conversation_id, action)
    clean = redact_message(content)
    if not clean:
        raise BusinessError(422, "INVALID_MESSAGE", "Enter a message.")
    fingerprint = hmac.new(
        settings.app_secret.get_secret_value().encode(), f"{kind}\n{clean}".encode(), hashlib.sha256
    ).hexdigest()
    previous = db.scalar(
        select(SupportMessage).where(
            SupportMessage.conversation_id == conversation.id,
            SupportMessage.merchant_id == merchant.id,
            SupportMessage.request_id == request_id,
            SupportMessage.role == role,
        )
    )
    if previous is not None:
        if previous.actor_id != staff.id or not hmac.compare_digest(
            previous.request_hash, fingerprint
        ):
            raise BusinessError(
                409,
                "REQUEST_CONFLICT",
                "This message was already saved in another form. Open the case again to see it.",
            )
        return staff_case_detail(db, merchant, staff, conversation_id)
    sequence = (
        db.scalar(
            select(func.max(SupportMessage.sequence)).where(
                SupportMessage.merchant_id == merchant.id,
                SupportMessage.conversation_id == conversation.id,
            )
        )
        or 0
    )
    now = datetime.now(UTC)
    message = SupportMessage(
        merchant_id=merchant.id,
        customer_id=conversation.customer_id,
        conversation_id=conversation.id,
        request_id=request_id,
        request_hash=fingerprint,
        intent="human_review",
        sequence=sequence + 1,
        reference="M-STAFF-" + uuid4().hex[:20].upper(),
        role=role,
        actor_id=staff.id,
        content=clean,
        evidence=[],
        created_at=now,
    )
    db.add(message)
    db.flush()
    if role == "staff":
        # The customer can see this time, so a private note must not move it.
        conversation.updated_at = now
        escalation.handling = WAITING_FOR_CUSTOMER if kind == "question" else PERSON
        tell_staff_replied(
            db,
            merchant.id,
            conversation.customer_id,
            message.id,
            conversation.reference,
            asks=kind == "question",
        )
    db.add(
        AuditEvent(
            merchant_id=merchant.id,
            actor_id=staff.id,
            event=event,
            target_ref=conversation.id,
        )
    )
    db.flush()
    return staff_case_detail(db, merchant, staff, conversation_id)


def hand_back_case(
    db: Session, merchant: Merchant, staff: User, conversation_id: str
) -> dict[str, Any]:
    """Let the assistant answer again. The case stays with this person, who can still reply."""
    conversation, escalation = _locked_case(db, merchant, staff, conversation_id, "case.hand_back")
    if escalation.handling != ASSISTANT:
        # The assistant answers only new messages, and the sign that somebody waits would go.
        last_role = db.scalar(select(_last_visible_role(merchant.id, conversation.id)))
        if _waits_for_person(escalation, last_role):
            raise BusinessError(
                409,
                "CUSTOMER_WAITING",
                "The customer still waits for a person's answer. Reply first, then hand back.",
            )
        escalation.handling = ASSISTANT
        db.add(
            AuditEvent(
                merchant_id=merchant.id,
                actor_id=staff.id,
                event="support.case_handed_back",
                target_ref=conversation_id,
            )
        )
        db.flush()
    return staff_case_detail(db, merchant, staff, conversation_id)


def list_conversations(
    db: Session,
    merchant: Merchant,
    user: User,
    offset: int = 0,
    execution_mode: str = DeterministicProvider.mode,
) -> dict[str, Any]:
    rows = db.scalars(
        select(SupportConversation)
        .where(
            SupportConversation.merchant_id == merchant.id,
            SupportConversation.customer_id == user.id,
        )
        .order_by(SupportConversation.updated_at.desc(), SupportConversation.id)
        .offset(offset)
        .limit(51)
    ).all()
    return {
        "conversations": [summary(row) for row in rows[:50]],
        "limit": 50,
        "offset": offset,
        "has_more": len(rows) > 50,
        "execution_mode": execution_mode,
    }


def create_conversation(
    db: Session, merchant: Merchant, user: User, subject: str
) -> dict[str, Any]:
    now = datetime.now(UTC)
    identifier = str(uuid4())
    row = SupportConversation(
        id=identifier,
        merchant_id=merchant.id,
        customer_id=user.id,
        reference="C-" + uuid4().hex.upper(),
        subject=redact_message(subject)[:120] or "Customer support",
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.flush()
    db.add(
        AuditEvent(
            merchant_id=merchant.id,
            actor_id=user.id,
            event="support.conversation_created",
            target_ref=row.id,
        )
    )
    return conversation_dto(db, merchant, user, row)


@dataclass
class OpenRequest:
    row: SupportConversation
    fingerprint: str
    clean: str
    now: datetime
    previous: SupportMessage | None
    escalation: SupportEscalation | None

    @property
    def with_a_person(self) -> bool:
        return self.escalation is not None and self.escalation.handling != ASSISTANT


def _open_request(
    db: Session,
    merchant: Merchant,
    user: User,
    identifier: str,
    content: str,
    request_id: str,
    settings: Settings,
) -> OpenRequest | SupportConversation:
    """Check a message before any work on it. A repeated request gives only its chat."""
    row = owned_conversation(db, merchant, user, identifier, lock=True)
    fingerprint = hmac.new(
        settings.app_secret.get_secret_value().encode(), content.encode(), hashlib.sha256
    ).hexdigest()
    previous_request = db.scalar(
        select(SupportMessage).where(
            SupportMessage.conversation_id == row.id,
            SupportMessage.merchant_id == merchant.id,
            SupportMessage.customer_id == user.id,
            SupportMessage.request_id == request_id,
            SupportMessage.role == "customer",
        )
    )
    if previous_request is not None:
        if previous_request.created_at < datetime.now(UTC) - timedelta(days=90):
            raise BusinessError(
                409, "REQUEST_EXPIRED", "This old request is outside the support retention window."
            )
        if not hmac.compare_digest(previous_request.request_hash, fingerprint):
            raise BusinessError(
                409, "REQUEST_CONFLICT", "This message key was already used with different text."
            )
        return row
    if row.status == "closed":
        raise BusinessError(
            409, "CONVERSATION_CLOSED", "Reopen this conversation before sending another message."
        )
    clean = redact_message(content)
    if not clean:
        raise BusinessError(422, "INVALID_MESSAGE", "Enter a support question.")
    now = datetime.now(UTC)
    recent_count = (
        db.scalar(
            select(func.count())
            .select_from(SupportMessage)
            .where(
                SupportMessage.merchant_id == merchant.id,
                SupportMessage.customer_id == user.id,
                SupportMessage.role == "customer",
                SupportMessage.created_at >= now - timedelta(minutes=1),
            )
        )
        or 0
    )
    if recent_count >= 20:
        raise BusinessError(
            429, "CHAT_THROTTLED", "Please wait a minute before sending another support message."
        )
    escalation = db.scalar(
        select(SupportEscalation).where(
            SupportEscalation.conversation_id == row.id,
            SupportEscalation.merchant_id == merchant.id,
            SupportEscalation.customer_id == user.id,
        )
    )
    previous = _last_understood(db, merchant, user, row, now)
    return OpenRequest(row, fingerprint, clean, now, previous, escalation)


def _last_understood(
    db: Session, merchant: Merchant, user: User, row: SupportConversation, now: datetime
) -> SupportMessage | None:
    """The newest reply, leaving out those written after a failed model call: they know no order."""
    replies = db.scalars(
        select(SupportMessage)
        .where(
            SupportMessage.conversation_id == row.id,
            SupportMessage.merchant_id == merchant.id,
            SupportMessage.customer_id == user.id,
            SupportMessage.role == "assistant",
            SupportMessage.created_at >= now - timedelta(days=90),
        )
        .order_by(SupportMessage.sequence.desc())
        .limit(5)
    ).all()
    runs = db.scalars(
        select(AgentRun).where(
            AgentRun.conversation_id == row.id,
            AgentRun.merchant_id == merchant.id,
            AgentRun.customer_id == user.id,
            AgentRun.request_id.in_([reply.request_id for reply in replies]),
        )
    )
    failed = {run.request_id for run in runs if run.trace["provider"].get("status") == "failed"}
    return next((reply for reply in replies if reply.request_id not in failed), None)


def question_for_model(
    db: Session,
    merchant: Merchant,
    user: User,
    identifier: str,
    content: str,
    request_id: str,
    settings: Settings,
) -> tuple[str, str | None] | None:
    """What a model must interpret, or None when this message needs no model."""
    request = _open_request(db, merchant, user, identifier, content, request_id, settings)
    if (
        isinstance(request, SupportConversation)
        or request.with_a_person
        or requests_human_review(request.clean)
    ):
        return None
    previous_intent = request.previous.intent if request.previous else None
    if item_request(
        request.clean, previous_intent, partial(bought_names, db, merchant.id, user.id)
    ):
        return None
    return request.clean, previous_intent


def _add_messages(
    db: Session,
    user: User,
    request: OpenRequest,
    request_id: str,
    intent: str,
    entries: list[tuple[str, str, list[dict[str, Any]]]],
) -> None:
    row, now = request.row, request.now
    sequence = (
        db.scalar(
            select(func.max(SupportMessage.sequence)).where(
                SupportMessage.conversation_id == row.id,
                SupportMessage.merchant_id == row.merchant_id,
            )
        )
        or 0
    )
    initials = (
        "".join(
            part[0]
            for part in user.display_name.split()[:2]
            if part and part[0].isascii() and part[0].isalpha()
        ).upper()
        or "S"
    )
    for offset, (role, text, evidence) in enumerate(entries, 1):
        reference = f"M-{initials}-{now.strftime('%Y%m%dT%H%M%S')}-{uuid4().hex[:12].upper()}"
        db.add(
            SupportMessage(
                id=str(uuid4()),
                merchant_id=row.merchant_id,
                customer_id=user.id,
                conversation_id=row.id,
                request_id=request_id,
                request_hash=request.fingerprint,
                intent=intent,
                sequence=sequence + offset,
                reference=reference,
                role=role,
                content=text,
                evidence=evidence,
                created_at=now,
            )
        )
    row.updated_at = now


def _save_for_person(
    db: Session, user: User, request: OpenRequest, escalation: SupportEscalation, request_id: str
) -> None:
    _add_messages(db, user, request, request_id, "human_review", [("customer", request.clean, [])])
    escalation.handling = PERSON
    db.add(
        AuditEvent(
            merchant_id=request.row.merchant_id,
            actor_id=user.id,
            event="support.message_for_person",
            target_ref=request.row.id,
        )
    )
    db.flush()


def send_message(
    db: Session,
    merchant: Merchant,
    user: User,
    identifier: str,
    content: str,
    request_id: str,
    settings: Settings,
    provider: IntentProvider | None = None,
    observe: Callable[..., None] = unobserved,
) -> dict[str, Any]:
    request = _open_request(db, merchant, user, identifier, content, request_id, settings)
    if isinstance(request, SupportConversation):
        observe("request", "completed", "Repeat of a saved request: the saved reply is returned")
        return conversation_dto(db, merchant, user, request)
    row, clean, now = request.row, request.clean, request.now
    previous, escalation = request.previous, request.escalation
    if escalation is not None and request.with_a_person:
        observe("request", "completed", "Saved for the person on this case; no automatic answer")
        _save_for_person(db, user, request, escalation, request_id)
        return conversation_dto(db, merchant, user, row)
    previous_order = (
        next((item["order_id"] for item in previous.evidence if item["kind"] == "order"), None)
        if previous
        else None
    )
    context = Investigation(
        db,
        merchant,
        user,
        clean,
        previous_order,
        previous.intent if previous else None,
        observe=observe,
    )
    if context.previous_intent == "wrong_size" or (
        "wrong" in clean.casefold() and "size" in clean.casefold()
    ):
        reports = db.scalars(
            select(SupportMessage.content)
            .where(
                SupportMessage.conversation_id == row.id,
                SupportMessage.merchant_id == merchant.id,
                SupportMessage.customer_id == user.id,
                SupportMessage.role == "customer",
                SupportMessage.created_at >= now - timedelta(days=90),
            )
            .order_by(SupportMessage.sequence.desc())
            .limit(8)
        ).all()
        for report in [clean, *reports]:
            match = re.search(
                r"\b(?:received|got|sent)\s+(?:size\s+)?(EU\s?\d{2}|XXL|XL|XS|S|M|L)\b",
                report,
                re.I,
            )
            if match is None and context.previous_intent == "wrong_size":
                match = re.fullmatch(r"\s*(EU\s?\d{2}|XXL|XL|XS|S|M|L)\s*[.!]?", report, re.I)
            if match is not None:
                context.received_size = match.group(1).upper()
                break
    started = time.perf_counter()
    answer = Orchestrator(provider).execute(context)
    recorded = context.escalation is not None and escalation is None
    if context.escalation and escalation is None:
        escalation = SupportEscalation(
            merchant_id=merchant.id,
            customer_id=user.id,
            conversation_id=row.id,
            reference="ESC-" + uuid4().hex.upper(),
            reason=context.escalation,
            created_at=now,
        )
        db.add(escalation)
    if context.escalation and escalation is not None and escalation.assigned_staff_id is not None:
        # Handed back earlier, and now a person is needed again.
        escalation.reason = context.escalation
        escalation.handling = PERSON
    if context.escalation == "customer_requested_human":
        if escalation is not None:
            escalation.reason = context.escalation
        db.add(
            AuditEvent(
                merchant_id=merchant.id,
                actor_id=user.id,
                event="support.human_review_requested",
                target_ref=row.id,
            )
        )
    if escalation is not None:
        observe(
            "escalation",
            "completed",
            "Review request recorded" if recorded else "Earlier review request kept",
            reference=escalation.reference,
            reason=escalation.reason,
        )
        row.status = "escalated"
        if context.escalation:
            answer += (
                "\n\nYour request is saved for our team. No person has been notified yet, and this message has not approved or changed anything. Your reference is "
                + escalation.reference
                + "."
            )
    outcome = (
        "escalated" if context.escalation else "clarification" if context.missing else "responded"
    )
    observe("response", "completed", "Reply prepared", reply=answer, outcome=outcome)
    _add_messages(
        db,
        user,
        request,
        request_id,
        context.intent,
        [("customer", clean, []), ("assistant", answer, context.evidence)],
    )
    db.add(
        AgentRun(
            merchant_id=merchant.id,
            customer_id=user.id,
            conversation_id=row.id,
            request_id=request_id,
            trace={
                "mode": context.execution_mode,
                "provider": context.model_trace,
                "intent": context.intent,
                "steps": context.steps,
                "tool_calls": context.calls,
                "evidence_kinds": [item["kind"] for item in context.evidence],
                "outcome": outcome,
                "duration_ms": round((time.perf_counter() - started) * 1000, 3),
                "paid_api_calls": context.model_trace.get("paid_api_calls", 0),
            },
            created_at=now,
        )
    )
    db.add(
        AuditEvent(
            merchant_id=merchant.id,
            actor_id=user.id,
            event="support.message_processed",
            target_ref=row.id,
        )
    )
    db.flush()
    return conversation_dto(db, merchant, user, row)


def reopen(db: Session, merchant: Merchant, user: User, identifier: str) -> dict[str, Any]:
    row = owned_conversation(db, merchant, user, identifier, lock=True)
    if row.status == "closed":
        row.status = "open"
        row.updated_at = datetime.now(UTC)
        db.add(
            AuditEvent(
                merchant_id=merchant.id,
                actor_id=user.id,
                event="support.conversation_reopened",
                target_ref=row.id,
            )
        )
    return conversation_dto(db, merchant, user, row)


def _lock_conversations(db: Session, merchant: Merchant, *conditions: ColumnElement[bool]) -> None:
    """Lock chats before their review requests, as a new message does."""
    db.scalars(
        select(SupportConversation.id)
        .where(SupportConversation.merchant_id == merchant.id, *conditions)
        .order_by(SupportConversation.id)
        .with_for_update()
    ).all()


def erase_customer_support(db: Session, merchant: Merchant, user: User) -> None:
    _lock_conversations(db, merchant, SupportConversation.customer_id == user.id)
    for model in (AgentRun, SupportEscalation, SupportMessage, SupportConversation):
        db.execute(
            delete(model).where(model.merchant_id == merchant.id, model.customer_id == user.id)
        )


def cleanup_support(db: Session, merchant: Merchant, clock: datetime) -> dict[str, int]:
    counts: dict[str, int] = {}
    targets: list[
        tuple[type[AgentRun] | type[SupportMessage] | type[SupportEscalation], int, str]
    ] = [
        (AgentRun, 30, "agent_runs_deleted"),
        (SupportMessage, 90, "support_messages_deleted"),
        (SupportEscalation, 90, "support_escalations_deleted"),
    ]
    _lock_conversations(
        db,
        merchant,
        or_(
            SupportConversation.updated_at < clock - timedelta(days=90),
            *(
                exists().where(
                    model.conversation_id == SupportConversation.id,
                    model.merchant_id == merchant.id,
                    model.created_at < clock - timedelta(days=days),
                )
                for model, days, _ in targets
            ),
        ),
    )
    # Owner decision, 2026-12-26: a review request is kept until 90 days after the last message.
    idle_chat = exists().where(
        SupportConversation.id == SupportEscalation.conversation_id,
        SupportConversation.merchant_id == merchant.id,
        SupportConversation.updated_at < clock - timedelta(days=90),
    )
    for model, days, label in targets:
        removed = db.scalars(
            delete(model)
            .where(
                model.merchant_id == merchant.id,
                model.created_at < clock - timedelta(days=days),
                *([idle_chat] if model is SupportEscalation else []),
            )
            .returning(model.id)
        ).all()
        counts[label] = len(removed)
    # An expired chat that was reopened is not closed again below. Without this it would say
    # "escalated" although its review request is gone.
    db.execute(
        update(SupportConversation)
        .where(
            SupportConversation.merchant_id == merchant.id,
            SupportConversation.status == "escalated",
            ~exists().where(
                SupportEscalation.conversation_id == SupportConversation.id,
                SupportEscalation.merchant_id == merchant.id,
            ),
        )
        .values(status="open")
    )
    rows = db.scalars(
        select(SupportConversation).where(
            SupportConversation.merchant_id == merchant.id,
            SupportConversation.updated_at < clock - timedelta(days=90),
            SupportConversation.subject != EXPIRED_SUBJECT,
        )
    ).all()
    for row in rows:
        row.subject = EXPIRED_SUBJECT
        row.status = "closed"
    counts["conversations_closed"] = len(rows)
    return counts
