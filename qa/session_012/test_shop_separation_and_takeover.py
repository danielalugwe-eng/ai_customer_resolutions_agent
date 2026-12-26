"""Milestones A and B: queries name their shop, and a stranded case can be taken over.

The query check is a tripwire, not a proof: it reads the text of the SQL of one journey.
`seed.py` is outside it; the seed runs as the migration account and compares shops in Python.
Runs on the SQLite stand-in, which has no row rules. A query that forgets the shop is
therefore not hidden by the database here.
"""

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from itertools import count
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from retail import staff_access
from retail.cli import provision_operator, scoped_merchant, set_staff_access
from retail.models import AuditEvent, Base, SessionRecord, User
from retail.privacy import cleanup_merchant
from retail.support_models import SupportConversation, SupportEscalation, SupportMessage
from sqlalchemy import event, select, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from qa.milestone_1.conftest import Shopper
from qa.milestone_2.test_support_security import SNEAKER, conversation, message, purchase
from qa.session_005.standin import provision_staff, standin_app

PASSWORD = "Fictional staff phrase 12"
ADDRESSES = count(1)


@pytest.fixture
def shop(tmp_path):
    app, engine = standin_app(tmp_path / "shop.db", inspector=False)
    clients = []

    def customer(slug="juniper"):
        shopper = Shopper(app, slug)
        clients.append(shopper)
        shopper.register()
        return shopper

    def staff(name, slug="juniper", returning=False):
        email = f"{name}@example.com"
        if not returning:
            provision_staff(engine, slug, email, PASSWORD)
        base = f"/api/v1/merchants/{slug}/staff"
        client = TestClient(
            app,
            base_url="http://127.0.0.1:8000",
            client=(f"198.51.100.{next(ADDRESSES)}", 50000),
        )
        clients.append(client)
        client.headers["Origin"] = "http://127.0.0.1:5173"
        client.headers["X-CSRF-Token"] = client.get(base + "/auth/csrf").json()["csrf_token"]
        reply = client.post(base + "/auth/login", json={"email": email, "password": PASSWORD})
        assert reply.status_code == 200
        client.headers["X-CSRF-Token"] = reply.json()["csrf_token"]
        client.cases = base + "/cases"
        client.email = email
        client.user_id = reply.json()["user"]["id"]
        return client

    yield engine, customer, staff
    for client in clients:
        client.close()
    engine.dispose()


def waiting_case(shopper):
    chat = conversation(shopper)["id"]
    message(shopper, chat, "I want to speak to a human")
    return chat


def switch_off(engine, person):
    set_staff_access(engine, "juniper", person.email, active=False)


def listed(desk, chat):
    cases = desk.get(desk.cases).json()["cases"]
    return next((item for item in cases if item["conversation_id"] == chat), None)


def test_a_colleague_takes_over_the_case_of_a_switched_off_account(shop):
    engine, customer, staff = shop
    chat = waiting_case(customer())
    first, colleague = staff("first"), staff("colleague")
    assert first.post(f"{first.cases}/{chat}/claim").status_code == 200
    note = {"content": "Called the courier.", "request_id": str(uuid4())}
    assert first.post(f"{first.cases}/{chat}/notes", json=note).status_code == 200

    assert listed(colleague, chat) is None
    assert colleague.post(f"{colleague.cases}/{chat}/claim").status_code == 409

    switch_off(engine, first)
    case = listed(colleague, chat)
    assert (case["assigned_to_me"], case["needs_takeover"]) == (False, True)
    assert colleague.get(f"{colleague.cases}/{chat}").status_code == 404
    assert colleague.post(f"{colleague.cases}/{chat}/claim").status_code == 200

    case = listed(colleague, chat)
    assert (case["assigned_to_me"], case["needs_takeover"]) == (True, False)
    detail = colleague.get(f"{colleague.cases}/{chat}").json()
    assert [item["content"] for item in detail["private_notes"]] == ["Called the courier."]
    reply = {"content": "I am looking after your case now.", "request_id": str(uuid4())}
    assert colleague.post(f"{colleague.cases}/{chat}/replies", json=reply).status_code == 200

    # Claiming again changes nothing and is not recorded a second time.
    assert colleague.post(f"{colleague.cases}/{chat}/claim").status_code == 200
    with Session(engine) as db:
        recorded = db.execute(
            select(AuditEvent.event, AuditEvent.actor_id)
            .where(AuditEvent.target_ref == chat, AuditEvent.event.like("support.case_%"))
            .order_by(AuditEvent.event)
        ).all()
    assert [tuple(row) for row in recorded] == [
        ("support.case_claimed", first.user_id),
        ("support.case_taken_over", colleague.user_id),
    ]


def test_a_returning_staff_member_does_not_get_the_case_back(shop):
    engine, customer, staff = shop
    chat = waiting_case(customer())
    first, colleague = staff("first"), staff("colleague")
    first.post(f"{first.cases}/{chat}/claim")
    switch_off(engine, first)
    assert first.get(f"{first.cases}/{chat}").status_code == 401
    assert colleague.post(f"{colleague.cases}/{chat}/claim").status_code == 200
    set_staff_access(engine, "juniper", first.email, active=True)
    first = staff("first", returning=True)
    assert first.get(f"{first.cases}/{chat}").status_code == 404
    assert first.post(f"{first.cases}/{chat}/claim").status_code == 409
    assert listed(first, chat) is None


def test_the_other_shop_can_neither_see_nor_take_over_a_stranded_case(shop):
    engine, customer, staff = shop
    chat = waiting_case(customer())
    first, foreign = staff("first"), staff("foreign", "harbor")
    first.post(f"{first.cases}/{chat}/claim")
    switch_off(engine, first)
    assert listed(foreign, chat) is None
    for path in (foreign.cases, first.cases):
        assert foreign.post(f"{path}/{chat}/claim").status_code in {401, 403, 404}
    with Session(engine) as db:
        owner = db.scalar(
            select(SupportEscalation.assigned_staff_id).where(
                SupportEscalation.conversation_id == chat
            )
        )
    assert owner == first.user_id


def test_two_colleagues_taking_over_at_once_leave_a_valid_owner(shop):
    """Not proven here: exactly one winner and one record. That needs PostgreSQL's row locks."""
    engine, customer, staff = shop
    chat = waiting_case(customer())
    first, second, third = staff("first"), staff("second"), staff("third")
    first.post(f"{first.cases}/{chat}/claim")
    switch_off(engine, first)
    with ThreadPoolExecutor(2) as pool:
        answers = list(
            pool.map(lambda d: d.post(f"{d.cases}/{chat}/claim").status_code, (second, third))
        )
    assert answers.count(200) >= 1
    with Session(engine) as db:
        owner = db.scalar(
            select(SupportEscalation.assigned_staff_id).where(
                SupportEscalation.conversation_id == chat
            )
        )
    assert owner in {second.user_id, third.user_id}


@pytest.mark.parametrize(
    ("action", "method", "path"),
    [
        ("case.claim", "POST", "/claim"),
        ("case.read", "GET", ""),
        ("case.note.add", "POST", "/notes"),
        ("case.reply", "POST", "/replies"),
        ("case.information.request", "POST", "/questions"),
        ("case.hand_back", "POST", "/hand-back"),
    ],
)
def test_each_route_asks_for_its_own_permission(shop, monkeypatch, action, method, path):
    _, customer, staff = shop
    chat = waiting_case(customer())
    desk = staff("desk")
    assert desk.post(f"{desk.cases}/{chat}/claim").status_code == 200
    # A case can be handed back only after a person has answered.
    hello = {"content": "Hello.", "request_id": str(uuid4())}
    assert desk.post(f"{desk.cases}/{chat}/replies", json=hello).status_code == 200
    writes = path in {"/notes", "/replies", "/questions"}
    body = {"content": "Text.", "request_id": str(uuid4())} if writes else None
    allowed = staff_access.NONFINANCIAL_CASE_ACTIONS
    monkeypatch.setattr(staff_access, "NONFINANCIAL_CASE_ACTIONS", allowed - {action})
    refused = desk.request(method, f"{desk.cases}/{chat}{path}", json=body)
    assert (refused.status_code, refused.json()["error"]["code"]) == (403, "STAFF_ACCESS_DENIED")
    monkeypatch.setattr(staff_access, "NONFINANCIAL_CASE_ACTIONS", allowed)
    assert desk.request(method, f"{desk.cases}/{chat}{path}", json=body).status_code == 200


def test_switching_a_staff_account_off_and_on_is_recorded_once_each(shop):
    engine, _, staff = shop
    desk = staff("desk")
    for active in (False, False, True, True):
        set_staff_access(engine, "juniper", " Desk@Example.com ", active)
    for slug, email in (("harbor", desk.email), ("juniper", "nobody@example.com")):
        with pytest.raises(ValueError, match="no staff account"):
            set_staff_access(engine, slug, email, False)
    with Session(engine) as db:
        events = db.scalars(
            select(AuditEvent.event).where(
                AuditEvent.target_ref == desk.user_id, AuditEvent.event.like("staff.switched_%")
            )
        ).all()
    assert sorted(events) == ["staff.switched_off", "staff.switched_on"]


def test_a_sign_in_from_before_does_not_return_with_the_account(shop):
    engine, _, staff = shop
    desk, other = staff("desk"), staff("other")
    set_staff_access(engine, "juniper", desk.email, active=False)
    set_staff_access(engine, "juniper", desk.email, active=True)
    assert desk.get(desk.cases).status_code == 401
    assert other.get(other.cases).status_code == 200


def test_no_older_sign_in_survives_the_return_of_an_account(shop):
    """The account was off, yet a sign-in was open: saved a moment too late, or never ended."""
    engine, _, staff = shop
    desk = staff("desk")
    with Session(engine) as db, db.begin():
        db.execute(update(User).where(User.id == desk.user_id).values(active=False))
    assert desk.get(desk.cases).status_code == 401
    set_staff_access(engine, "juniper", desk.email, active=True)
    assert desk.get(desk.cases).status_code == 401
    with Session(engine) as db:
        assert db.scalar(
            select(SessionRecord.revoked_at).where(SessionRecord.user_id == desk.user_id)
        )
    returned = staff("desk", returning=True)
    set_staff_access(engine, "juniper", desk.email, active=True)
    assert returned.get(returned.cases).status_code == 200


def test_the_simulation_operator_cannot_be_switched_off(shop):
    engine, _, _ = shop
    provision_operator(engine, "juniper")
    with pytest.raises(ValueError, match="not a person"):
        set_staff_access(engine, "juniper", "Simulation-Operator@example.invalid", False)


def test_a_customer_account_cannot_be_switched_off_as_staff(shop):
    engine, customer, _ = shop
    with pytest.raises(ValueError, match="no staff account"):
        set_staff_access(engine, "juniper", customer().email, False)


@pytest.mark.parametrize("way", ["account deleted", "old request", "idle chat", "old message in an active chat"])
def test_a_chat_is_locked_before_its_records_are_deleted(shop, way):
    """SQLite has no row locks, so this reads what PostgreSQL would be asked to lock, and when."""
    engine, customer, _ = shop
    shopper = customer()
    chat = conversation(shopper)["id"] if way == "idle chat" else waiting_case(shopper)
    old = datetime.now(UTC) - timedelta(days=91)
    with Session(engine) as db, db.begin():
        if way == "old request":
            db.execute(update(SupportEscalation).values(created_at=old))
        if way == "old message in an active chat":
            db.execute(update(SupportMessage).values(created_at=old))
        if way == "idle chat":
            db.execute(update(SupportConversation).values(updated_at=old))
    steps = []

    @event.listens_for(engine, "before_execute")
    def record(connection, statement, many, values, options):
        if steps and steps[-1] == "reading":
            return
        text = str(statement.compile(dialect=postgresql.dialect()))
        if "FROM support_conversations" in text and "FOR UPDATE" in text:
            steps.append("reading")
            steps[-1] = ("locked", connection.execute(statement).scalars().all())
        elif re.match(r"DELETE FROM (support_|agent_|sessions)", text):
            steps.append(("deleted", None))

    if way == "account deleted":
        leave = {"password": shopper.password}
        path = shopper.base + "/account"
        assert shopper.client.request("DELETE", path, json=leave).status_code == 204
    else:
        with Session(engine) as db, db.begin():
            cleanup_merchant(db, scoped_merchant(db, "juniper"))
    assert steps[0] == ("locked", [chat])
    assert ("deleted", None) in steps


# A table whose rows belong to one shop. `merchants` is the public list of shops.
SHOP_TABLES = sorted(
    name
    for name, table in Base.metadata.tables.items()
    if "merchant_id" in table.columns and name != "source_records"
)


def tables_without_a_shop(statement):
    """The shop tables that a statement reads or changes without comparing their merchant_id."""
    text = " ".join(statement.split())
    # SQLAlchemy saves or deletes a loaded row by its key alone. That row came from a checked SELECT.
    by_key = r"(UPDATE \w+ SET .*|DELETE FROM \w+) WHERE \w+\.id = \?"
    if text.startswith("INSERT") or re.fullmatch(by_key, text):
        return []
    # db.refresh() in auth.py re-reads a session row that was found with its shop.
    if re.fullmatch(r"SELECT [^()]* FROM sessions WHERE sessions\.id = \?", text):
        return []
    missing = []
    for table in SHOP_TABLES:
        for alias in re.findall(rf"\b(?:FROM|JOIN|UPDATE|,) {table}(?: AS (\w+))?\b", text):
            name = alias or table
            if not re.search(rf"\b{name}\.merchant_id = |= {name}\.merchant_id\b", text):
                missing.append(name)
    return missing


def test_the_query_check_notices_a_forgotten_shop():
    assert tables_without_a_shop("SELECT orders.id FROM orders WHERE orders.status = ?") == [
        "orders"
    ]
    assert not tables_without_a_shop("SELECT orders.id FROM orders WHERE orders.merchant_id = ?")
    assert tables_without_a_shop(
        "SELECT 1 FROM carts JOIN cart_items ON cart_items.cart_id = carts.id"
        " WHERE carts.merchant_id = ?"
    ) == ["cart_items"]


def test_every_query_of_a_full_journey_names_its_shop(shop):
    engine, customer, staff = shop
    seen = set()

    @event.listens_for(engine, "before_cursor_execute")
    def record(connection, cursor, statement, parameters, context, many):
        seen.add(statement)

    shopper = customer()
    shopper.put(SNEAKER)
    line = shopper.cart()["items"][0]
    assert shopper.client.delete(f"{shopper.base}/cart/items/{SNEAKER}").status_code == 200
    order = purchase(shopper)
    base = shopper.base
    for path in ("/products", f"/products/{line['product_id']}", "/orders", "/account"):
        assert shopper.client.get(base + path).status_code == 200, path
    chat = conversation(shopper)["id"]
    message(shopper, chat, f"Where is my order {order['reference']}?")
    message(shopper, chat, "Was I charged for my order?")
    message(shopper, chat, "What is your returns policy?")
    message(shopper, chat, "I want to speak to a human")
    for path in ("", f"/{chat}", f"/{chat}/traces"):
        assert shopper.client.get(f"{base}/support/conversations{path}").status_code == 200, path
    desk = staff("desk")
    assert desk.post(f"{desk.cases}/{chat}/claim").status_code == 200
    assert listed(desk, chat)
    body = {"content": "A reply.", "request_id": str(uuid4())}
    assert desk.post(f"{desk.cases}/{chat}/replies", json=body).status_code == 200
    move = {"to_state": "shipped", "stable_key": "separation-" + uuid4().hex}
    moved = desk.post(
        desk.cases.replace("/cases", f"/orders/{order['id']}/transitions"), json=move
    )
    assert moved.status_code == 200, moved.text

    with Session(engine) as db, db.begin():
        cleanup_merchant(db, scoped_merchant(db, "juniper"))
    leave = {"password": shopper.password}
    assert shopper.client.request("DELETE", base + "/account", json=leave).status_code == 204

    forgotten = {s: tables_without_a_shop(s) for s in seen}
    assert len(seen) > 40
    assert not {" ".join(s.split())[:400]: t for s, t in forgotten.items() if t}
