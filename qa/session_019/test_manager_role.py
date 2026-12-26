"""The Manager role: who has it, how it is given and taken away. There is no refund limit.

Runs on the SQLite stand-in. Run on its own:
    backend/.venv/Scripts/python.exe -B -X utf8 -m pytest -p no:cacheprovider -q qa/session_019/test_manager_role.py
"""

from uuid import uuid4

import pytest
from retail.cli import OPERATOR_EMAIL, set_manager_access, set_staff_access
from sqlalchemy import text
from sqlalchemy.orm import Session

from qa.session_005.standin import provision_staff, standin_app

SLUG = "juniper"
PASSWORD = "Fictional-standin-staff-19"


@pytest.fixture
def standin(tmp_path_factory):
    app, engine = standin_app(tmp_path_factory.mktemp("manager") / "manager.db", inspector=False)
    yield app, engine
    engine.dispose()


def staff_email(engine, slug: str = SLUG) -> str:
    email = f"staff-{uuid4().hex[:10]}@example.com"
    provision_staff(engine, slug, email, PASSWORD)
    return email


def senior_flag(engine, email: str) -> bool:
    with Session(engine) as db:
        return bool(db.scalar(text("SELECT senior FROM users WHERE email = :e"), {"e": email}))


def audit_count(engine, event: str) -> int:
    with Session(engine) as db:
        return db.scalar(
            text("SELECT count(*) FROM audit_events WHERE event = :event"), {"event": event}
        )


def test_a_new_staff_member_is_not_a_manager(standin):
    _, engine = standin
    assert senior_flag(engine, staff_email(engine)) is False


def test_the_owner_command_grants_and_removes_the_role(standin):
    _, engine = standin
    email = staff_email(engine)
    grant_before = audit_count(engine, "staff.manager_granted")
    set_manager_access(engine, SLUG, email, True)
    assert senior_flag(engine, email) is True
    assert audit_count(engine, "staff.manager_granted") == grant_before + 1
    set_manager_access(engine, SLUG, email, True)  # Granting twice changes nothing.
    assert audit_count(engine, "staff.manager_granted") == grant_before + 1
    revoke_before = audit_count(engine, "staff.manager_revoked")
    set_manager_access(engine, SLUG, email, False)
    assert senior_flag(engine, email) is False
    assert audit_count(engine, "staff.manager_revoked") == revoke_before + 1


def test_a_switched_off_account_cannot_be_made_a_manager(standin):
    _, engine = standin
    email = staff_email(engine)
    set_staff_access(engine, SLUG, email, False)
    with pytest.raises(ValueError, match="switched off"):
        set_manager_access(engine, SLUG, email, True)
    assert senior_flag(engine, email) is False


def test_switching_a_manager_off_and_on_does_not_give_the_role_back(standin):
    _, engine = standin
    email = staff_email(engine)
    set_manager_access(engine, SLUG, email, True)
    set_staff_access(engine, SLUG, email, False)
    assert audit_count(engine, "staff.manager_revoked") == 1
    set_staff_access(engine, SLUG, email, True)
    assert senior_flag(engine, email) is False


def test_the_operator_account_cannot_be_a_manager(standin):
    _, engine = standin
    with pytest.raises(ValueError, match="simulation operator"):
        set_manager_access(engine, SLUG, OPERATOR_EMAIL, True)


def test_a_manager_is_only_made_in_their_own_shop(standin):
    _, engine = standin
    harbor_email = staff_email(engine, "harbor")
    with pytest.raises(ValueError, match="no staff account"):
        set_manager_access(engine, SLUG, harbor_email, True)
    assert senior_flag(engine, harbor_email) is False
