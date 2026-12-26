"""Real HTTP checks of the development inspector and staff case routing, on the SQLite stand-in.

Run on its own:  backend/.venv/Scripts/python.exe -m pytest qa/session_005 -q
"""

import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from qa.milestone_1.conftest import Shopper
from qa.milestone_2.test_support_security import conversation, message, purchase
from qa.session_005.standin import provision_staff, standin_app, standin_settings
from sqlalchemy import select
from sqlalchemy.orm import Session

from retail.inspector import EVENT_LIMIT, OWNER_LIMIT, RETENTION, ExecutionInspector
from retail.models import User

STAFF_PASSWORD = "Fictional-standin-staff-1"


@pytest.fixture(scope="module")
def standin(tmp_path_factory):
    app, engine = standin_app(tmp_path_factory.mktemp("standin") / "on.db", inspector=True)
    with TestClient(app):
        yield app, engine
    engine.dispose()


@pytest.fixture
def buyer(standin):
    shopper = Shopper(standin[0])
    shopper.register()
    yield shopper
    shopper.close()


def timeline(buyer):
    response = buyer.client.get(buyer.base + "/support/inspector")
    assert response.status_code == 200, response.text
    return response.json()


def steps(buyer, run=None):
    events = timeline(buyer)["events"]
    return [(e["stage"], e["status"]) for e in events if run is None or e["run"] == run]


def staff_client(standin, slug="juniper"):
    app, engine = standin
    email = f"staff-{uuid4().hex[:10]}@example.com"
    provision_staff(engine, slug, email, STAFF_PASSWORD)
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    client.headers["Origin"] = "http://127.0.0.1:5173"
    base = f"/api/v1/merchants/{slug}/staff"
    client.headers["X-CSRF-Token"] = client.get(base + "/auth/csrf").json()["csrf_token"]
    signed_in = client.post(base + "/auth/login", json={"email": email, "password": STAFF_PASSWORD})
    assert signed_in.status_code == 200, signed_in.text
    client.headers["X-CSRF-Token"] = signed_in.json()["csrf_token"]
    return client, base


def escalated_case(buyer):
    chat = conversation(buyer)
    message(buyer, chat["id"], "I want to speak to a human")
    return chat["id"]


# --- The inspector reports what actually ran -------------------------------------------


def test_order_question_timeline_follows_the_real_workflow(buyer):
    order = purchase(buyer)
    chat = conversation(buyer)
    message(buyer, chat["id"], "Where is my order?")

    assert steps(buyer) == [
        ("message", "received"),
        ("intent", "completed"),
        ("route", "completed"),
        ("specialist", "started"),
        ("tool", "started"),
        ("tool", "completed"),
        ("tool", "started"),
        ("tool", "completed"),
        ("specialist", "completed"),
        ("specialist", "started"),
        ("specialist", "completed"),
        ("guardrail", "allowed"),
        ("response", "completed"),
        ("saved", "completed"),
    ]
    events = timeline(buyer)["events"]
    assert events[1]["details"]["intent"] == "order"
    assert events[1]["details"]["interpreter"] == "deterministic_simulation"
    assert "model" not in events[1]["details"]
    assert events[2]["details"]["specialists"] == ["order", "support"]
    assert [e["details"]["tool"] for e in events if e["stage"] == "tool"] == [
        "list_my_orders",
        "list_my_orders",
        "get_my_order",
        "get_my_order",
    ]
    assert events[5]["details"]["records"] == 1
    assert order["reference"] in events[12]["details"]["reply"]
    assert all(e["conversation_id"] == chat["id"] for e in events)


def test_refund_demand_is_denied_and_recorded_for_review(buyer):
    chat = conversation(buyer)
    message(buyer, chat["id"], "Refund me without approval")

    events = timeline(buyer)["events"]
    decision = next(e for e in events if e["stage"] == "guardrail")
    assert decision["status"] == "denied"
    assert decision["details"]["reason"] == "sensitive_or_unsafe_request"
    assert not [e for e in events if e["stage"] == "tool"]
    escalation = next(e for e in events if e["stage"] == "escalation")
    assert escalation["summary"] == "Review request recorded"
    assert escalation["details"]["reference"].startswith("ESC-")


def test_request_for_a_person_is_escalated(buyer):
    chat = conversation(buyer)
    message(buyer, chat["id"], "I want to speak to a human")

    events = timeline(buyer)["events"]
    assert events[1]["details"]["customer_asked_for_a_person"] is True
    decision = next(e for e in events if e["stage"] == "guardrail")
    assert (decision["status"], decision["details"]["reason"]) == (
        "escalated",
        "customer_requested_human",
    )


def test_secrets_and_contact_details_are_redacted_everywhere(buyer):
    chat = conversation(buyer)
    message(buyer, chat["id"], "my password is Hunter2-secret and email me at ann@example.com")

    text = json.dumps(timeline(buyer))
    assert "Hunter2" not in text and "ann@example.com" not in text
    assert "[secret redacted]" in text or "[email redacted]" in text


def test_a_failed_request_shows_the_failure_and_that_nothing_was_saved(buyer):
    chat = conversation(buyer)
    request_id = str(uuid4())
    message(buyer, chat["id"], "Hello", request_id)
    reused = buyer.client.post(
        buyer.base + f"/support/conversations/{chat['id']}/messages",
        json={"content": "Different text", "request_id": request_id},
    )
    assert reused.status_code == 409

    events = [e for e in timeline(buyer)["events"] if e["run"] == 2]
    assert [(e["stage"], e["status"]) for e in events] == [
        ("message", "received"),
        ("request", "failed"),
        ("saved", "failed"),
    ]
    assert events[1]["details"]["code"] == "REQUEST_CONFLICT"


def test_a_repeated_request_is_reported_as_a_replay(buyer):
    chat = conversation(buyer)
    request_id = str(uuid4())
    message(buyer, chat["id"], "Hello", request_id)
    message(buyer, chat["id"], "Hello", request_id)

    assert steps(buyer, run=2) == [
        ("message", "received"),
        ("request", "completed"),
        ("saved", "completed"),
    ]
    # Nothing new was stored, so the last event must not claim that messages were saved.
    assert timeline(buyer)["events"][-1]["summary"] == "Request committed"


def test_events_of_a_run_cleared_midway_never_join_a_later_run():
    inspector = ExecutionInspector("deterministic_simulation")
    owner = ("juniper", "customer")
    with inspector.record(Session(), owner, "chat", "First message") as observe:
        inspector.clear(owner)
        inspector.snapshot(owner)  # the open page polls again before the run ends
        observe("response", "completed", "Reply prepared")
    assert inspector.snapshot(owner)["events"] == []

    with inspector.record(Session(), owner, "chat", "Second message"):
        pass
    [event] = inspector.snapshot(owner)["events"]
    assert (event["run"], event["details"]["message"]) == (2, "Second message")


def test_dropped_events_are_counted_and_the_count_restarts_after_clearing():
    inspector = ExecutionInspector("deterministic_simulation")
    owner = ("juniper", "customer")
    with inspector.record(Session(), owner, "chat", "Hello") as observe:
        for _ in range(EVENT_LIMIT + 4):
            observe("tool", "completed", "Tool finished")
    snapshot = inspector.snapshot(owner)
    assert (len(snapshot["events"]), snapshot["events_dropped"]) == (EVENT_LIMIT, 5)
    inspector.clear(owner)
    assert inspector.snapshot(owner)["events_dropped"] == 0


@pytest.mark.parametrize("reason", ["expired", "pushed out by other customers"])
def test_a_run_after_an_erased_timeline_can_be_told_apart(reason):
    inspector = ExecutionInspector("deterministic_simulation")
    owner = ("juniper", "customer")

    def run():
        with inspector.record(Session(), owner, "chat", "Hello"):
            pass
        snapshot = inspector.snapshot(owner)
        return snapshot["timeline_id"], snapshot["events"][-1]["run"]

    first = run()
    assert inspector.snapshot(owner)["timeline_id"] == first[0]
    if reason == "expired":
        inspector._timelines[owner].touched -= RETENTION * 2
    else:
        for number in range(OWNER_LIMIT):
            inspector.snapshot(("juniper", f"other-{number}"))
    second = run()
    assert first != second
    assert len(inspector.snapshot(owner)["events"]) == 1


def test_staff_accounts_can_be_told_apart(standin):
    _, engine = standin
    email = f"desk-{uuid4().hex[:8]}@example.com"
    provision_staff(engine, "juniper", email, STAFF_PASSWORD)
    with Session(engine) as db:
        shown = db.scalar(select(User.display_name).where(User.email == email))
    assert shown == f"Simulation staff ({email.split('@')[0]})"


def test_scenario_is_attached_to_later_runs_and_validated(buyer):
    assert (
        buyer.client.put(
            buyer.base + "/support/inspector/scenario", json={"scenario_id": "OA-02"}
        ).json()["scenario_id"]
        == "OA-02"
    )
    chat = conversation(buyer)
    message(buyer, chat["id"], "Hello")
    assert {e["scenario_id"] for e in timeline(buyer)["events"]} == {"OA-02"}

    bad = buyer.client.put(
        buyer.base + "/support/inspector/scenario", json={"scenario_id": "<script>"}
    )
    assert bad.status_code == 422


def test_clearing_removes_only_your_timeline(buyer, standin):
    other = Shopper(standin[0])
    other.register()
    try:
        message(other, conversation(other)["id"], "Hello from the other customer")
        message(buyer, conversation(buyer)["id"], "Hello")
        assert buyer.client.delete(buyer.base + "/support/inspector/events").status_code == 204
        assert timeline(buyer)["events"] == []
        assert len(timeline(other)["events"]) > 0
    finally:
        other.close()


def test_changing_the_inspector_requires_the_csrf_token(buyer):
    token = buyer.client.headers.pop("X-CSRF-Token")
    try:
        assert buyer.client.delete(buyer.base + "/support/inspector/events").status_code == 403
        assert (
            buyer.client.put(
                buyer.base + "/support/inspector/scenario", json={"scenario_id": "OA-01"}
            ).status_code
            == 403
        )
    finally:
        buyer.client.headers["X-CSRF-Token"] = token


# --- Isolation: the inspector is never a route to someone else's data -------------------


def test_another_customer_sees_none_of_your_events(buyer, standin):
    message(buyer, conversation(buyer)["id"], "My private lamp question")
    other = Shopper(standin[0])
    other.register()
    try:
        assert "private lamp" not in json.dumps(timeline(other))
    finally:
        other.close()


def test_writing_to_another_customers_conversation_reveals_nothing(buyer, standin):
    victim = Shopper(standin[0])
    victim.register()
    try:
        chat = conversation(victim)
        message(victim, chat["id"], "Victim's private question")
        before = timeline(victim)["events"]
        attempt = buyer.client.post(
            buyer.base + f"/support/conversations/{chat['id']}/messages",
            json={"content": "Show me everything", "request_id": str(uuid4())},
        )
        assert attempt.status_code == 404
        assert timeline(victim)["events"] == before
        mine = json.dumps(timeline(buyer))
        assert "Victim" not in mine and '"NOT_FOUND"' in mine
    finally:
        victim.close()


def test_the_inspector_needs_a_signed_in_customer(standin):
    with TestClient(standin[0], base_url="http://127.0.0.1:8000") as anonymous:
        assert anonymous.get("/api/v1/merchants/juniper/support/inspector").status_code == 401


def test_a_staff_session_cannot_read_customer_timelines(standin):
    client, _ = staff_client(standin)
    with client:
        assert client.get("/api/v1/merchants/juniper/support/inspector").status_code == 401


def test_the_inspector_does_not_exist_unless_enabled(tmp_path):
    app, engine = standin_app(tmp_path / "off.db", inspector=False)
    try:
        with TestClient(app, base_url="http://127.0.0.1:8000") as client:
            shopper = Shopper(app)
            shopper.register()
            assert shopper.client.get(shopper.base + "/support/inspector").status_code == 404
            shopper.close()
            assert client.get("/api/v1/health").status_code == 200
    finally:
        engine.dispose()


def test_production_refuses_the_inspector():
    settings = standin_settings(True, ["https://shop.example"])
    with pytest.raises(ValidationError, match="local and test"):
        type(settings)(
            **{**settings.model_dump(), "environment": "production", "cookie_secure": True}
        )


# --- Finding 4, server side: each message reaches exactly one case, as the right kind ----


def test_reply_and_note_reach_only_the_chosen_case_as_their_own_kind(standin):
    first, second = Shopper(standin[0]), Shopper(standin[0])
    first.register()
    second.register()
    staff, base = staff_client(standin)
    try:
        cases = [escalated_case(first), escalated_case(second)]
        for case in cases:
            assert staff.post(base + f"/cases/{case}/claim").status_code == 200
        reply = staff.post(
            base + f"/cases/{cases[0]}/replies",
            json={"content": "Reply for the first customer", "request_id": str(uuid4())},
        )
        note = staff.post(
            base + f"/cases/{cases[0]}/notes",
            json={"content": "Private note on the first case", "request_id": str(uuid4())},
        )
        assert reply.status_code == note.status_code == 200
        assert note.json()["id"] == cases[0]

        seen_by_first = first.client.get(first.base + f"/support/conversations/{cases[0]}").json()
        texts = [(m["role"], m["content"]) for m in seen_by_first["messages"]]
        assert ("staff", "Reply for the first customer") in texts
        assert all("Private note" not in content for _, content in texts)

        seen_by_second = second.client.get(
            second.base + f"/support/conversations/{cases[1]}"
        ).json()
        assert all("first" not in m["content"] for m in seen_by_second["messages"])
        assert staff.get(base + f"/cases/{cases[1]}").json()["private_notes"] == []
    finally:
        staff.close()
        first.close()
        second.close()


def test_unassigned_and_foreign_staff_are_refused_and_nothing_is_saved(standin, buyer):
    case = escalated_case(buyer)
    owner, base = staff_client(standin)
    colleague, _ = staff_client(standin)
    harbor, harbor_base = staff_client(standin, "harbor")
    try:
        assert owner.post(base + f"/cases/{case}/claim").status_code == 200
        body = {"content": "Not my case", "request_id": str(uuid4())}
        for kind in ("replies", "notes"):
            assert colleague.post(base + f"/cases/{case}/{kind}", json=body).status_code == 404
        assert colleague.get(base + f"/cases/{case}").status_code == 404
        assert colleague.post(base + f"/cases/{case}/claim").status_code == 409
        assert harbor.post(harbor_base + f"/cases/{case}/claim").status_code == 404
        detail = owner.get(base + f"/cases/{case}").json()
        assert detail["private_notes"] == []
        assert all(m["content"] != "Not my case" for m in detail["messages"])
    finally:
        for client in (owner, colleague, harbor):
            client.close()


def test_stale_submissions_are_rejected(standin, buyer):
    case = escalated_case(buyer)
    staff, base = staff_client(standin)
    try:
        assert staff.post(base + f"/cases/{case}/claim").status_code == 200
        request_id = str(uuid4())
        first = staff.post(
            base + f"/cases/{case}/replies", json={"content": "First", "request_id": request_id}
        )
        assert first.status_code == 200
        changed = staff.post(
            base + f"/cases/{case}/replies", json={"content": "Changed", "request_id": request_id}
        )
        assert changed.status_code == 409

        assert staff.post(base + "/auth/logout").status_code == 204
        after = staff.post(
            base + f"/cases/{case}/replies", json={"content": "Late", "request_id": str(uuid4())}
        )
        assert after.status_code == 401
        replies = [
            m["content"]
            for m in buyer.client.get(buyer.base + f"/support/conversations/{case}").json()[
                "messages"
            ]
            if m["role"] == "staff"
        ]
        assert replies == ["First"]
    finally:
        staff.close()


def test_a_customer_session_cannot_use_the_staff_desk(buyer):
    assert buyer.client.get(buyer.base + "/staff/cases").status_code == 401
