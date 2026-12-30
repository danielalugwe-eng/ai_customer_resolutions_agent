"""Session 025: the assistant is kind, short and honest, on the SQLite stand-in."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from qa.milestone_1.conftest import Shopper
from qa.milestone_2.test_support_security import conversation, message, purchase
from qa.session_005.standin import standin_app
from qa.session_021.test_refund_doors import Staff, shop  # noqa: F401
from qa.session_024.test_chat_item_actions import ask as ask_chat
from qa.session_024.test_item_refunds import asker, case  # noqa: F401
from qa.session_024.test_item_return import mark_delivered

ROBOTIC = ("verified order", "investigat", "deterministic", "owned order", "not been determined")


@pytest.fixture(scope="module")
def chat(tmp_path_factory):
    app, engine = standin_app(tmp_path_factory.mktemp("tone") / "tone.db", inspector=False)
    with TestClient(app):
        buyer = Shopper(app)
        buyer.register()
        order = purchase(buyer)

        def ask(text):
            return message(buyer, conversation(buyer)["id"], text)["messages"][-1]["content"]

        yield ask, order
        buyer.close()
    engine.dispose()


def test_a_reply_never_denies_a_refund_it_cannot_see(chat):
    ask, order = chat
    for text in ("Where is my refund for {}?", "Was {} paid?", "I want to return {}"):
        reply = ask(text.format(order["reference"]))
        assert "I cannot see refunds here" in reply, reply
        assert "no refund" not in reply.casefold(), reply
        assert "not issued a refund" not in reply, reply


@pytest.mark.parametrize(
    ("question", "kind_words", "facts"),
    [
        ("Hello", "I am happy to help.", ["To reach a person"]),
        ("I am unhappy with my purchase.", "I am sorry about the trouble", ["To reach a person"]),
        ("Where is my order?", "Your order ", ["is processing", "confirmed delivery date"]),
        ("I want a refund now", "I am sorry", ["cannot issue refunds", "Nothing has been changed"]),
        ("I received the wrong size", "I am sorry the size is not right.", ["What size"]),
        ("What is your returns policy?", "I am sorry", ["A person needs to check"]),
        ("I want to speak to a human", "Of course.", ["No person has been notified yet"]),
    ],
)
def test_replies_are_kind_plain_and_keep_the_facts(chat, question, kind_words, facts):
    reply = chat[0](question)
    assert kind_words in reply, reply
    assert all(fact in reply for fact in facts), reply
    assert not any(word in reply.casefold() for word in ROBOTIC), reply
    assert max(len(part.split()) for part in reply.split("\n\n")) <= 45, reply


@pytest.mark.parametrize("paid", [False, True])
def test_the_whole_reply_never_denies_an_approved_return_or_a_paid_refund(case, asker, paid):  # noqa: F811
    mark_delivered(case.engine, case.order_id, datetime.now(UTC))
    assert case.give_back(case.first).status_code == 200
    if paid:
        refund_id = case.refund_item(asker, case.first).json()["refund_id"]
        assert Staff(case.app, "manager").check(refund_id).status_code == 200
        assert Staff(case.app, "payer").pay(refund_id).status_code == 200
    for text in ("Where is my refund for {}?", "I want to return {}"):
        _, chat = ask_chat(case.shopper, text.format(case.reference))
        reply = chat["messages"][-1]["content"]
        assert "return approved" in reply, reply
        assert "this message has not approved or changed anything" in reply, reply
        assert "nothing has been approved" not in reply.casefold(), reply


@pytest.mark.parametrize(
    ("text", "sorry"),
    [
        ("I have no complaints, thank you", False),
        ("I am not upset, just asking", False),
        ("I'm not angry, only curious", False),
        ("This isn't a complaint", False),
        ("I am not happy with this", True),
        ("I am really upset", True),
        ("I want to complain", True),
    ],
)
def test_only_an_unhappy_customer_gets_an_apology(chat, text, sorry):
    assert ("I am sorry about the trouble" in chat[0](text)) is sorry


def test_a_policy_question_gets_the_policy_answer_first(chat):
    reply = chat[0]("What is your returns policy?")
    assert reply.startswith("I am sorry, I do not have a confirmed returns policy"), reply
    assert reply.count("I do not have a confirmed returns policy") == 1, reply


def test_a_size_the_customer_reports_is_not_stated_as_a_fact(chat):
    ask, order = chat
    reply = ask(f"I received the wrong size for {order['reference']}. I got EU 43")
    assert "You told us you received size" in reply, reply
