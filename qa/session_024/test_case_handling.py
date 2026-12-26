"""Session 024: a person takes a chat over, asks for more, and hands it back. SQLite stand-in."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from retail import support
from retail.cli import scoped_merchant, set_manager_access
from retail.models import AuditEvent, CustomerMessage, Merchant, User
from retail.privacy import cleanup_merchant
from retail.support import question_for_model
from retail.support_models import AgentRun, SupportConversation, SupportEscalation
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from qa.session_005.standin import standin_settings
from qa.session_012.test_shop_separation_and_takeover import (  # noqa: F401
    listed,
    shop,
    switch_off,
    waiting_case,
)


class Case:
    def __init__(self, shop):  # noqa: F811
        self.engine, customer, self.staff = shop
        self.customer = customer()
        self.chat = waiting_case(self.customer)
        self.desk = self.staff("desk")
        self.url = f"{self.desk.cases}/{self.chat}"

    def claim(self):
        assert self.desk.post(self.url + "/claim").status_code == 200

    def staff_says(self, path, text="Which colour did you order?"):
        body = {"content": text, "request_id": str(uuid4())}
        return self.desk.post(f"{self.url}/{path}", json=body)

    def write(self, text, request_id=None):
        reply = self.customer.client.post(
            f"{self.customer.base}/support/conversations/{self.chat}/messages",
            json={"content": text, "request_id": request_id or str(uuid4())},
        )
        assert reply.status_code == 200, reply.text
        return reply.json()

    def handling(self):
        return listed(self.desk, self.chat)["handling"]

    def runs(self):
        with Session(self.engine) as db:
            return db.scalar(select(func.count()).select_from(AgentRun))


@pytest.fixture
def case(shop):  # noqa: F811
    return Case(shop)


def roles(chat):
    return [message["role"] for message in chat["messages"]]


def test_the_assistant_answers_until_a_person_claims_the_case(case):
    assert roles(case.write("What is the returns policy?"))[-1] == "assistant"
    case.claim()
    before = case.runs()
    chat = case.write("Cancel my order and refund me")
    assert roles(chat)[-1] == "customer"
    assert (chat["handling"], chat["status"]) == ("person", "escalated")
    assert case.runs() == before
    seen = case.desk.get(case.url).json()["messages"][-1]
    assert (seen["role"], seen["content"]) == ("customer", "Cancel my order and refund me")


def test_a_repeated_message_to_a_person_is_saved_once(case):
    case.claim()
    same = str(uuid4())
    first = case.write("It is the blue one.", same)
    assert case.write("It is the blue one.", same)["messages"] == first["messages"]


def test_no_model_is_asked_while_a_person_handles_the_chat(case):
    def question():
        with Session(case.engine) as db:
            chat = db.get(SupportConversation, case.chat)
            customer = db.get(User, chat.customer_id)
            merchant = db.get(Merchant, chat.merchant_id)
            return question_for_model(
                db, merchant, customer, chat.id, "Where is it?", str(uuid4()), settings
            )

    settings = standin_settings(False, ["http://127.0.0.1:5173"])
    assert question() is not None
    case.claim()
    assert question() is None


def test_a_question_waits_for_the_customer_and_clears_with_the_answer(case):
    case.claim()
    asked = case.staff_says("questions")
    assert (asked.status_code, asked.json()["handling"]) == (200, "waiting_for_customer")
    assert roles(asked.json())[-1] == "staff"
    assert case.handling() == "waiting_for_customer"
    with Session(case.engine) as db:
        subjects = db.scalars(select(CustomerMessage.subject)).all()
    assert subjects == ["The shop team has a question for you"]
    assert case.write("The blue one.")["handling"] == "person"
    assert case.handling() == "person"


def test_a_private_note_changes_nothing_for_the_customer(case):
    case.claim()
    case.staff_says("questions")
    assert case.staff_says("notes", "Called the courier.").json()["handling"] == (
        "waiting_for_customer"
    )


def test_a_colleague_who_takes_over_still_waits_for_the_answer(case):
    case.claim()
    case.staff_says("questions")
    colleague = case.staff("colleague")
    switch_off(case.engine, case.desk)
    assert colleague.post(f"{colleague.cases}/{case.chat}/claim").status_code == 200
    assert listed(colleague, case.chat)["handling"] == "waiting_for_customer"


def test_after_the_hand_back_the_assistant_answers_and_the_person_can_return(case):
    case.claim()
    case.staff_says("replies", "Hello, I am here.")
    for _ in range(2):
        back = case.desk.post(case.url + "/hand-back")
        assert (back.status_code, back.json()["handling"]) == (200, "assistant")
    with Session(case.engine) as db:
        events = select(func.count()).where(AuditEvent.event == "support.case_handed_back")
        assert db.scalar(events) == 1
    chat = case.write("Where is my order?")
    assert (roles(chat)[-1], chat["handling"]) == ("assistant", "assistant")
    assert listed(case.desk, case.chat)["assigned_to_me"] is True
    assert case.staff_says("replies", "Hello again.").json()["handling"] == "person"
    assert roles(case.write("Thank you."))[-1] == "customer"


def test_asking_for_a_person_after_the_hand_back_brings_the_person_back(case):
    case.claim()
    case.staff_says("replies", "Hello, I am here.")
    case.desk.post(case.url + "/hand-back")
    assert case.write("I want to speak to a human")["handling"] == "person"
    assert roles(case.write("Are you there?"))[-1] == "customer"


def test_any_new_review_request_brings_the_person_back(case):
    case.claim()
    case.staff_says("replies", "Hello, I am here.")
    case.desk.post(case.url + "/hand-back")
    # This practice shop has no returns text, so the assistant asks for a person.
    assert case.write("What is the returns policy?")["handling"] == "person"
    row = listed(case.desk, case.chat)
    assert (row["handling"], row["reason"]) == ("person", "policy_unavailable")
    assert row["waiting_since"]


def test_a_customer_who_asked_for_a_person_gets_one_before_the_hand_back(case):
    """The assistant wrote last, to say that the request is recorded. That is not an answer."""
    case.claim()
    for _ in range(2):
        refused = case.desk.post(case.url + "/hand-back")
        assert (refused.status_code, refused.json()["error"]["code"]) == (409, "CUSTOMER_WAITING")
        assert listed(case.desk, case.chat)["waiting_since"]
        case.staff_says("replies", "Hello, I am here.")
        assert case.desk.post(case.url + "/hand-back").status_code == 200
        assert case.write("I want to speak to a human")["handling"] == "person"


def test_a_chat_with_an_unanswered_message_is_not_handed_back(case):
    case.claim()
    case.write("It is the blue one.")
    case.staff_says("notes", "Looking into it.")
    refused = case.desk.post(case.url + "/hand-back")
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "CUSTOMER_WAITING")
    assert case.handling() == "person"
    case.staff_says("replies", "Thank you, it is on its way.")
    assert case.desk.post(case.url + "/hand-back").status_code == 200


def test_the_list_shows_who_waits_for_a_person(case):
    def waiting():
        return listed(case.desk, case.chat)["waiting_since"]

    assert waiting() is None
    case.claim()
    first = waiting()
    assert first is not None
    case.staff_says("replies", "Hello, I am here.")
    assert waiting() is None
    case.write("Good, thank you.")
    assert waiting() > first
    case.staff_says("questions")
    assert waiting() is None


def test_a_manager_sees_and_takes_over_the_case_of_a_working_colleague(case):
    case.claim()
    case.write("Is anyone there?")
    boss = case.staff("boss")
    assert listed(boss, case.chat) is None
    set_manager_access(case.engine, "juniper", boss.email, True)
    row = listed(boss, case.chat)
    assert (row["assigned_to_me"], row["with_colleague"]) == (False, True)
    assert row["waiting_since"]
    assert boss.get(f"{boss.cases}/{case.chat}").status_code == 404
    assert boss.post(f"{boss.cases}/{case.chat}/claim").status_code == 200
    row = listed(boss, case.chat)
    assert (row["assigned_to_me"], row["with_colleague"], row["handling"]) == (
        True,
        False,
        "person",
    )
    assert case.staff_says("replies", "Still here.").status_code == 404
    with Session(case.engine) as db:
        taken = select(AuditEvent.actor_id).where(AuditEvent.event == "support.case_taken_over")
        assert db.scalars(taken).all() == [boss.user_id]


def test_the_other_button_does_not_send_the_same_words_again(case):
    case.claim()
    body = {"content": "Which colour?", "request_id": str(uuid4())}
    assert case.desk.post(case.url + "/replies", json=body).status_code == 200
    again = case.desk.post(case.url + "/questions", json=body)
    assert (again.status_code, again.json()["error"]["code"]) == (409, "REQUEST_CONFLICT")
    assert case.desk.post(case.url + "/replies", json=body).status_code == 200
    assert roles(case.desk.get(case.url).json()).count("staff") == 1


def test_no_model_is_asked_inside_the_saving_step(case, monkeypatch):
    """The first step saw a person on the chat, who handed it back before the second step."""

    def asked(*_):
        raise AssertionError("A model was asked while the database was held.")

    model = SimpleNamespace(mode="openai_mock", classify=asked, telemetry=dict)
    app = case.customer.client.app
    runtime = SimpleNamespace(mode=model.mode, new_provider=lambda _redactor: model)
    monkeypatch.setattr(app.state, "model_runtime", runtime)
    monkeypatch.setattr(support, "question_for_model", lambda *_: None)
    assert roles(case.write("Good morning"))[-1] == "assistant"


def test_a_review_request_is_kept_until_90_days_after_the_last_message(case):
    case.claim()
    now = datetime.now(UTC)

    def clean_up(last_message_days):
        with Session(case.engine) as db, db.begin():
            db.execute(update(SupportEscalation).values(created_at=now - timedelta(days=200)))
            last = now - timedelta(days=last_message_days)
            db.execute(update(SupportConversation).values(updated_at=last))
            return cleanup_merchant(db, scoped_merchant(db, "juniper"))

    assert clean_up(89)["support_escalations_deleted"] == 0
    assert listed(case.desk, case.chat)["status"] == "escalated"
    assert case.staff_says("replies", "Still working on it.").status_code == 200
    assert clean_up(91)["support_escalations_deleted"] == 1
    assert listed(case.desk, case.chat) is None


@pytest.mark.parametrize("path", ["questions", "hand-back"])
def test_only_the_person_on_the_case_can_do_this(case, path):
    case.claim()
    stranger = case.staff("stranger")
    body = {"content": "Text.", "request_id": str(uuid4())} if path == "questions" else None
    assert stranger.post(f"{case.url}/{path}", json=body).status_code == 404
