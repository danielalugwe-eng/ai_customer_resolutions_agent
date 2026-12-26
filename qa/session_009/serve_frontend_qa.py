"""The Session 008 stand-in server plus set-up commands for the Session 009 browser checks.

cases EMAIL COUNT       add COUNT open review requests for one Juniper customer
messages ESC-REF COUNT  fill that case until it holds COUNT messages
deactivate EMAIL        switch a Juniper staff account off
expire-inspector        make every inspector timeline look more than two hours old
clear-limits            forget earlier sign-in attempts, so many test sign-ins fit in one run

They change only the temporary SQLite database and this process's memory.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from retail import app as retail_app
from retail.inspector import RETENTION, ExecutionInspector
from retail.models import AuthLimit, Merchant, User
from retail.support_models import SupportConversation, SupportEscalation, SupportMessage
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from qa.session_005 import serve_standin
from qa.session_008 import serve_acceptance

inspectors: list[ExecutionInspector] = []


class RememberedInspector(ExecutionInspector):
    def __init__(self, execution_mode: str) -> None:
        super().__init__(execution_mode)
        inspectors.append(self)


def juniper_user(db: Session, email: str) -> User:
    return db.scalars(
        select(User).join(Merchant).where(Merchant.slug == "juniper", User.email == email)
    ).one()


def add_cases(db: Session, email: str, count: int) -> dict:
    customer = juniper_user(db, email)
    start = datetime.now(UTC) - timedelta(minutes=count)
    for number in range(1, count + 1):
        at = start + timedelta(minutes=number)
        conversation = SupportConversation(
            id=str(uuid4()),
            merchant_id=customer.merchant_id,
            customer_id=customer.id,
            reference=f"SUP-QA-{number:04}",
            subject=f"Queue case {number:03}",
            status="escalated",
            created_at=at,
            updated_at=at,
        )
        db.add(conversation)
        db.flush()
        reference = f"ESC-QA-{number:04}"
        db.add(
            SupportEscalation(
                merchant_id=customer.merchant_id,
                customer_id=customer.id,
                conversation_id=conversation.id,
                reference=reference,
                reason="customer_requested_human",
                created_at=at,
            )
        )
    return {"added": count, "newest": reference}


def fill_messages(db: Session, reference: str, count: int) -> dict:
    case = db.scalars(
        select(SupportEscalation).where(SupportEscalation.reference == reference)
    ).one()
    last = db.scalar(
        select(func.max(SupportMessage.sequence)).where(
            SupportMessage.conversation_id == case.conversation_id
        )
    )
    for sequence in range((last or 0) + 1, count + 1):
        db.add(
            SupportMessage(
                merchant_id=case.merchant_id,
                customer_id=case.customer_id,
                conversation_id=case.conversation_id,
                request_id=str(uuid4()),
                request_hash="0" * 64,
                sequence=sequence,
                reference=f"M-QA-{uuid4().hex[:20].upper()}",
                role="customer" if sequence % 2 else "assistant",
                content=f"Message number {sequence}",
                evidence=[],
            )
        )
    return {"messages": count}


def handle(engine, line: str) -> dict:
    command, *args = line.split()
    if command == "expire-inspector":
        for inspector in inspectors:
            for timeline in inspector._timelines.values():
                timeline.touched -= RETENTION + timedelta(minutes=1)
        return {"expired": True}
    if command not in {"cases", "messages", "deactivate", "clear-limits"}:
        return serve_acceptance.handle(engine, line)
    with Session(engine) as db, db.begin():
        if command == "cases":
            return add_cases(db, args[0], int(args[1]))
        if command == "messages":
            return fill_messages(db, args[0], int(args[1]))
        if command == "deactivate":
            juniper_user(db, args[0]).active = False
            return {"deactivated": args[0]}
        db.execute(delete(AuthLimit))
        return {"cleared": True}


if __name__ == "__main__":
    retail_app.ExecutionInspector = RememberedInspector
    serve_standin.handle = handle
    serve_standin.main()
