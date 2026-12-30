"""Defects fixed in Session 010, milestone B. SQLite stand-in, mock models only.

Run:  backend/.venv/Scripts/python.exe -B -X utf8 -m pytest -p no:cacheprovider -q qa/session_010
"""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from retail.agents import requests_human_review
from retail.cli import scoped_merchant
from retail.database import refuse_account_without_row_rules
from retail.errors import ModelProviderError
from retail.support import cleanup_support, redact_message
from retail.support_models import AgentRun, SupportConversation, SupportMessage
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from qa.milestone_1.conftest import Shopper
from qa.milestone_2.test_support_security import conversation, message
from qa.session_005.standin import provision_staff, standin_app


@pytest.fixture
def standin(tmp_path):
    app, engine = standin_app(tmp_path / "defects.db", inspector=False)
    with TestClient(app):
        yield app, engine
    engine.dispose()


@pytest.fixture
def buyer(standin):
    shopper = Shopper(standin[0])
    shopper.register()
    yield shopper
    shopper.close()


class Model:
    """A mock model. It runs `during` while it "thinks", as a slow real one would."""

    mode = "openai_mock"

    def __init__(self, answer="general", during=lambda: None):
        self.answer, self.during, self.calls = answer, during, 0

    def classify(self, message, previous_intent=None):
        self.calls += 1
        self.during()
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def telemetry(self):
        failed = isinstance(self.answer, Exception)
        return {
            "status": "failed" if failed else "completed",
            "paid_api_calls": 0,
            "model_reported": None,
        }


@pytest.fixture
def use_model(standin):
    original = standin[0].state.model_runtime

    def use(model):
        standin[0].state.model_runtime = SimpleNamespace(
            mode=model.mode, new_provider=lambda redactor: model
        )
        return model

    yield use
    standin[0].state.model_runtime = original


# --- E3: nothing is locked while a model thinks -----------------------------------------


def post(buyer, chat, text, key=None):
    return buyer.client.post(
        buyer.base + f"/support/conversations/{chat['id']}/messages",
        json={"content": text, "request_id": key or str(uuid4())},
    )


def count(engine, model):
    with Session(engine) as db:
        return db.scalar(select(func.count()).select_from(model))


def test_the_customer_can_do_other_things_while_the_model_thinks(standin, buyer, use_model):
    chat = conversation(buyer)
    renamed = []
    use_model(
        Model(
            during=lambda: renamed.append(
                buyer.client.patch(
                    buyer.base + "/account", json={"display_name": "Changed meanwhile"}
                ).status_code
            )
        )
    )
    assert post(buyer, chat, "Good morning").status_code == 200
    assert renamed == [200]


def test_a_sign_out_while_the_model_thinks_saves_nothing(standin, buyer, use_model):
    chat = conversation(buyer)
    use_model(Model(during=lambda: buyer.client.post(buyer.base + "/auth/logout")))
    assert post(buyer, chat, "Good morning").status_code == 401
    assert count(standin[1], SupportMessage) == 0


def test_a_repeated_request_never_reaches_the_model_again(standin, buyer, use_model):
    chat, key = conversation(buyer), str(uuid4())
    model = use_model(Model())
    first = post(buyer, chat, "Good morning", key)
    again = post(buyer, chat, "Good morning", key)
    assert first.status_code == again.status_code == 200
    assert first.json()["messages"] == again.json()["messages"]
    assert model.calls == 1
    assert count(standin[1], SupportMessage) == 2


def test_the_same_request_sent_twice_at_once_costs_one_call(standin, buyer, use_model):
    chat, key = conversation(buyer), str(uuid4())
    model = Model()
    inner = []

    def send_again():
        if not inner:
            inner.append(None)
            inner[0] = post(buyer, chat, "Good morning", key).status_code

    model.during = send_again
    use_model(model)
    assert post(buyer, chat, "Good morning", key).status_code == 200
    # 503 keeps the draft locked on the page, with "Retry same message".
    assert inner == [503]
    assert model.calls == 1
    assert post(buyer, chat, "Good morning", key).status_code == 200
    assert model.calls == 1
    assert count(standin[1], SupportMessage) == 2
    assert count(standin[1], AgentRun) == 1


@pytest.mark.parametrize("who", ["another customer", "no CSRF token", "closed chat"])
def test_a_refused_message_never_reaches_the_model(standin, buyer, use_model, who):
    chat = conversation(buyer)
    model = use_model(Model())
    sender = buyer
    if who == "another customer":
        sender = Shopper(standin[0])
        sender.register()
    elif who == "no CSRF token":
        del buyer.client.headers["X-CSRF-Token"]
    else:
        with Session(standin[1]) as db, db.begin():
            db.execute(update(SupportConversation).values(status="closed"))
    answer = post(sender, chat, "Good morning")
    assert (
        answer.status_code
        == {
            "another customer": 404,
            "no CSRF token": 403,
            "closed chat": 409,
        }[who]
    )
    assert model.calls == 0
    if sender is not buyer:
        sender.close()


def test_asking_for_a_person_still_bypasses_the_model(buyer, use_model):
    model = use_model(Model())
    detail = message(buyer, conversation(buyer)["id"], "I want to speak to a human")
    assert detail["status"] == "escalated"
    assert model.calls == 0


def test_the_time_of_the_model_is_recorded(standin, buyer, use_model):
    use_model(Model())
    message(buyer, conversation(buyer)["id"], "Good morning")
    with Session(standin[1]) as db:
        trace = db.scalar(select(AgentRun)).trace
    assert trace["provider"]["duration_ms"] >= 0


def test_a_model_failure_is_still_saved_for_review(buyer, use_model):
    use_model(Model(ModelProviderError("model_unavailable")))
    detail = message(buyer, conversation(buyer)["id"], "Good morning")
    assert "could not understand that well enough" in detail["messages"][-1]["content"]
    assert detail["status"] == "escalated"


# --- A15: the database account must obey the row rules ----------------------------------


def account(unprotected, dialect="postgresql"):
    return SimpleNamespace(
        dialect=SimpleNamespace(name=dialect), scalar=lambda statement: unprotected
    )


def test_an_account_that_bypasses_row_rules_is_refused():
    with pytest.raises(RuntimeError, match="row rules"):
        refuse_account_without_row_rules(account(True))
    refuse_account_without_row_rules(account(False))


def test_the_check_is_only_for_postgresql(standin):
    with standin[1].connect() as connection:
        refuse_account_without_row_rules(connection)


# --- A16: cleanup -----------------------------------------------------------------------


def test_cleanup_reports_an_expired_chat_only_once(standin, buyer):
    conversation(buyer)
    later = datetime.now(UTC) + timedelta(days=91)
    counts = []
    for _ in range(2):
        with Session(standin[1]) as db, db.begin():
            merchant = scoped_merchant(db, "juniper")
            counts.append(cleanup_support(db, merchant, later)["conversations_closed"])
    assert counts == [1, 0]


# --- F1-18: more ways to ask for a person ------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "contact customer service",
        "How do I contact a human?",
        "Please ask a manager to call me",
        "I want to escalate this",
        "Escalate my case",
        "My order is not here can I talk to a human",
        "I want to contact support",
        "how do I reach a human",
    ],
)
def test_the_remaining_requests_for_a_person_are_understood(text):
    assert requests_human_review(text)


@pytest.mark.parametrize(
    "text",
    [
        "Can I not talk to a human",
        "I do not want to escalate this",
        "The courier will contact me",
        "My contact person moved",
        "Do not contact customer service for me",
        "Ask the courier to call me",
    ],
)
def test_similar_sentences_are_not_a_request(text):
    assert not requests_human_review(text)


def test_an_unclear_message_says_how_to_reach_a_person(buyer):
    reply = message(buyer, conversation(buyer)["id"], "Good morning")["messages"][-1]["content"]
    assert "To reach a person, write: I want to speak to a person." in reply


# --- F1-19: numbers that are not a card -------------------------------------------------


def test_a_list_of_numbers_is_not_a_card():
    text = "I looked at 1200, 1300, 1400, 1500 in the catalogue"
    assert redact_message(text) == text


# --- A8: staff can see why a case needs a person ----------------------------------------


def test_the_staff_list_says_why_each_case_needs_a_person(standin, buyer):
    first, second = conversation(buyer), conversation(buyer)
    message(buyer, first["id"], "I want to speak to a human")
    message(buyer, second["id"], "Refund me now")
    email = f"staff-{uuid4().hex[:8]}@example.com"
    provision_staff(standin[1], "juniper", email, "Fictional-standin-staff-9")
    base = "/api/v1/merchants/juniper/staff"
    with TestClient(standin[0], base_url="http://127.0.0.1:8000") as desk:
        desk.headers["Origin"] = "http://127.0.0.1:5173"
        desk.headers["X-CSRF-Token"] = desk.get(base + "/auth/csrf").json()["csrf_token"]
        credentials = {"email": email, "password": "Fictional-standin-staff-9"}
        assert desk.post(base + "/auth/login", json=credentials).status_code == 200
        cases = desk.get(base + "/cases").json()["cases"]
    assert {case["conversation_id"]: case["reason"] for case in cases} == {
        first["id"]: "customer_requested_human",
        second["id"]: "sensitive_or_unsafe_request",
    }
