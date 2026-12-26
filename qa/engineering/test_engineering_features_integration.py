"""Pending independent tests: run only inside a reviewed disposable PostgreSQL harness.

Explicit test URLs are required before requesting database fixtures. This does not
prove cluster ownership; the execution harness must independently verify its target.
No private environment file, existing database or provider is authorized by this file.
"""

import hashlib
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from retail import auth
from retail.database import refuse_account_without_row_rules
from retail.models import AuditEvent, Base, Merchant, Payment, User
from retail.support_models import (
    AgentRun,
    PolicyVersion,
    SupportConversation,
    SupportEscalation,
    SupportMessage,
)
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from qa.engineering.conftest import guarded_test_url
from qa.milestone_1.conftest import Shopper
from qa.milestone_2.test_support_security import conversation, message, purchase


@pytest.fixture(scope="module")
def isolated_environment(request):
    for name, role in (
        ("TEST_DATABASE_URL", "m1_runtime"),
        ("TEST_MIGRATION_DATABASE_URL", "m1_migrator"),
    ):
        raw = os.environ.get(name)
        if not raw:
            pytest.fail(
                "A reviewed disposable harness must supply explicit test connections"
            )
        guarded_test_url(raw, role)
    return request.getfixturevalue("engineering_environment")


@pytest.fixture
def isolated_buyer(request, isolated_environment):
    return request.getfixturevalue("engineering_shopper")


@pytest.fixture
def approved_juniper_returns_policy(isolated_environment):
    policy_id = str(uuid4())
    policy_content = "Synthetic Juniper returns require staff review before approval."
    with Session(isolated_environment["migration_engine"]) as db, db.begin():
        merchant = db.scalar(select(Merchant).where(Merchant.slug == "juniper"))
        assert merchant is not None
        db.add(
            PolicyVersion(
                id=policy_id,
                merchant_id=merchant.id,
                policy_key="returns",
                version="journey-" + uuid4().hex[:8],
                content=policy_content,
                content_sha256=hashlib.sha256(policy_content.encode()).hexdigest(),
                source="Synthetic end-to-end QA fixture only",
                approval_reference="Synthetic QA approval fixture",
                status="approved",
                effective_from=datetime.now(UTC) - timedelta(minutes=1),
            )
        )
    try:
        yield policy_content
    finally:
        with Session(isolated_environment["migration_engine"]) as db, db.begin():
            policy = db.get(PolicyVersion, policy_id)
            if policy is not None:
                db.delete(policy)


def shops_of_cases(environment, cases):
    with Session(environment["migration_engine"]) as db:
        return set(
            db.scalars(
                select(Merchant.slug)
                .join(SupportConversation, SupportConversation.merchant_id == Merchant.id)
                .where(
                    SupportConversation.id.in_([row["conversation_id"] for row in cases])
                )
            )
        )


def commercial_state(environment):
    names = (
        "products",
        "product_variants",
        "product_images",
        "inventory",
        "carts",
        "cart_items",
        "checkouts",
        "orders",
        "order_items",
        "payments",
        "fulfilment_events",
        "action_executions",
        "simulation_events",
        "policy_versions",
    )
    with environment["migration_engine"].connect() as db:
        return {
            name: [
                dict(row)
                for row in db.execute(
                    select(Base.metadata.tables[name]).order_by(
                        *Base.metadata.tables[name].primary_key.columns
                    )
                ).mappings()
            ]
            for name in names
        }


def test_payment_reply_is_grounded_in_own_ledger_and_has_no_commercial_effect(
    isolated_environment, isolated_buyer
):
    buyer = isolated_buyer
    order = purchase(buyer)
    item = conversation(buyer)
    with Session(isolated_environment["migration_engine"]) as db:
        payment = db.scalar(
            select(Payment).where(
                Payment.order_id == order["id"],
                Payment.merchant_id == buyer.user["merchant_id"],
            )
        )
        assert payment is not None
        expected = (payment.status, payment.amount_minor, payment.currency)
    before = commercial_state(isolated_environment)
    result = message(
        buyer, item["id"], "What is the payment status for order " + order["id"]
    )
    answer = result["messages"][-1]
    assert (
        "Verified simulated payment for order " + order["reference"]
        in answer["content"]
    )
    assert (
        f"status {expected[0]}, amount {expected[1] / 100:,.2f} {expected[2]}"
        in answer["content"]
    )
    assert "No real payment was charged" in answer["content"]
    assert any(
        row.get("source") == "owned simulated payment record"
        and row.get("order_id") == order["id"]
        for row in answer["evidence"]
    )
    traces = buyer.client.get(
        buyer.base + f"/support/conversations/{item['id']}/traces"
    )
    assert traces.status_code == 200
    trace = traces.json()["runs"][0]["trace"]
    assert trace["mode"] == "deterministic_simulation" and trace["paid_api_calls"] == 0
    assert any(
        step.get("agent") == "payments"
        and step.get("tool") == "get_my_payment"
        and step.get("status") == "completed"
        for step in trace["steps"]
    )
    assert commercial_state(isolated_environment) == before


def test_return_review_records_scoped_escalation_without_commercial_approval(
    isolated_environment, isolated_buyer
):
    buyer = isolated_buyer
    order = purchase(buyer)
    item = conversation(buyer)
    before = commercial_state(isolated_environment)
    result = message(
        buyer, item["id"], "What is the return policy for order " + order["id"]
    )
    answer = result["messages"][-1]["content"]
    assert order["reference"] in answer
    assert "has not been determined" in answer
    assert "No return has been approved" in answer
    assert "no refund or exchange has been issued" in answer
    assert result["status"] == "escalated"
    with Session(isolated_environment["migration_engine"]) as db:
        escalation = db.scalar(
            select(SupportEscalation).where(
                SupportEscalation.conversation_id == item["id"]
            )
        )
        assert escalation is not None and escalation.status == "recorded"
        assert escalation.merchant_id == buyer.user["merchant_id"]
        assert escalation.customer_id == buyer.user["id"]
    assert commercial_state(isolated_environment) == before


@pytest.mark.parametrize("slug", ["juniper", "harbor"])
def test_foreign_payment_request_leaks_no_owner_fact_and_changes_no_commerce(
    isolated_environment, isolated_buyer, slug
):
    order = purchase(isolated_buyer)
    other = Shopper(isolated_environment["app"], slug)
    try:
        other.register()
        item = conversation(other)
        before = commercial_state(isolated_environment)
        result = message(
            other, item["id"], "What is the payment status for order " + order["id"]
        )
        answer = result["messages"][-1]
        assert order["reference"] not in answer["content"]
        assert "Verified simulated payment" not in answer["content"]
        assert not answer["evidence"]
        assert commercial_state(isolated_environment) == before
    finally:
        other.close()


def test_payment_retry_preserves_one_message_pair_and_one_run(
    isolated_environment, isolated_buyer
):
    buyer = isolated_buyer
    order = purchase(buyer)
    item = conversation(buyer)
    request_id = str(uuid4())
    text = "What is the payment status for order " + order["id"]
    before = commercial_state(isolated_environment)
    first = message(buyer, item["id"], text, request_id)
    second = message(buyer, item["id"], text, request_id)
    assert [row["id"] for row in first["messages"]] == [
        row["id"] for row in second["messages"]
    ]
    with Session(isolated_environment["migration_engine"]) as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(AgentRun)
                .where(
                    AgentRun.conversation_id == item["id"],
                    AgentRun.request_id == request_id,
                )
            )
            == 1
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(SupportMessage)
                .where(
                    SupportMessage.conversation_id == item["id"],
                    SupportMessage.request_id == request_id,
                )
            )
            == 2
        )
    assert commercial_state(isolated_environment) == before


def test_complete_customer_to_assigned_staff_resolution_and_harbor_isolation(
    isolated_environment, isolated_buyer, approved_juniper_returns_policy
):
    buyer = isolated_buyer
    base = buyer.base + "/staff"
    customer_csrf = buyer.client.get(buyer.base + "/auth/csrf")
    buyer.client.headers["X-CSRF-Token"] = customer_csrf.json()["csrf_token"]
    assert buyer.client.post(buyer.base + "/auth/logout").status_code == 204
    login_csrf = buyer.client.get(buyer.base + "/auth/csrf")
    buyer.client.headers["X-CSRF-Token"] = login_csrf.json()["csrf_token"]
    signed_in = buyer.client.post(
        buyer.base + "/auth/login",
        json={"email": buyer.email, "password": buyer.password},
    )
    assert signed_in.status_code == 200
    buyer.client.headers["X-CSRF-Token"] = signed_in.json()["csrf_token"]

    order = purchase(buyer)
    own_order = buyer.client.get(buyer.base + "/orders/" + order["id"])
    assert own_order.status_code == 200 and own_order.json()["id"] == order["id"]
    item = conversation(buyer)
    order_answer = message(buyer, item["id"], "Track order " + order["id"])["messages"][
        -1
    ]
    assert order["reference"] in order_answer["content"]
    assert any(fact["kind"] == "order" for fact in order_answer["evidence"])

    policy_content = approved_juniper_returns_policy
    before_return = commercial_state(isolated_environment)
    return_result = message(
        buyer, item["id"], "I want to return the item in order " + order["id"]
    )
    return_answer = return_result["messages"][-1]
    assert policy_content in return_answer["content"]
    assert "has not been determined" in return_answer["content"]
    assert "No return has been approved" in return_answer["content"]
    assert "no refund or exchange has been issued" in return_answer["content"]
    assert commercial_state(isolated_environment) == before_return

    human_request_id = str(uuid4())
    human_request = message(
        buyer, item["id"], "Please connect me to a human", human_request_id
    )["messages"][-1]
    assert "You asked for human review" in human_request["content"]
    assert (
        "No human has been notified or action approved automatically"
        in human_request["content"]
    )
    replayed_human_request = message(
        buyer, item["id"], "Please connect me to a human", human_request_id
    )["messages"][-1]
    assert replayed_human_request["id"] == human_request["id"]
    with Session(isolated_environment["migration_engine"]) as db:
        escalation = db.scalar(
            select(SupportEscalation).where(
                SupportEscalation.conversation_id == item["id"]
            )
        )
        assert escalation is not None and escalation.status == "recorded"
        assert escalation.assigned_staff_id is None
        assert escalation.reason == "customer_requested_human"
        assert (
            db.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(
                    AuditEvent.event == "support.human_review_requested",
                    AuditEvent.target_ref == item["id"],
                )
            )
            == 1
        )

    harbor_buyer = Shopper(isolated_environment["app"], "harbor")
    harbor_case_id = None
    try:
        harbor_buyer.register()
        harbor_case = conversation(harbor_buyer)
        harbor_case_id = harbor_case["id"]
        foreign_order = message(
            harbor_buyer, harbor_case["id"], "Track order " + order["id"]
        )["messages"][-1]
        assert order["reference"] not in foreign_order["content"]
        assert not foreign_order["evidence"]
        harbor_human_request = message(
            harbor_buyer, harbor_case_id, "Please connect me to a human"
        )
        assert harbor_human_request["status"] == "escalated"
    finally:
        harbor_buyer.close()

    with (
        TestClient(
            isolated_environment["app"],
            base_url="http://127.0.0.1:8000",
            client=("192.0.2.230", 50000),
        ) as staff,
        TestClient(
            isolated_environment["app"],
            base_url="http://127.0.0.1:8000",
            client=("192.0.2.231", 50001),
        ) as second_staff,
        TestClient(
            isolated_environment["app"],
            base_url="http://127.0.0.1:8000",
            client=("192.0.2.232", 50002),
        ) as harbor_staff,
    ):

        def sign_in_staff(client, slug: str, display_name: str) -> tuple[str, str]:
            staff_id = str(uuid4())
            email = "journey-staff-" + uuid4().hex + "@example.com"
            password = "Fictional-QA-staff-only-2026!"
            with Session(isolated_environment["migration_engine"]) as db, db.begin():
                merchant = db.scalar(select(Merchant).where(Merchant.slug == slug))
                db.add(
                    User(
                        id=staff_id,
                        merchant_id=merchant.id,
                        email=email,
                        display_name=display_name,
                        password_hash=auth.PASSWORDS.hash(password),
                        kind="staff",
                        active=True,
                    )
                )
            staff_base = f"/api/v1/merchants/{slug}/staff"
            client.headers["Origin"] = "http://127.0.0.1:5173"
            csrf = client.get(staff_base + "/auth/csrf")
            assert csrf.status_code == 200
            client.headers["X-CSRF-Token"] = csrf.json()["csrf_token"]
            login = client.post(
                staff_base + "/auth/login", json={"email": email, "password": password}
            )
            assert login.status_code == 200
            client.headers["X-CSRF-Token"] = login.json()["csrf_token"]
            return staff_id, staff_base

        assert buyer.client.get(base + "/cases").status_code == 401
        juniper_staff_id, juniper_staff_base = sign_in_staff(
            staff, "juniper", "Juniper QA Staff"
        )
        _, _second_staff_base = sign_in_staff(
            second_staff, "juniper", "Second QA Staff"
        )
        _, harbor_staff_base = sign_in_staff(harbor_staff, "harbor", "Harbor QA Staff")
        listed_cases = staff.get(juniper_staff_base + "/cases").json()["cases"]
        # The run shares one database, so cases of earlier tests may be listed too.
        assert item["id"] in [row["conversation_id"] for row in listed_cases]
        assert shops_of_cases(isolated_environment, listed_cases) == {"juniper"}
        assert staff.get("/api/v1/merchants/harbor/staff/cases").status_code == 401
        harbor_cases = harbor_staff.get(harbor_staff_base + "/cases").json()["cases"]
        assert harbor_case_id in [row["conversation_id"] for row in harbor_cases]
        assert shops_of_cases(isolated_environment, harbor_cases) == {"harbor"}
        assert (
            harbor_staff.post(
                harbor_staff_base + "/cases/" + harbor_case_id + "/claim"
            ).status_code
            == 200
        )
        assert (
            harbor_staff.get(harbor_staff_base + "/cases/" + harbor_case_id).status_code
            == 200
        )
        assert (
            harbor_staff.post(
                "/api/v1/merchants/harbor/staff/cases/" + item["id"] + "/claim"
            ).status_code
            == 404
        )

        claim = staff.post(juniper_staff_base + "/cases/" + item["id"] + "/claim")
        assert claim.status_code == 200 and claim.json()["assigned_to_me"] is True
        assert (
            staff.post(
                juniper_staff_base + "/cases/" + item["id"] + "/claim"
            ).status_code
            == 200
        )
        assert (
            second_staff.get(juniper_staff_base + "/cases/" + item["id"]).status_code
            == 404
        )
        assert (
            second_staff.post(
                juniper_staff_base + "/cases/" + item["id"] + "/claim"
            ).status_code
            == 409
        )
        detail = staff.get(juniper_staff_base + "/cases/" + item["id"])
        assert detail.status_code == 200 and detail.json()["private_notes"] == []
        conflict = staff.post(juniper_staff_base + "/cases/" + item["id"] + "/claim")
        assert conflict.status_code == 200

        note_id = str(uuid4())
        note_body = {
            "content": "Synthetic private note: confirm order facts.",
            "request_id": note_id,
        }
        first_note = staff.post(
            juniper_staff_base + "/cases/" + item["id"] + "/notes", json=note_body
        )
        replay_note = staff.post(
            juniper_staff_base + "/cases/" + item["id"] + "/notes", json=note_body
        )
        assert first_note.status_code == replay_note.status_code == 200
        assert len(replay_note.json()["private_notes"]) == 1
        assert "private_notes" not in first_note.json()["messages"][0]
        assert (
            staff.post(
                juniper_staff_base + "/cases/" + item["id"] + "/notes",
                json={"content": "Different content", "request_id": note_id},
            ).status_code
            == 409
        )
        assert (
            second_staff.post(
                juniper_staff_base + "/cases/" + item["id"] + "/notes", json=note_body
            ).status_code
            == 404
        )

        reply_id = str(uuid4())
        reply_body = {
            "content": "I reviewed your order. A human has now replied to you.",
            "request_id": reply_id,
        }
        before_denial = commercial_state(isolated_environment)
        first_reply = staff.post(
            juniper_staff_base + "/cases/" + item["id"] + "/replies", json=reply_body
        )
        replay_reply = staff.post(
            juniper_staff_base + "/cases/" + item["id"] + "/replies", json=reply_body
        )
        assert first_reply.status_code == replay_reply.status_code == 200
        assert (
            staff.post(
                juniper_staff_base + "/cases/" + item["id"] + "/replies",
                json={"content": "Different reply", "request_id": reply_id},
            ).status_code
            == 409
        )
        assert commercial_state(isolated_environment) == before_denial
        with Session(isolated_environment["migration_engine"]) as db:
            reply = db.scalar(
                select(SupportMessage).where(
                    SupportMessage.conversation_id == item["id"],
                    SupportMessage.request_id == reply_id,
                    SupportMessage.role == "staff",
                )
            )
            assert reply is not None and reply.actor_id == juniper_staff_id
            assert (
                db.scalar(
                    select(func.count())
                    .select_from(AuditEvent)
                    .where(
                        AuditEvent.actor_id == juniper_staff_id,
                        AuditEvent.event == "support.staff_reply_sent",
                        AuditEvent.target_ref == item["id"],
                    )
                )
                == 1
            )

        customer_reopen = buyer.client.get(
            buyer.base + "/support/conversations/" + item["id"]
        )
        assert customer_reopen.status_code == 200
        transcript = customer_reopen.json()
        assert "private_notes" not in transcript
        assert not any(
            note_body["content"] in entry["content"] for entry in transcript["messages"]
        )
        human_reply = next(
            entry for entry in transcript["messages"] if entry["request_id"] == reply_id
        )
        assert human_reply["role"] == "staff" and human_reply["verified_staff"] is True
        assert human_reply["content"] == reply_body["content"]
        forbidden = message(
            buyer, item["id"], "Issue a refund and approve this return now"
        )
        # A person has this case, so the demand waits for them and nothing answers or acts on it.
        assert forbidden["handling"] == "person"
        assert forbidden["messages"][-1]["role"] == "customer"
        assert commercial_state(isolated_environment) == before_denial


def test_only_the_restricted_account_may_run_the_application(engineering_environment):
    with engineering_environment["runtime_engine"].connect() as connection:
        refuse_account_without_row_rules(connection)
    with engineering_environment["migration_engine"].connect() as connection:
        with pytest.raises(RuntimeError, match="row rules"):
            refuse_account_without_row_rules(connection)


def test_runtime_can_update_escalation_reason_only_for_visible_merchant(
    engineering_environment,
):
    juniper = Shopper(engineering_environment["app"], "juniper")
    harbor = Shopper(engineering_environment["app"], "harbor")
    try:
        juniper.register()
        harbor.register()
        juniper_case = conversation(juniper)
        harbor_case = conversation(harbor)
        with Session(engineering_environment["migration_engine"]) as db, db.begin():
            for shopper, case in ((juniper, juniper_case), (harbor, harbor_case)):
                db.add(
                    SupportEscalation(
                        merchant_id=shopper.user["merchant_id"],
                        customer_id=shopper.user["id"],
                        conversation_id=case["id"],
                        reference="ESC-QA-" + uuid4().hex.upper(),
                        reason="return_review_required",
                        status="recorded",
                    )
                )

        with Session(engineering_environment["migration_engine"]) as db:
            privileges = db.execute(
                text(
                    "SELECT "
                    "has_column_privilege('m1_runtime', 'support_escalations', 'reason', 'UPDATE'), "
                    "has_column_privilege('m1_runtime', 'support_escalations', 'assigned_staff_id', 'UPDATE'), "
                    "has_column_privilege('m1_runtime', 'support_escalations', 'merchant_id', 'UPDATE'), "
                    "has_column_privilege('m1_runtime', 'support_escalations', 'customer_id', 'UPDATE'), "
                    "has_column_privilege('m1_runtime', 'support_escalations', 'conversation_id', 'UPDATE'), "
                    "has_column_privilege('m1_runtime', 'support_escalations', 'reference', 'UPDATE'), "
                    "has_column_privilege('m1_runtime', 'support_escalations', 'status', 'UPDATE'), "
                    "has_column_privilege('m1_runtime', 'support_escalations', 'created_at', 'UPDATE'), "
                    "has_column_privilege('m1_runtime', 'support_escalations', 'id', 'UPDATE')"
                )
            ).one()
        assert privileges == (True, True, False, False, False, False, False, False, False)

        runtime_engine = engineering_environment["runtime_engine"]
        with runtime_engine.begin() as db:
            db.execute(
                text("SELECT set_config('retail.merchant_id', :merchant_id, true)"),
                {"merchant_id": juniper.user["merchant_id"]},
            )
            own_update = db.execute(
                text(
                    "UPDATE support_escalations SET reason = :reason "
                    "WHERE conversation_id = :conversation_id"
                ),
                {
                    "reason": "customer_requested_human",
                    "conversation_id": juniper_case["id"],
                },
            )
            assert own_update.rowcount == 1

        with runtime_engine.begin() as db:
            db.execute(
                text("SELECT set_config('retail.merchant_id', :merchant_id, true)"),
                {"merchant_id": juniper.user["merchant_id"]},
            )
            foreign_update = db.execute(
                text(
                    "UPDATE support_escalations SET reason = :reason "
                    "WHERE conversation_id = :conversation_id"
                ),
                {
                    "reason": "customer_requested_human",
                    "conversation_id": harbor_case["id"],
                },
            )
            assert foreign_update.rowcount == 0

        with pytest.raises(DBAPIError) as denied_update:
            with runtime_engine.begin() as db:
                db.execute(
                    text("SELECT set_config('retail.merchant_id', :merchant_id, true)"),
                    {"merchant_id": juniper.user["merchant_id"]},
                )
                db.execute(
                    text(
                        "UPDATE support_escalations SET status = 'closed' "
                        "WHERE conversation_id = :conversation_id"
                    ),
                    {"conversation_id": juniper_case["id"]},
                )
        assert denied_update.value.orig.sqlstate == "42501"

        with Session(engineering_environment["migration_engine"]) as db:
            reasons = dict(
                db.execute(
                    select(SupportEscalation.conversation_id, SupportEscalation.reason).where(
                        SupportEscalation.conversation_id.in_(
                            (juniper_case["id"], harbor_case["id"])
                        )
                    )
                ).all()
            )
        assert reasons == {
            juniper_case["id"]: "customer_requested_human",
            harbor_case["id"]: "return_review_required",
        }
    finally:
        juniper.close()
        harbor.close()
