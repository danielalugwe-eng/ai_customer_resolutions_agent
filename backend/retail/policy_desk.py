"""Shop rules: one Manager writes a new version, and a different Manager approves it.

A saved text never changes, and no version is deleted. To go back to an older text, a Manager drafts
that text again and the same two steps follow. An approval gives the start time. The version in
force then ends at that moment, so two versions never apply together.
These texts are what the assistant quotes to customers. The numbers that the program itself checks
(see FIXED_RULES) are in the code and do not change with the text.
"""

import hashlib
from datetime import UTC, datetime
from typing import Any, Literal, get_args
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from retail.agents import reads_like_instructions
from retail.errors import BusinessError
from retail.item_return import RETURN_LIMIT_MINOR
from retail.manager import require_manager
from retail.models import AuditEvent, User
from retail.refund_flow import RETURN_DAYS
from retail.support_models import PolicyVersion

PolicyKey = Literal["returns", "refunds", "exchange", "cancellation", "shipping", "damaged_items"]
CONTENT_MIN_LENGTH = 20
CONTENT_MAX_LENGTH = 2000
FIXED_RULES = (
    f"A customer has {RETURN_DAYS} days from delivery to return an item.",
    f"An item over ${RETURN_LIMIT_MINOR // 100:,} cannot be returned without the shop team.",
    "One item can be cancelled only before the order is sent.",
    "Every refund needs a Manager's yes, and another person pays it.",
)


def _state(row: PolicyVersion, now: datetime) -> str:
    if row.status == "draft":
        return "draft"
    if row.status == "deprecated" or row.effective_from is None:
        return "withdrawn"
    if row.effective_from > now:
        return "scheduled"
    return "in_force" if row.effective_until is None or row.effective_until > now else "ended"


def list_policies(db: Session, merchant_id: str, actor: User, now: datetime) -> dict[str, Any]:
    require_manager(actor)
    rows = db.scalars(
        select(PolicyVersion)
        .where(PolicyVersion.merchant_id == merchant_id)
        .order_by(PolicyVersion.created_at.desc(), PolicyVersion.id)
    ).all()
    people = {row.drafted_by for row in rows} | {row.approved_by for row in rows}
    names = dict(
        db.execute(
            select(User.id, User.display_name).where(
                User.merchant_id == merchant_id, User.id.in_(people - {None})
            )
        )
        .tuples()
        .all()
    )
    return {
        "fixed_rules": FIXED_RULES,
        "policies": [
            {
                "key": key,
                "versions": [
                    {
                        "id": row.id,
                        "version": row.version,
                        "state": _state(row, now),
                        "content": row.content,
                        "starts_at": row.effective_from,
                        "ends_at": row.effective_until,
                        "drafted_by": names.get(row.drafted_by or ""),
                        "approved_by": names.get(row.approved_by or ""),
                        "can_approve": row.status == "draft"
                        and row.drafted_by not in (None, actor.id),
                        "can_withdraw": row.status == "draft" and row.drafted_by is not None,
                    }
                    for row in rows
                    if row.policy_key == key
                ],
            }
            for key in get_args(PolicyKey)
        ],
    }


def _record(db: Session, actor: User, event: str, policy: PolicyVersion) -> None:
    db.add(
        AuditEvent(
            merchant_id=policy.merchant_id,
            actor_id=actor.id,
            event=event,
            target_ref=f"{policy.policy_key}:{policy.version}",
        )
    )


def draft(
    db: Session, merchant_id: str, actor: User, key: PolicyKey, content: str, now: datetime
) -> str:
    require_manager(actor)
    text = content.strip()
    if not CONTENT_MIN_LENGTH <= len(text) <= CONTENT_MAX_LENGTH:
        raise BusinessError(
            422,
            "POLICY_LENGTH",
            f"The rules must be {CONTENT_MIN_LENGTH} to {CONTENT_MAX_LENGTH:,} characters.",
        )
    if reads_like_instructions(text):
        raise BusinessError(
            422,
            "POLICY_TEXT_UNSAFE",
            "This text has words that look like commands to the assistant, so the assistant would"
            " refuse to quote it. Write only the rules for customers.",
        )
    used = db.scalar(
        select(func.count())
        .select_from(PolicyVersion)
        .where(PolicyVersion.merchant_id == merchant_id, PolicyVersion.policy_key == key)
    )
    policy = PolicyVersion(
        merchant_id=merchant_id,
        policy_key=key,
        version=f"desk-{(used or 0) + 1}",
        content=text,
        content_sha256=hashlib.sha256(text.encode()).hexdigest(),
        source="Written by a Manager at the staff desk",
        status="draft",
        drafted_by=actor.id,
        created_at=now,
    )
    db.add(policy)
    try:
        db.flush()
    except IntegrityError as error:
        # One draft per rule: the database refuses a second one, also when two arrive together.
        if "unique" not in str(error.orig).lower():
            raise
        raise BusinessError(
            409, "DRAFT_WAITING", "A draft of these rules is already waiting for approval."
        ) from error
    _record(db, actor, "policy.drafted", policy)
    db.flush()
    return policy.id


def _locked_draft(
    db: Session, merchant_id: str, policy_id: str
) -> tuple[PolicyVersion, list[PolicyVersion]]:
    """The draft and every version of the same rules, locked, so two approvals take turns."""
    key = db.scalar(
        select(PolicyVersion.policy_key).where(
            PolicyVersion.merchant_id == merchant_id, PolicyVersion.id == policy_id
        )
    )
    versions = list(
        db.scalars(
            select(PolicyVersion)
            .where(PolicyVersion.merchant_id == merchant_id, PolicyVersion.policy_key == key)
            .order_by(PolicyVersion.id)
            .with_for_update()
        ).all()
    )
    chosen = next((row for row in versions if row.id == policy_id), None)
    if chosen is None:
        raise BusinessError(404, "POLICY_NOT_FOUND", "That version is not in this shop.")
    if chosen.status != "draft" or chosen.drafted_by is None:
        raise BusinessError(
            409, "NOT_A_DRAFT", "This version is no longer a draft. Refresh the list."
        )
    return chosen, versions


def approve(
    db: Session,
    merchant_id: str,
    actor: User,
    policy_id: str,
    starts_at: datetime | None,
    now: datetime,
) -> None:
    require_manager(actor)
    chosen, versions = _locked_draft(db, merchant_id, policy_id)
    if chosen.drafted_by == actor.id:
        raise BusinessError(
            403, "AUTHOR_CANNOT_APPROVE", "A different Manager must approve what you wrote."
        )
    start = (starts_at or now).astimezone(UTC)
    if start < now:
        raise BusinessError(422, "START_IN_PAST", "Choose a start time that is not in the past.")
    approved = [
        (row, row.effective_from)
        for row in versions
        if row.status == "approved" and row.effective_from is not None
    ]
    if any(begins == start for _, begins in approved):
        raise BusinessError(
            409, "START_TAKEN", "Another version starts at that moment. Choose another time."
        )
    for row, begins in approved:
        if begins < start and (row.effective_until is None or row.effective_until > start):
            row.effective_until = start
    chosen.status = "approved"
    chosen.approved_by = actor.id
    chosen.approval_reference = "DESK-" + uuid4().hex.upper()
    chosen.effective_from = start
    # A version already planned for later still starts then.
    chosen.effective_until = min((begins for _, begins in approved if begins > start), default=None)
    _record(db, actor, "policy.approved", chosen)
    db.flush()


def withdraw(db: Session, merchant_id: str, actor: User, policy_id: str) -> None:
    require_manager(actor)
    chosen, _ = _locked_draft(db, merchant_id, policy_id)
    chosen.status = "deprecated"
    _record(db, actor, "policy.withdrawn", chosen)
    db.flush()
