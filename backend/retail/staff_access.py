"""Narrow, merchant-scoped staff case access for assigned nonfinancial work."""

from retail.errors import BusinessError
from retail.models import Merchant, User

NONFINANCIAL_CASE_ACTIONS = frozenset(
    {
        "case.read",
        "case.claim",
        "case.note.add",
        "case.reply",
        "case.information.request",
        "case.hand_back",
    }
)


def require_staff_scope(actor: User, merchant: Merchant) -> None:
    if (
        not actor.id
        or not merchant.id
        or actor.active is not True
        or actor.kind != "staff"
        or actor.merchant_id != merchant.id
    ):
        raise BusinessError(403, "STAFF_ACCESS_DENIED", "This staff action is not permitted.")


def require_staff_case_access(
    actor: User,
    merchant: Merchant,
    action: str,
    *,
    case_merchant_id: str | None = None,
    assigned_staff_id: str | None = None,
) -> None:
    require_staff_scope(actor, merchant)
    if (
        action not in NONFINANCIAL_CASE_ACTIONS
        or case_merchant_id != merchant.id
        or (action != "case.claim" and assigned_staff_id != actor.id)
    ):
        raise BusinessError(403, "STAFF_ACCESS_DENIED", "This staff action is not permitted.")
