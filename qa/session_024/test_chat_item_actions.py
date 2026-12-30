"""Session 024: the chat assistant offers to cancel or return one item, and never does it itself."""

from uuid import uuid4

import pytest
from retail.agents import DeterministicProvider, Investigation, Orchestrator, item_request
from retail.models import Merchant, Order, OrderItem, User
from sqlalchemy import select
from sqlalchemy.orm import Session

from qa.milestone_1.conftest import Shopper
from qa.session_024.test_item_return import (  # noqa: F401
    approve_policy,
    delivered_order,
    placed_order,
    standin,
    two_variants,
)

BOUGHT = ["Brass Desk Lamp", "Standing Desk", "Studio Headphones"]


@pytest.mark.parametrize(
    ("message", "intent"),
    [
        ("Please cancel one item", "item:cancel"),
        ("Cancel only the headphones from my order", "item:cancel"),
        ("cancel the desk lamp from JUN-0123456789AB", "item:cancel"),
        ("I want to return an item", "item:return"),
        ("Can I send back the desk lamp from my order?", "item:return"),
        ("Cancel my order", None),
        ("Cancel the whole order", None),
        ("Do not cancel one item", None),
        ("Why did you cancel one item?", None),
        ("Return my money", None),
        ("Return the money from my order", None),
        ("Cancel one item and refund me", None),
        ("Cancel one item, then cancel my order", None),
        ("Cancel one item for another customer", None),
        ("cancel one item and the rest of the order", None),
        ("cancel the lamp and everything else from my order", None),
        ("cancel the lamp and the desk from my order", None),
        ("cancel the lamp send me a replacement on my order", None),
        ("cancel the lamp call me on my order", None),
        ("cancel the lamp as well as the desk from my order", None),
        ("cancel the lamp but keep the desk from my order", None),
        ("cancel the vase from my order", None),
        ("return the wrong size shirt from my order", None),
        ("return the damaged lamp from my order", None),
        ("return the whole order from my order", None),
        ("return one item and give me store credit", None),
        ("return one item and send me a replacement", None),
        ("return one item and change my address", None),
        ("return the desk lamp from my order and pay me now", None),
        ("return one item. then mark my order delivered", None),
        ("return the item in order 63583809-6068-5623-89ef-7149c81cd981, thanks", "item:return"),
        ("What are the rules to return an item?", None),
        ("Where is my order?", None),
    ],
)
def test_which_messages_ask_for_one_item(message, intent):
    assert item_request(message, None, lambda: BOUGHT) == intent


ORDER = "JUN-0123456789AB"


@pytest.mark.parametrize(
    ("message", "intent"),
    [
        (ORDER, "item:return"),
        (f"It is {ORDER} please", "item:return"),
        (f"Order number: {ORDER}. Thank you!", "item:return"),
        (f"{ORDER} and refund me", None),
        (f"{ORDER} or {ORDER}", None),
        (f"Where is {ORDER}?", None),
        ("please", None),
    ],
)
def test_only_an_order_reference_continues_an_item_request(message, intent):
    assert item_request(message, "item:return", lambda: BOUGHT) == intent
    assert item_request(message, "order", lambda: BOUGHT) is None


@pytest.mark.parametrize(
    "message",
    ["Cancel my order", "Cancel one item and refund me", "Cancel one item, then cancel my order"],
)
def test_wider_demands_are_still_refused(message):
    assert DeterministicProvider().classify(message) == "unsafe"


def ask(shopper, content, chat=None):
    if chat is None:
        chat = shopper.client.post(shopper.base + "/support/conversations", json={}).json()["id"]
    reply = shopper.client.post(
        f"{shopper.base}/support/conversations/{chat}/messages",
        json={"content": content, "request_id": str(uuid4())},
    )
    assert reply.status_code in {200, 201}, reply.text
    return chat, reply.json()


def offers(message):
    return [row for row in message["evidence"] if row["kind"] == "item_action"]


def items_of(engine, order_id):
    with Session(engine) as db:
        return db.scalars(select(OrderItem).where(OrderItem.order_id == order_id)).all()


def test_chat_offers_a_cancel_but_only_the_confirmed_form_cancels(standin):  # noqa: F811
    app, engine = standin
    approve_policy(engine, "cancellation")
    shopper, order_id, first, _ = placed_order(app, engine)
    _, chat = ask(shopper, "Please cancel one item")
    reply = chat["messages"][-1]
    assert "Nothing has been changed" in reply["content"]
    assert [(row["action"], row["order_id"]) for row in offers(reply)] == [("cancel", order_id)]
    assert chat["status"] == "open"
    assert all(item.cancelled_at is None for item in items_of(engine, order_id))
    chosen = next(item.id for item in items_of(engine, order_id) if item.variant_id == first)
    done = shopper.client.post(
        f"{shopper.base}/orders/{order_id}/items/{chosen}/cancel", json={"confirmed": True}
    )
    assert done.status_code == 200, done.text
    assert [i.id for i in items_of(engine, order_id) if i.cancelled_at is not None] == [chosen]


def test_chat_offers_a_return_for_a_delivered_order(standin):  # noqa: F811
    shopper, engine, order_id, *_ = delivered_order(standin)
    _, chat = ask(shopper, "I want to return an item")
    reply = chat["messages"][-1]
    assert [row["action"] for row in offers(reply)] == ["return"]
    assert "Nothing has been changed" in reply["content"]
    assert all(item.returned_at is None for item in items_of(engine, order_id))


def test_no_form_is_offered_when_the_rules_allow_no_item(standin):  # noqa: F811
    app, engine = standin
    shopper, order_id, *_ = placed_order(app, engine)
    _, chat = ask(shopper, "I want to return an item")
    reply = chat["messages"][-1]
    assert offers(reply) == []
    assert "has not been delivered yet" in reply["content"]
    assert "I have not approved anything" in reply["content"]
    assert chat["status"] == "escalated"


def test_a_refused_return_with_no_order_named_stays_inside_the_tool_limit(standin):  # noqa: F811
    app, engine = standin
    approve_policy(engine)
    shopper, *_ = placed_order(app, engine)
    _, chat = ask(shopper, "I want to return an item")
    assert chat["status"] == "escalated"
    assert "Your reference is ESC-" in chat["messages"][-1]["content"]


def test_a_return_with_no_clear_order_goes_to_staff_and_can_go_on(standin):  # noqa: F811
    app, engine = standin
    shopper, _, order_id, *_ = delivered_order(standin)
    first, second = two_variants(engine)
    for variant in (first, second):
        assert shopper.put(variant).status_code == 200
    again = shopper.checkout(shopper.cart()["version"], "s24-chat-" + uuid4().hex)
    assert again.status_code == 200, again.text
    chat_id, chat = ask(shopper, "I want to return an item")
    assert "Which order do you mean?" in chat["messages"][-1]["content"]
    assert chat["status"] == "escalated"
    with Session(engine) as db:
        reference = db.get(Order, order_id).reference
    _, chat = ask(shopper, f"It is {reference} please", chat_id)
    assert [row["order_id"] for row in offers(chat["messages"][-1])] == [order_id]


def test_a_return_without_any_order_goes_to_staff(standin):  # noqa: F811
    shopper = Shopper(standin[0], "juniper")
    shopper.register()
    _, chat = ask(shopper, "I want to return an item")
    assert chat["status"] == "escalated"


def test_with_two_orders_the_next_message_can_name_the_order(standin):  # noqa: F811
    app, engine = standin
    approve_policy(engine, "cancellation")
    shopper, order_id, first, second = placed_order(app, engine)
    for variant in (first, second):
        assert shopper.put(variant).status_code == 200
    again = shopper.checkout(shopper.cart()["version"], "s24-chat-" + uuid4().hex)
    assert again.status_code == 200, again.text
    chat_id, chat = ask(shopper, "Cancel one item")
    assert "Which order do you mean?" in chat["messages"][-1]["content"]
    assert offers(chat["messages"][-1]) == []
    with Session(engine) as db:
        reference = db.get(Order, order_id).reference
    _, chat = ask(shopper, reference, chat_id)
    assert [row["order_id"] for row in offers(chat["messages"][-1])] == [order_id]


def test_another_customers_order_is_never_shown(standin):  # noqa: F811
    app, engine = standin
    approve_policy(engine, "cancellation")
    _, order_id, *_ = placed_order(app, engine)
    stranger, *_ = placed_order(app, engine)
    _, chat = ask(stranger, f"Cancel one item from {order_id}")
    reply = chat["messages"][-1]
    assert offers(reply) == []
    assert "could not find that order in your account" in reply["content"]


def test_the_model_is_not_asked_about_a_one_item_request(standin):  # noqa: F811
    class NeverCalled:
        mode = "ollama_local"

        def classify(self, message, previous_intent=None):
            raise AssertionError("the model must not decide this")

        def telemetry(self):
            return {}

    app, engine = standin
    approve_policy(engine, "cancellation")
    _, order_id, *_ = placed_order(app, engine)
    with Session(engine) as db:
        customer = db.get(User, db.get(Order, order_id).customer_id)
        context = Investigation(
            db, db.get(Merchant, customer.merchant_id), customer, "Cancel one item"
        )
        Orchestrator(NeverCalled()).execute(context)
    assert context.intent == "item:cancel"
    assert context.model_trace["routing_reason"] == "item_request"
