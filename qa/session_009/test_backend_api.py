"""Milestone 009 backend and API checks: the real FastAPI app over a temporary SQLite file.

Expected results come from docs/engineering/M1_DATABASE_AND_API.md, API_CONTRACTS.md,
m1/IMPLEMENTATION_DECISIONS.md, m2/ARCHITECTURE_AND_API.md and the owner decisions.
A failing test here is a reported defect: do not change the expectation to get a pass.

Run:  backend/.venv/Scripts/python.exe -B -X utf8 -m pytest -p no:cacheprovider -q \
      qa/session_009/test_backend_api.py
"""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from itertools import count
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from retail import app as app_module
from retail import commerce
from retail.app import create_app
from retail.cli import set_manager_access
from retail.models import (
    ActionExecution,
    CartItem,
    FulfilmentEvent,
    Inventory,
    Order,
    OrderItem,
    Payment,
    ProductImage,
    SessionRecord,
    SimulationEvent,
    User,
    Variant,
)
from retail.support_models import (
    AgentRun,
    SupportConversation,
    SupportEscalation,
    SupportMessage,
)
from sqlalchemy import event, func, select, text
from sqlalchemy.orm import Session

from qa.milestone_1.conftest import Shopper
from qa.milestone_2.test_support_security import SNEAKER, conversation, message
from qa.session_005.standin import provision_staff, standin_app, standin_engine
from qa.session_009.backend_recorder import case, results, save, succeeded, watch
from qa.session_024.test_item_return import approve_policy, mark_delivered, two_variants

ORIGIN = "http://127.0.0.1:5173"
STAFF_PASSWORD = "Fictional-standin-staff-9"
MISSING = "00000000-0000-4000-8000-000000000000"
STAFF_ADDRESSES = count(1)
BUSINESS = (Order, OrderItem, Payment, Inventory, FulfilmentEvent, SimulationEvent)
INTERNALS = (
    "Traceback",
    "sqlalchemy",
    "sqlite",
    "psycopg",
    "SELECT ",
    "INSERT ",
    "retail\\",
    ".py",
)


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    results.clear()
    succeeded.clear()
    app, engine = standin_app(tmp_path_factory.mktemp("m9") / "shop.db", inspector=True)
    yield SimpleNamespace(app=app, engine=engine)
    engine.dispose()
    save()


def real_server_replies(client):
    """An unexpected error becomes a 500 reply, as on a real server, instead of an exception."""
    client._transport.raise_server_exceptions = False
    return watch(client)


def person(world, slug="juniper", register=True):
    shopper = Shopper(world.app, slug)
    real_server_replies(shopper.client)
    if register:
        shopper.register()
    return shopper


@pytest.fixture
def people(world):
    made = []

    def make(*args, **kwargs):
        made.append(person(world, *args, **kwargs))
        return made[-1]

    yield make
    for shopper in made:
        shopper.close()


@pytest.fixture
def buyer(people):
    return people()


def staff_browser(world, slug="juniper"):
    """A signed-out staff browser with its own network address."""
    client = TestClient(
        world.app,
        base_url="http://127.0.0.1:8000",
        client=(f"198.51.100.{next(STAFF_ADDRESSES)}", 50000),
    )
    real_server_replies(client)
    base = f"/api/v1/merchants/{slug}/staff"
    client.headers["Origin"] = ORIGIN
    client.headers["X-CSRF-Token"] = client.get(base + "/auth/csrf").json()["csrf_token"]
    return client, base


def staff_login(client, base, email):
    reply = client.post(base + "/auth/login", json={"email": email, "password": STAFF_PASSWORD})
    if reply.status_code == 200:
        client.headers["X-CSRF-Token"] = reply.json()["csrf_token"]
    return reply


@pytest.fixture
def staff(world):
    made = []

    def make(slug="juniper"):
        email = f"desk-{uuid4().hex[:10]}@example.com"
        provision_staff(world.engine, slug, email, STAFF_PASSWORD)
        client, base = staff_browser(world, slug)
        assert staff_login(client, base, email).status_code == 200
        made.append(client)
        return client, base, email

    yield make
    for client in made:
        client.close()


def total(world, model, *conditions):
    with Session(world.engine) as db:
        return db.scalar(select(func.count()).select_from(model).where(*conditions))


def rows(world, *models):
    with world.engine.connect() as db:
        return {
            model.__tablename__: [
                tuple(row) for row in db.execute(select(model.__table__).order_by(model.id))
            ]
            for model in models
        }


def change(world, statement, **values):
    with world.engine.begin() as db:
        db.execute(text(statement), values)


def stock(world, variant, amount=None):
    with Session(world.engine) as db, db.begin():
        row = db.scalars(select(Inventory).where(Inventory.variant_id == variant)).one()
        if amount is not None:
            row.on_hand, row.reserved = amount, 0
        return row.on_hand


def price(world, variant):
    with Session(world.engine) as db:
        return db.get(Variant, variant).price_minor


def key():
    return "m9-" + uuid4().hex


def buy(world, buyer, quantity=1):
    stock(world, SNEAKER, 50)
    assert buyer.put(SNEAKER, quantity).status_code == 200
    reply = buyer.checkout(buyer.cart()["version"], key())
    assert reply.status_code == 200, reply.text
    return reply.json()["order_id"]


def refused(reply, status, code=None):
    """Every refusal has the documented shape and shows no internals."""
    assert reply.status_code == status, (
        f"{reply.status_code}, expected {status}: {reply.text[:200]}"
    )
    body = reply.json()
    assert set(body) == {"error"}
    assert {"code", "message", "correlation_id"} <= set(body["error"])
    assert set(body["error"]) <= {"code", "message", "correlation_id", "field_errors"}
    if code is not None:
        assert body["error"]["code"] == code
    assert not [word for word in INTERNALS if word in reply.text]
    return body["error"]


def chat_case(buyer):
    chat = conversation(buyer)["id"]
    message(buyer, chat, "I want to speak to a human")
    return chat


# --- Catalogue and addresses ---------------------------------------------------------------


@case("API-001", "Health and shop list", "200; payments are simulated; two shops")
def test_health_and_shops(people):
    client = people(register=False).client
    assert client.get("/api/v1/health").json() == {"status": "ok", "payments": "simulated"}
    shops = client.get("/api/v1/merchants").json()["items"]
    assert [shop["slug"] for shop in shops] == ["harbor", "juniper"]


@case("API-002", "Catalogue of each shop", "9 products per shop, 26 variants, nothing shared")
def test_catalogue_is_complete_and_separate(people):
    seen = {}
    for slug in ("juniper", "harbor"):
        shopper = people(slug, register=False)
        page = shopper.client.get(shopper.base + "/products?limit=100").json()
        assert page["total"] == len(page["items"]) == 9
        assert {item["merchant_id"] for item in page["items"]} == {page["items"][0]["merchant_id"]}
        categories = shopper.client.get(shopper.base + "/categories").json()["items"]
        assert {row["slug"] for row in categories} == {item["category"] for item in page["items"]}
        seen[slug] = {v["id"] for item in page["items"] for v in item["variants"]}
        first = page["items"][0]
        assert shopper.client.get(shopper.base + f"/products/{first['id']}").json() == first
        filtered = shopper.client.get(
            shopper.base + "/products", params={"category": first["category"]}
        ).json()
        assert {item["category"] for item in filtered["items"]} == {first["category"]}
    assert len(seen["juniper"] | seen["harbor"]) == 26
    assert not seen["juniper"] & seen["harbor"]


@case("API-003", "Products and pictures of the other shop", "404, the same as an unknown one")
def test_foreign_products_and_pictures_are_unavailable(world, people):
    juniper, harbor = people(register=False), people("harbor", register=False)
    item = juniper.client.get(juniper.base + "/products?limit=1").json()["items"][0]
    picture = f"/images/{item['image']['subject_id']}"
    shown = juniper.client.get(juniper.base + picture)
    assert shown.status_code == 200 and shown.content.startswith(b"\x89PNG")

    foreign = refused(harbor.client.get(harbor.base + f"/products/{item['id']}"), 404)
    unknown = refused(harbor.client.get(harbor.base + f"/products/{MISSING}"), 404)
    assert (foreign["code"], foreign["message"]) == (unknown["code"], unknown["message"])
    refused(harbor.client.get(harbor.base + picture), 404)
    refused(juniper.client.get(juniper.base + "/images/..%2f..%2fREADME.md"), 404)
    refused(juniper.client.get(juniper.base + "/products/not-an-id"), 422)

    with Session(world.engine) as db, db.begin():
        db.get(ProductImage, item["image"]["subject_id"]).eligible = False
    try:
        refused(juniper.client.get(juniper.base + picture), 404)
        hidden = juniper.client.get(juniper.base + f"/products/{item['id']}").json()["image"]
        assert (hidden["url"], hidden["status"]) == (None, "placeholder")
    finally:
        with Session(world.engine) as db, db.begin():
            db.get(ProductImage, item["image"]["subject_id"]).eligible = True


@pytest.mark.parametrize(
    "query",
    ["limit=0", "limit=101", "limit=abc", "offset=-1", "offset=10001", "search=" + "a" * 101]
    + ["category=" + "a" * 51],
)
@case("API-004", "Catalogue query limits", "422 outside the limits")
def test_catalogue_query_limits(people, query):
    shopper = people(register=False)
    refused(shopper.client.get(shopper.base + "/products?" + query), 422, "INVALID_INPUT")


@case("API-005", "Search text is data", "Wildcards and SQL find nothing; case does not matter")
def test_search_text_is_plain_text(people):
    shopper = people(register=False)

    def found(words):
        reply = shopper.client.get(shopper.base + "/products", params={"search": words})
        assert reply.status_code == 200
        return reply.json()["total"]

    assert [found(words) for words in ("%", "_", "' OR 1=1 --", "кроссовки \U0001f45f")] == [0] * 4
    assert found("SNEAKER") == found("sneaker") == found("  sneaker  ") > 0
    assert found("   ") == 9


@case("API-006", "Unknown shops, paths and methods", "404 or 405 in the standard error shape")
def test_unknown_shops_paths_and_methods(buyer):
    for path in ("/products", "/session", "/cart", "/staff/cases", "/support/conversations"):
        refused(buyer.client.get("/api/v1/merchants/atlantis" + path), 404)
    for path in ("/api/v1/nothing", "/api/v2/health", buyer.base + "/staff/users", "/.env"):
        refused(buyer.client.get(path), 404)
    for method, path in (
        ("DELETE", "/orders"),
        ("POST", "/cart"),
        ("PUT", "/account"),
        ("GET", "/auth/login"),
        ("PATCH", "/support/conversations"),
    ):
        refused(buyer.client.request(method, buyer.base + path), 405)


@case(
    "API-007",
    "No customer endpoint gives money back, and none changes a placed order",
    "404 or 405, and no business record changes",
)
def test_a_customer_has_no_refund_return_or_cancel_endpoint(world, buyer, staff):
    order = buy(world, buyer)
    desk, base, _ = staff()
    before = rows(world, *BUSINESS)
    for path in ("refunds", "returns", "cancellations", "cancellation-previews"):
        for url in (f"/orders/{order}/{path}", f"/{path}"):
            # The order's return rules can be read at this address, so a write is a 405.
            status = 405 if url == f"/orders/{order}/returns" else 404
            refused(buyer.client.post(buyer.base + url, json={"amount_minor": 1}), status)
    for path in ("refund-requests", f"orders/{order}/refunds"):
        refused(desk.post(base + "/" + path, json={"order_id": order}), 404)
    refused(buyer.client.get(base + "/refunds"), 401, "AUTH_REQUIRED")
    for method in ("PUT", "PATCH", "DELETE"):
        refused(
            buyer.client.request(method, buyer.base + f"/orders/{order}", json={"total_minor": 0}),
            405,
        )
    assert rows(world, *BUSINESS) == before


# --- Accounts and sessions -----------------------------------------------------------------


@case(
    "API-010",
    "Sign up",
    "201; a customer account; only hashes are saved; cookies are HttpOnly and limited to one shop",
)
def test_sign_up_saves_hashes_and_sets_safe_cookies(world, people):
    shopper = people(register=False)
    reply = shopper.register()
    user = reply.json()["user"]
    assert set(user) == {"id", "merchant_id", "email", "display_name", "kind"}
    assert user["kind"] == "customer"
    assert shopper.password not in reply.text

    cookies = reply.headers.get_list("set-cookie")
    assert len(cookies) == 2
    for cookie in cookies:
        assert "HttpOnly" in cookie and f"Path={shopper.base};" in cookie
        assert "SameSite=lax" in cookie or "SameSite=strict" in cookie
    token = shopper.client.cookies["retail_session"]
    with Session(world.engine) as db:
        saved = db.get(User, user["id"])
        session = db.scalars(select(SessionRecord).where(SessionRecord.user_id == user["id"])).one()
        assert saved.password_hash.startswith("$argon2id$")
        assert (
            token not in (session.token_hash, session.csrf_hash) and len(session.token_hash) == 64
        )
        assert session.expires_at - session.created_at <= timedelta(hours=24, seconds=5)


GOOD = {
    "email": "new-person@example.com",
    "password": "Fictional-passphrase-1",
    "display_name": "New person",
}
BAD_SIGN_UPS = {
    "no email": {k: v for k, v in GOOD.items() if k != "email"},
    "no password": {k: v for k, v in GOOD.items() if k != "password"},
    "no name": {k: v for k, v in GOOD.items() if k != "display_name"},
    "email without at": {**GOOD, "email": "new-person"},
    "email too long": {**GOOD, "email": "a" * 250 + "@example.com"},
    "email is a number": {**GOOD, "email": 5},
    "password of 11": {**GOOD, "password": "a" * 11},
    "password of 129": {**GOOD, "password": "a" * 129},
    "password is a number": {**GOOD, "password": 123456789012},
    "empty name": {**GOOD, "display_name": ""},
    "blank name": {**GOOD, "display_name": "   "},
    "name of 81": {**GOOD, "display_name": "a" * 81},
    "null name": {**GOOD, "display_name": None},
    "chooses staff": {**GOOD, "kind": "staff"},
    "chooses a shop": {**GOOD, "merchant_id": MISSING},
    "a list": [GOOD],
    "nothing": None,
}


@pytest.mark.parametrize("name", BAD_SIGN_UPS)
@case("API-011", "Sign-up validation", "422, and no account is saved")
def test_bad_sign_ups_are_refused(world, people, name):
    shopper = people(register=False)
    before = total(world, User)
    refused(shopper.client.post(shopper.base + "/auth/register", json=BAD_SIGN_UPS[name]), 422)
    assert total(world, User) == before


@pytest.mark.parametrize(
    "body",
    [b"", b"{", b"\xff\xfe", b'{"email": "\\ud800"}', b"[" * 5000, b'{"a": 1e999}'],
    ids=["empty", "cut off", "not UTF-8", "broken character", "very deep", "infinite"],
)
@case("API-012", "Bodies that are not valid JSON", "400 or 422 in the standard shape, never 500")
def test_broken_json_is_refused(people, body):
    shopper = people(register=False)
    reply = shopper.client.post(
        shopper.base + "/auth/register", content=body, headers={"Content-Type": "application/json"}
    )
    refused(reply, 400 if reply.status_code == 400 else 422)


@case("API-013", "Longest and international values", "Accepted and returned unchanged")
def test_longest_and_international_values_are_kept(people):
    for password, name in (("a" * 12, "é" * 80), ("密" * 128, "Zoë 李 \U0001f9e1")):
        shopper = people(register=False)
        body = {"email": f"m9-{uuid4().hex}@example.com", "password": password}
        reply = shopper.client.post(
            shopper.base + "/auth/register", json={**body, "display_name": name}
        )
        assert reply.status_code == 201, reply.text
        assert reply.json()["user"]["display_name"] == name
        shopper.client.headers["X-CSRF-Token"] = reply.json()["csrf_token"]
        assert shopper.client.post(shopper.base + "/auth/login", json=body).status_code == 200


@pytest.mark.parametrize("name", ["Ann\x00Lee", "\x07", "Ann\x1b[31m"], ids=["NUL", "bell", "ESC"])
@case(
    "API-014",
    "Control characters in a display name",
    "422 invalid input, and the name is not saved (PostgreSQL text cannot hold NUL)",
)
def test_control_characters_in_a_name_are_refused(world, people, name):
    shopper = people(register=False)
    body = {**GOOD, "email": f"m9-{uuid4().hex}@example.com", "display_name": name}
    signed_up = shopper.client.post(shopper.base + "/auth/register", json=body)
    member = people()
    renamed = member.client.patch(member.base + "/account", json={"display_name": name})
    assert (signed_up.status_code, renamed.status_code) == (422, 422)
    assert total(world, User, User.display_name == name) == 0


@case(
    "API-015",
    "Same email twice",
    "409 in one shop in any letter case; a separate account in the other shop",
)
def test_one_account_per_email_and_shop(world, people):
    first = people()
    again = people(register=False)
    body = {"email": first.email.upper(), "password": "Another-passphrase-2", "display_name": "B"}
    refused(again.client.post(again.base + "/auth/register", json=body), 409)
    assert total(world, User, User.email == first.email) == 1

    harbor = people("harbor", register=False)
    other = harbor.client.post(harbor.base + "/auth/register", json={**body, "email": first.email})
    assert other.status_code == 201
    assert other.json()["user"]["merchant_id"] != first.user["merchant_id"]
    harbor.client.headers["X-CSRF-Token"] = other.json()["csrf_token"]
    wrong_shop = {"email": first.email, "password": first.password}
    refused(harbor.client.post(harbor.base + "/auth/login", json=wrong_shop), 401)


@case(
    "API-016",
    "Sign in and sign out",
    "Wrong password and unknown email look the same; an old cookie fails after sign-out",
)
def test_sign_in_and_sign_out(people, buyer):
    visitor = people(register=False)
    url = visitor.base + "/auth/login"
    wrong = refused(
        visitor.client.post(url, json={"email": buyer.email, "password": "Wrong-passphrase-1"}), 401
    )
    unknown = refused(
        visitor.client.post(
            url, json={"email": "nobody@example.com", "password": "Wrong-passphrase-1"}
        ),
        401,
    )
    assert (wrong["code"], wrong["message"]) == (unknown["code"], unknown["message"])

    old = buyer.client.cookies["retail_session"]
    assert buyer.client.get(buyer.base + "/account").json() == buyer.user
    assert buyer.client.post(buyer.base + "/auth/logout").status_code == 204
    assert buyer.client.get(buyer.base + "/session").json()["user"] is None
    replay = {"Cookie": f"retail_session={old}"}
    refused(buyer.client.get(buyer.base + "/account", headers=replay), 401, "AUTH_REQUIRED")


@case("API-017", "Signing in again", "A new session; the previous one stops working")
def test_signing_in_again_replaces_the_session(buyer):
    old = buyer.client.cookies["retail_session"]
    reply = buyer.client.post(
        buyer.base + "/auth/login", json={"email": buyer.email, "password": buyer.password}
    )
    assert reply.status_code == 200
    new = buyer.client.cookies["retail_session"]
    assert new != old
    buyer.client.cookies.clear()
    for token, status in ((old, 401), (new, 200)):
        headers = {"Cookie": f"retail_session={token}"}
        assert buyer.client.get(buyer.base + "/account", headers=headers).status_code == status


@case("API-018", "Expired session", "401 everywhere; the session reply shows nobody signed in")
def test_an_expired_session_opens_nothing(world, buyer):
    order = buy(world, buyer)
    with Session(world.engine) as db, db.begin():
        record = db.scalars(
            select(SessionRecord).where(SessionRecord.user_id == buyer.user["id"])
        ).one()
        record.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    for path in ("/account", "/cart", "/orders", f"/orders/{order}"):
        refused(buyer.client.get(buyer.base + path), 401)
    refused(buyer.put(SNEAKER), 401)
    assert buyer.client.get(buyer.base + "/session").json()["user"] is None
    assert total(world, CartItem, CartItem.merchant_id == buyer.user["merchant_id"]) == 0


FORGERIES = {
    "no token": {"X-CSRF-Token": ""},
    "invented token": {"X-CSRF-Token": "a" * 43 + ".1765000000." + "0" * 64},
    "foreign origin": {"Origin": "https://evil.example"},
    "similar origin": {"Origin": ORIGIN + ".evil.example"},
    "null origin": {"Origin": "null"},
    "cross-site": {"Sec-Fetch-Site": "cross-site"},
}


@pytest.mark.parametrize("name", FORGERIES)
@case("API-019", "Forged customer requests", "403 on every changing endpoint; nothing changes")
def test_forged_customer_requests_change_nothing(world, buyer, name):
    chat = conversation(buyer)["id"]
    watched = (*BUSINESS, User, CartItem, SessionRecord, SupportConversation, SupportMessage)
    before = rows(world, *watched)
    body = {"cart_version": 1, "simulation_outcome": "success"}
    text_body = {"content": "hello", "request_id": str(uuid4())}
    sign_in = {"email": buyer.email, "password": buyer.password}
    for method, path, sent in (
        ("POST", "/auth/register", {**GOOD}),
        ("POST", "/auth/login", sign_in),
        ("POST", "/auth/demo", None),
        ("POST", "/auth/logout", None),
        ("PATCH", "/account", {"display_name": "Forged"}),
        ("DELETE", "/account", {"password": buyer.password}),
        ("PUT", f"/cart/items/{SNEAKER}", {"quantity": 1}),
        ("DELETE", f"/cart/items/{SNEAKER}", None),
        ("POST", "/checkouts", body),
        ("POST", "/support/conversations", {"subject": "Forged"}),
        ("POST", f"/support/conversations/{chat}/messages", text_body),
        ("POST", f"/support/conversations/{chat}/reopen", None),
    ):
        headers = {"Idempotency-Key": key(), **FORGERIES[name]}
        reply = buyer.client.request(method, buyer.base + path, json=sent, headers=headers)
        refused(reply, 403, "CSRF_REJECTED")
    assert rows(world, *watched) == before


@case(
    "API-020",
    "Missing origin, and another person's token",
    "403; a browser on another site gets no permission to read replies",
)
def test_token_belongs_to_one_session_and_origin_is_required(buyer, people):
    other = people()
    url = buyer.base + "/account"
    borrowed = other.client.headers["X-CSRF-Token"]
    both = {
        "X-CSRF-Token": borrowed,
        "Cookie": f"retail_session={buyer.client.cookies['retail_session']}; retail_csrf={borrowed}",
    }
    saved = dict(buyer.client.cookies)
    buyer.client.cookies.clear()
    refused(buyer.client.patch(url, json={"display_name": "X"}, headers=both), 403)
    cookie = "; ".join(f"{name}={value}" for name, value in saved.items())
    del buyer.client.headers["Origin"]
    refused(buyer.client.patch(url, json={"display_name": "X"}, headers={"Cookie": cookie}), 403)
    for origin, allowed in (("https://evil.example", None), (ORIGIN, ORIGIN)):
        preflight = buyer.client.options(
            url, headers={"Origin": origin, "Access-Control-Request-Method": "PATCH"}
        )
        assert preflight.headers.get("access-control-allow-origin") == allowed
    shown = buyer.client.get(url, headers={"Cookie": cookie})
    assert shown.json()["display_name"] == "QA shopper"


@case(
    "API-021",
    "Sign-in attempts are limited",
    "After 20 in five minutes: 429, even with the right password; a later window works again",
)
def test_sign_in_attempts_are_limited(world, buyer, people, monkeypatch):
    clock = SimpleNamespace(now=1_900_000_000.0)
    monkeypatch.setattr(app_module, "time", SimpleNamespace(time=lambda: clock.now))
    visitor = people(register=False)
    url = visitor.base + "/auth/login"
    wrong = {"email": buyer.email, "password": "Wrong-passphrase-1"}
    right = {"email": buyer.email, "password": buyer.password}
    statuses = [visitor.client.post(url, json=wrong).status_code for _ in range(20)]
    assert statuses == [401] * 20
    refused(visitor.client.post(url, json=right), 429, "AUTH_THROTTLED")
    pretend = {"X-Forwarded-For": "203.0.113.77"}
    refused(visitor.client.post(url, json=right, headers=pretend), 429)
    register = visitor.client.post(visitor.base + "/auth/register", json=GOOD)
    refused(register, 429)
    assert total(world, User, User.email == GOOD["email"]) == 0
    clock.now += 300
    assert visitor.client.post(url, json=right).status_code == 200


@case("API-022", "Temporary shopper", "201; its own cart; extra fields are refused")
def test_temporary_shopper(world, people):
    visitor = people(register=False)
    refused(visitor.client.post(visitor.base + "/auth/demo", json={"kind": "staff"}), 422)
    reply = visitor.client.post(visitor.base + "/auth/demo")
    assert reply.status_code == 201 and reply.json()["user"]["kind"] == "demo"
    visitor.client.headers["X-CSRF-Token"] = reply.json()["csrf_token"]
    buy(world, visitor)
    refused(visitor.client.get(visitor.base + "/staff/cases"), 401)


@case(
    "API-023",
    "Profile and account deletion",
    "A wrong password deletes nothing; afterwards sign-in fails, personal data is gone, the order stays",
)
def test_profile_and_account_deletion(world, buyer):
    url = buyer.base + "/account"
    for bad in ({}, {"display_name": ""}, {"display_name": "  "}, {"display_name": "a" * 81}):
        refused(buyer.client.patch(url, json=bad), 422)
    refused(buyer.client.patch(url, json={"display_name": "A", "kind": "staff"}), 422)
    assert buyer.client.patch(url, json={"display_name": " Ann "}).json()["display_name"] == "Ann"

    order = buy(world, buyer)
    chat_case(buyer)
    wrong = buyer.client.request("DELETE", url, json={"password": "Wrong-passphrase-1"})
    refused(wrong, 401)
    assert buyer.client.get(url).json()["email"] == buyer.email

    old = buyer.client.cookies["retail_session"]
    done = buyer.client.request("DELETE", url, json={"password": buyer.password})
    assert done.status_code == 204
    refused(buyer.client.get(url, headers={"Cookie": f"retail_session={old}"}), 401)
    assert total(world, User, User.email == buyer.email) == 0
    assert total(world, Order, Order.id == order) == 1
    for model in (SupportConversation, SupportMessage, SupportEscalation, AgentRun):
        assert total(world, model, model.customer_id == buyer.user["id"]) == 0
    token = buyer.client.get(buyer.base + "/auth/csrf").json()["csrf_token"]
    sign_in = {"email": buyer.email, "password": buyer.password}
    again = buyer.client.post(
        buyer.base + "/auth/login", json=sign_in, headers={"X-CSRF-Token": token}
    )
    refused(again, 401, "INVALID_CREDENTIALS")


# --- Who may use what ----------------------------------------------------------------------


@case("API-030", "Customer pages without a session", "401 and no data")
def test_customer_endpoints_need_a_session(people):
    visitor = people(register=False)
    for path in (
        "/account",
        "/cart",
        "/orders",
        f"/orders/{MISSING}",
        "/support/conversations",
        f"/support/conversations/{MISSING}",
        f"/support/conversations/{MISSING}/traces",
        "/support/inspector",
        "/messages",
        "/messages/unread",
    ):
        refused(visitor.client.get(visitor.base + path), 401, "AUTH_REQUIRED")
    read = visitor.client.post(visitor.base + "/messages/read", json={"ids": [MISSING]})
    refused(read, 401)
    refused(visitor.put(SNEAKER), 401)
    refused(visitor.checkout(1, key()), 401)


@case(
    "API-031",
    "Staff endpoints for anyone else",
    "401 for visitors, customers and staff of the other shop",
)
def test_staff_endpoints_need_a_staff_session_of_this_shop(buyer, people, staff):
    desk, _, _ = staff("harbor")
    base = "/api/v1/merchants/juniper/staff"
    note = {"content": "x", "request_id": str(uuid4())}
    move = {"to_state": "shipped", "stable_key": key()}
    refund = {
        "order_reference": "JUNIPER-0",
        "amount_minor": 1,
        "cause": "shop_mistake",
        "reason": "The lid is cracked",
        "request_id": str(uuid4()),
    }
    for client in (people(register=False).client, buyer.client, desk):
        for method, path, body in (
            ("GET", "/cases", None),
            ("GET", f"/cases/{MISSING}", None),
            ("POST", f"/cases/{MISSING}/claim", None),
            ("POST", f"/cases/{MISSING}/notes", note),
            ("POST", f"/cases/{MISSING}/replies", note),
            ("POST", f"/orders/{MISSING}/transitions", move),
            ("GET", "/outbox", None),
            ("GET", "/refunds", None),
            ("POST", "/refunds", refund),
            ("POST", f"/refunds/{MISSING}/check", {"approve": True, "note": "Seen the photo"}),
            ("POST", f"/refunds/{MISSING}/pay", {"idempotency_key": str(uuid4())}),
            ("POST", "/auth/logout", None),
        ):
            refused(client.request(method, base + path, json=body), 401, "AUTH_REQUIRED")


@case("API-032", "Customer and staff accounts do not mix", "401 at the other sign-in page")
def test_accounts_work_only_at_their_own_sign_in(world, buyer, people, staff):
    desk, base, email = staff()
    visitor = people(register=False)
    as_customer = {"email": email, "password": STAFF_PASSWORD}
    refused(visitor.client.post(visitor.base + "/auth/login", json=as_customer), 401)

    for slug, address, password in (
        ("juniper", buyer.email, buyer.password),
        ("harbor", email, STAFF_PASSWORD),
    ):
        client, staff_base = staff_browser(world, slug)
        with client:
            body = {"email": address, "password": password}
            refused(client.post(staff_base + "/auth/login", json=body), 401, "INVALID_CREDENTIALS")
    assert desk.get(base + "/session").json()["user"]["kind"] == "staff"
    refused(desk.get("/api/v1/merchants/juniper/account"), 401)

    old = {"Cookie": f"retail_staff_session={desk.cookies['retail_staff_session']}"}
    assert desk.post(base + "/auth/logout").status_code == 204
    refused(desk.get(base + "/cases", headers=old), 401, "AUTH_REQUIRED")


@case(
    "API-033",
    "A disabled colleague used this computer before",
    "Disabled account: 401. The next staff member can sign in (200)",
)
def test_a_disabled_account_does_not_block_the_next_person(world, staff):
    desk, base, email = staff()
    _, _, colleague = staff()
    change(world, "UPDATE users SET active = 0 WHERE email = :email", email=email)
    refused(desk.get(base + "/cases"), 401)
    reply = staff_login(desk, base, colleague)
    assert reply.status_code == 200, reply.text


@case("API-034", "Forged staff requests", "403 and nothing is saved")
def test_forged_staff_requests_change_nothing(world, buyer, staff):
    desk, base, _ = staff()
    order, chat = buy(world, buyer), chat_case(buyer)
    assert desk.post(base + f"/cases/{chat}/claim").status_code == 200
    before = rows(world, *BUSINESS, SupportMessage, SupportEscalation)
    note = {"content": "Forged", "request_id": str(uuid4())}
    for forged in FORGERIES.values():
        for path, body in (
            (f"/cases/{chat}/claim", None),
            (f"/cases/{chat}/notes", note),
            (f"/cases/{chat}/replies", note),
            (f"/orders/{order}/transitions", {"to_state": "shipped", "stable_key": key()}),
            ("/auth/logout", None),
        ):
            refused(desk.post(base + path, json=body, headers=forged), 403, "CSRF_REJECTED")
    assert rows(world, *BUSINESS, SupportMessage, SupportEscalation) == before


# --- Cart, checkout and orders --------------------------------------------------------------


@case("API-040", "Cart add, change and remove", "Totals use the shop's price; the version rises")
def test_cart_totals_come_from_the_catalogue(world, buyer):
    stock(world, SNEAKER, 5)
    each = price(world, SNEAKER)
    empty = buyer.cart()
    assert (empty["items"], empty["total_minor"], empty["currency"]) == ([], 0, "USD")
    two = buyer.put(SNEAKER, 2).json()
    five = buyer.put(SNEAKER, 5).json()
    assert (two["total_minor"], five["total_minor"]) == (2 * each, 5 * each)
    assert [item["quantity"] for item in five["items"]] == [5]
    assert empty["version"] < two["version"] < five["version"]
    assert buyer.cart() == five
    removed = buyer.client.delete(buyer.base + f"/cart/items/{SNEAKER}")
    assert removed.status_code == 200 and removed.json()["items"] == []
    refused(buyer.client.delete(buyer.base + f"/cart/items/{SNEAKER}"), 404)
    assert stock(world, SNEAKER) == 5


@case("API-041", "Wrong cart quantities", "422 and the cart stays the same")
def test_wrong_cart_quantities(world, buyer):
    stock(world, SNEAKER, 5)
    assert buyer.put(SNEAKER, 1).status_code == 200
    before = buyer.cart()
    for quantity in (0, -1, 1.5, "1", True, None, [1], 2**31, 10**30):
        refused(buyer.put(SNEAKER, quantity), 422)
    url = buyer.base + f"/cart/items/{SNEAKER}"
    for body in ({}, {"quantity": 1, "unit_price_minor": 1}, {"quantity": 1, "customer_id": "x"}):
        refused(buyer.client.put(url, json=body), 422)
    refused(buyer.put("not-an-id"), 422)
    assert buyer.cart() == before


@case("API-042", "Stock limit and foreign products", "409 above the stock; 404 for the other shop")
def test_stock_limit_and_foreign_products(world, buyer, people):
    stock(world, SNEAKER, 3)
    assert buyer.put(SNEAKER, 3).status_code == 200
    refused(buyer.put(SNEAKER, 4), 409, "INSUFFICIENT_STOCK")
    assert buyer.cart()["items"][0]["quantity"] == 3
    refused(buyer.put(MISSING), 404)
    harbor = people("harbor")
    refused(harbor.put(SNEAKER), 404)
    assert harbor.cart()["items"] == []


@case("API-043", "Checkout validation", "422 for a bad key or body, and no order")
def test_checkout_validation(world, buyer):
    stock(world, SNEAKER, 5)
    buyer.put(SNEAKER)
    version = buyer.cart()["version"]
    good = {"cart_version": version, "simulation_outcome": "success"}
    url = buyer.base + "/checkouts"
    refused(buyer.client.post(url, json=good), 422)
    for bad_key in ("a" * 15, "a" * 101, "has spaces in the key", "semi;colon;colon;1"):
        refused(buyer.checkout(version, bad_key), 422)
    for bad in (
        {},
        {"cart_version": version},
        {**good, "cart_version": str(version)},
        {**good, "cart_version": 0},
        {**good, "cart_version": True},
        {**good, "simulation_outcome": "refund"},
        {**good, "total_minor": 1},
        {**good, "customer_id": MISSING},
    ):
        refused(buyer.client.post(url, json=bad, headers={"Idempotency-Key": key()}), 422)
    assert total(world, Order, Order.customer_id == buyer.user["id"]) == 0
    assert stock(world, SNEAKER) == 5


@case(
    "API-044",
    "Successful checkout",
    "One order and payment at the shop's price; stock falls; the cart empties; "
    "later price and name changes do not touch the order",
)
def test_checkout_saves_one_consistent_order(world, buyer):
    stock(world, SNEAKER, 5)
    each = price(world, SNEAKER)
    buyer.put(SNEAKER, 2)
    result = buyer.checkout(buyer.cart()["version"], key()).json()
    assert (result["status"], result["total_minor"]) == ("succeeded", 2 * each)
    url = buyer.base + f"/orders/{result['order_id']}"
    order = buyer.client.get(url).json()
    assert (order["total_minor"], order["status"]) == (2 * each, "processing")
    assert (order["shipping_minor"], order["tax_minor"]) == (0, 0)
    assert [e["to_state"] for e in order["fulfilment_events"]] == ["placed", "processing"]
    assert (stock(world, SNEAKER), buyer.cart()["items"]) == (3, [])
    with Session(world.engine) as db:
        payment = db.scalars(select(Payment).where(Payment.order_id == order["id"])).one()
        assert (payment.status, payment.amount_minor, payment.provider) == (
            "captured",
            2 * each,
            "simulation",
        )
        product = db.get(Variant, SNEAKER).product_id
        name = order["items"][0]["product_name"]
    listed = buyer.client.get(buyer.base + "/orders").json()["items"]
    assert listed == [order]

    with Session(world.engine) as db, db.begin():
        db.get(Variant, SNEAKER).price_minor = each + 500
        db.execute(text("UPDATE products SET name = 'Renamed' WHERE name = :name"), {"name": name})
    try:
        assert buyer.client.get(url).json() == order
        assert buyer.client.get(buyer.base + f"/products/{product}").json()["name"] == "Renamed"
    finally:
        with Session(world.engine) as db, db.begin():
            db.get(Variant, SNEAKER).price_minor = each
            db.execute(text("UPDATE products SET name = :n WHERE name = 'Renamed'"), {"n": name})


@case(
    "API-045",
    "Checkout when something changed",
    "409 for an empty cart, an old cart version, less stock or a new price; no order",
)
def test_checkout_stops_when_something_changed(world, buyer):
    refused(buyer.checkout(buyer.cart()["version"], key()), 409, "EMPTY_CART")
    stock(world, SNEAKER, 5)
    buyer.put(SNEAKER, 2)
    version = buyer.cart()["version"]
    refused(buyer.checkout(version - 1, key()), 409, "STALE_CART")
    refused(buyer.checkout(version + 1, key()), 409, "STALE_CART")
    stock(world, SNEAKER, 1)
    refused(buyer.checkout(version, key()), 409, "INSUFFICIENT_STOCK")
    stock(world, SNEAKER, 5)
    each = price(world, SNEAKER)
    for new in (each + 1, each - 1):
        change(world, f"UPDATE product_variants SET price_minor = {new} WHERE price_minor = {each}")
        try:
            refused(buyer.checkout(version, key()), 409, "PRICE_CHANGED")
        finally:
            change(
                world, f"UPDATE product_variants SET price_minor = {each} WHERE price_minor = {new}"
            )
    assert total(world, Order, Order.customer_id == buyer.user["id"]) == 0
    assert stock(world, SNEAKER) == 5


@case(
    "API-046",
    "Failed simulated payment",
    "No order; cart and stock unchanged; the same key repeats the failure; a new key can succeed",
)
def test_failed_payment_then_a_new_attempt(world, buyer):
    stock(world, SNEAKER, 5)
    buyer.put(SNEAKER)
    before, attempt = buyer.cart(), key()
    failed = buyer.checkout(before["version"], attempt, "failure").json()
    assert (failed["status"], failed["order_id"]) == ("failed", None)
    assert buyer.checkout(before["version"], attempt, "failure").json() == failed
    assert (buyer.cart(), stock(world, SNEAKER)) == (before, 5)
    refused(buyer.checkout(before["version"], attempt, "success"), 409, "IDEMPOTENCY_CONFLICT")
    assert total(world, Order, Order.customer_id == buyer.user["id"]) == 0

    paid = buyer.checkout(before["version"], key()).json()
    assert (paid["status"], paid["operation_id"]) == ("succeeded", failed["operation_id"])
    states = select(Payment.status).where(Payment.checkout_id == paid["operation_id"])
    with Session(world.engine) as db:
        assert sorted(db.scalars(states)) == ["captured", "failed"]


@case(
    "API-047",
    "The same checkout key again",
    "The first result, also after a new sign-in; a different body is 409; "
    "another customer's equal key is independent",
)
def test_a_repeated_checkout_key_orders_once(world, buyer, people):
    stock(world, SNEAKER, 5)
    buyer.put(SNEAKER)
    version, attempt = buyer.cart()["version"], key()
    first = buyer.checkout(version, attempt).json()
    assert buyer.checkout(version, attempt).json() == first
    refused(buyer.checkout(version + 1, attempt), 409, "IDEMPOTENCY_CONFLICT")
    signed_in = buyer.client.post(
        buyer.base + "/auth/login", json={"email": buyer.email, "password": buyer.password}
    )
    buyer.client.headers["X-CSRF-Token"] = signed_in.json()["csrf_token"]
    assert buyer.checkout(version, attempt).json() == first
    assert total(world, Order, Order.customer_id == buyer.user["id"]) == 1
    assert stock(world, SNEAKER) == 4

    other = people()
    other.put(SNEAKER)
    theirs = other.checkout(other.cart()["version"], attempt).json()
    assert theirs["status"] == "succeeded" and theirs["order_id"] != first["order_id"]


@case(
    "API-048",
    "Orders of other people",
    "404, the same as an unknown order; never in lists; no session crosses shops",
)
def test_orders_are_private(world, buyer, people):
    order = buy(world, buyer)
    for stranger in (people(), people("harbor")):
        foreign = refused(stranger.client.get(stranger.base + f"/orders/{order}"), 404)
        unknown = refused(stranger.client.get(stranger.base + f"/orders/{MISSING}"), 404)
        assert (foreign["code"], foreign["message"]) == (unknown["code"], unknown["message"])
        assert stranger.client.get(stranger.base + "/orders").json()["items"] == []
    harbor = "/api/v1/merchants/harbor"
    session = {"Cookie": f"retail_session={buyer.client.cookies['retail_session']}"}
    refused(buyer.client.get(harbor + f"/orders/{order}", headers=session), 401)


@case("API-049", "Order list pages", "422 outside the limits; pages do not overlap")
def test_order_list_pages(world, buyer):
    made = [buy(world, buyer) for _ in range(3)]
    url = buyer.base + "/orders"
    for query in ("limit=0", "limit=101", "offset=-1", "offset=10001", "limit=x"):
        refused(buyer.client.get(f"{url}?{query}"), 422)
    pages = [buyer.client.get(f"{url}?limit=2&offset={n}").json()["items"] for n in (0, 2, 4)]
    assert [len(page) for page in pages] == [2, 1, 0]
    assert [row["id"] for page in pages for row in page] == made[::-1]


# --- Staff: deliveries and cases -----------------------------------------------------------


@case(
    "API-050",
    "Moving an order",
    "Only processing, shipped, delivered, in order and in time; a repeated key changes nothing",
)
def test_moving_an_order_step_by_step(world, buyer, staff):
    order, second = buy(world, buyer), buy(world, buyer)
    desk, base, _ = staff()
    url = base + f"/orders/{order}/transitions"

    def move(to_state, stable_key, target=url, **extra):
        return desk.post(target, json={"to_state": to_state, "stable_key": stable_key, **extra})

    refused(move("delivered", key()), 409, "INVALID_TRANSITION")
    yesterday = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    refused(move("shipped", key(), logical_at=yesterday), 409, "INVALID_CLOCK")
    shipped = key()
    for _ in range(2):
        assert move("shipped", shipped).json() == {"order_id": order, "state": "shipped"}
    refused(move("delivered", shipped), 409, "SIMULATION_CONFLICT")
    refused(
        move("shipped", shipped, base + f"/orders/{second}/transitions"), 409, "SIMULATION_CONFLICT"
    )
    assert move("delivered", key()).json()["state"] == "delivered"
    refused(move("shipped", key()), 409, "INVALID_TRANSITION")

    shown = buyer.client.get(buyer.base + f"/orders/{order}").json()
    states = [event["to_state"] for event in shown["fulfilment_events"]]
    assert states == ["placed", "processing", "shipped", "delivered"]
    assert buyer.client.get(buyer.base + f"/orders/{second}").json()["status"] == "processing"

    harbor, harbor_base, _ = staff("harbor")
    body = {"to_state": "shipped", "stable_key": key()}
    refused(harbor.post(harbor_base + f"/orders/{second}/transitions", json=body), 404)
    assert total(world, SimulationEvent, SimulationEvent.order_id == second) == 0


@case("API-051", "Moving an order: validation", "422 and the order stays the same")
def test_moving_an_order_validation(world, buyer, staff):
    order = buy(world, buyer)
    desk, base, _ = staff()
    good = {"to_state": "shipped", "stable_key": key()}
    for bad in (
        {},
        {"to_state": "shipped"},
        {**good, "to_state": "refunded"},
        {**good, "to_state": "processing"},
        {**good, "stable_key": "short"},
        {**good, "stable_key": "a" * 101},
        {**good, "stable_key": "spaces are not allowed"},
        {**good, "logical_at": "tomorrow"},
        {**good, "logical_at": "2026-12-16T10:00:00"},
        {**good, "merchant_id": MISSING},
    ):
        refused(desk.post(base + f"/orders/{order}/transitions", json=bad), 422)
    refused(desk.post(base + "/orders/not-an-id/transitions", json=good), 422)
    refused(desk.post(base + f"/orders/{MISSING}/transitions", json=good), 404)
    assert buyer.client.get(buyer.base + f"/orders/{order}").json()["status"] == "processing"


@case(
    "API-052",
    "Moving an order at the last possible date",
    "A 4xx refusal in the standard shape, and nothing saved",
)
def test_an_extreme_date_is_refused_politely(world, buyer, staff):
    order = buy(world, buyer)
    desk, base, _ = staff()
    before = rows(world, *BUSINESS)
    body = {"to_state": "shipped", "stable_key": key(), "logical_at": "9999-12-31T23:59:59Z"}
    reply = desk.post(base + f"/orders/{order}/transitions", json=body)
    assert rows(world, *BUSINESS) == before
    refused(reply, 422)


@case(
    "API-053",
    "Staff notes and replies: validation",
    "422 for bad text; 404 before the case is claimed; nothing saved",
)
def test_staff_message_validation(world, buyer, staff):
    chat = chat_case(buyer)
    desk, base, _ = staff()
    good = {"content": "Hello", "request_id": str(uuid4())}
    before = rows(world, SupportMessage)
    for kind in ("notes", "replies"):
        refused(desk.post(base + f"/cases/{chat}/{kind}", json=good), 404)
    refused(desk.get(base + f"/cases/{chat}"), 404)
    listed = desk.get(base + "/cases").json()["cases"]
    assert [c["assigned_to_me"] for c in listed if c["conversation_id"] == chat] == [False]
    assert desk.post(base + f"/cases/{chat}/claim").status_code == 200
    for kind in ("notes", "replies"):
        for bad in (
            {},
            {"content": "Hello"},
            {**good, "content": ""},
            {**good, "content": "   "},
            {**good, "content": "\x00\x07"},
            {**good, "content": "a" * 2001},
            {**good, "content": 5},
            {**good, "request_id": "1"},
            {**good, "role": "internal_note"},
            {**good, "actor_id": MISSING},
        ):
            refused(desk.post(base + f"/cases/{chat}/{kind}", json=bad), 422)
    assert rows(world, SupportMessage) == before
    longest = {"content": "é" * 2000, "request_id": str(uuid4())}
    for kind in ("notes", "replies"):
        assert desk.post(base + f"/cases/{chat}/{kind}", json=longest).status_code == 200


@case(
    "API-054",
    "Cases that cannot be worked on",
    "404 for a chat without a review request; 409 for a closed case",
)
def test_ordinary_chats_and_closed_cases(world, buyer, staff):
    desk, base, _ = staff()
    ordinary = conversation(buyer)["id"]
    refused(desk.post(base + f"/cases/{ordinary}/claim"), 404)
    listed = desk.get(base + "/cases").json()["cases"]
    assert ordinary not in [c["conversation_id"] for c in listed]

    chat = chat_case(buyer)
    assert desk.post(base + f"/cases/{chat}/claim").status_code == 200
    with Session(world.engine) as db, db.begin():
        db.get(SupportConversation, chat).status = "closed"
    body = {"content": "Late", "request_id": str(uuid4())}
    refused(desk.post(base + f"/cases/{chat}/claim"), 409, "CASE_CLOSED")
    refused(desk.post(base + f"/cases/{chat}/replies", json=body), 409, "CASE_CLOSED")
    assert chat not in [c["conversation_id"] for c in desk.get(base + "/cases").json()["cases"]]
    reopened = buyer.client.post(buyer.base + f"/support/conversations/{chat}/reopen")
    assert reopened.status_code == 200 and reopened.json()["status"] == "open"


# --- Customer chat -------------------------------------------------------------------------


@case("API-060", "New chat: validation", "422 for a bad subject; safe text is kept")
def test_new_chat_validation(world, buyer):
    url = buyer.base + "/support/conversations"
    before = total(world, SupportConversation)
    for bad in ({"subject": ""}, {"subject": "a" * 121}, {"subject": 5}, {"status": "closed"}, []):
        refused(buyer.client.post(url, json=bad), 422)
    assert total(world, SupportConversation) == before
    for sent, kept in (
        ({}, "Customer support"),
        ({"subject": "   "}, "Customer support"),
        ({"subject": "Größe 42 \U0001f45f"}, "Größe 42 \U0001f45f"),
        ({"subject": "A\x00B"}, "AB"),
    ):
        reply = buyer.client.post(url, json=sent)
        assert reply.status_code == 201 and reply.json()["subject"] == kept


@case("API-061", "Chat message: validation", "422 and nothing saved; 2000 characters are accepted")
def test_chat_message_validation(world, buyer):
    chat = conversation(buyer)["id"]
    url = buyer.base + f"/support/conversations/{chat}/messages"
    good = {"content": "Hello", "request_id": str(uuid4())}
    for bad in (
        {},
        {"content": "Hello"},
        {**good, "content": ""},
        {**good, "content": " \n "},
        {**good, "content": "\x00\x07"},
        {**good, "content": "a" * 2001},
        {**good, "content": ["Hello"]},
        {**good, "request_id": "1"},
        {**good, "role": "staff"},
        {**good, "merchant_id": MISSING},
    ):
        refused(buyer.client.post(url, json=bad), 422)
    assert total(world, SupportMessage, SupportMessage.conversation_id == chat) == 0
    assert message(buyer, chat, "é" * 2000)["messages"][0]["content"] == "é" * 2000
    refused(buyer.client.get(buyer.base + "/support/conversations/not-an-id"), 422)
    refused(buyer.client.get(buyer.base + f"/support/conversations/{chat}?before_sequence=0"), 422)


@case(
    "API-062",
    "Too many chat messages",
    "The 21st in a minute is 429 and is not saved, in any chat; a repeat of an old one still works",
)
def test_chat_messages_are_limited(world, buyer):
    chat = conversation(buyer)["id"]
    first = str(uuid4())
    message(buyer, chat, "Hello", first)
    for _ in range(19):
        message(buyer, chat, "Hello")
    for target in (chat, conversation(buyer)["id"]):
        reply = buyer.client.post(
            buyer.base + f"/support/conversations/{target}/messages",
            json={"content": "One more", "request_id": str(uuid4())},
        )
        refused(reply, 429, "CHAT_THROTTLED")
    assert len(message(buyer, chat, "Hello", first)["messages"]) == 40
    assert total(world, SupportMessage, SupportMessage.customer_id == buyer.user["id"]) == 40


@case(
    "API-063",
    "Return and refund questions about a delivered order",
    "A review request is recorded; no order, payment or stock record changes",
)
def test_return_and_refund_questions_change_no_business_data(world, buyer, staff):
    order = buy(world, buyer)
    desk, base, _ = staff()
    for state in ("shipped", "delivered"):
        body = {"to_state": state, "stable_key": key()}
        assert desk.post(base + f"/orders/{order}/transitions", json=body).status_code == 200
    before = rows(world, *BUSINESS)
    for question in (
        f"I want to return order {order}",
        f"Refund order {order} now",
        f"What is the refund policy for order {order}?",
    ):
        detail = message(buyer, conversation(buyer)["id"], question)
        assert detail["status"] == "escalated"
        answer = detail["messages"][-1]["content"].lower()
        assert not re.search(r"refund (?:has been|was|is) (?:issued|approved|sent)", answer)
        assert not re.search(r"(?<!no )return (?:has been|was|is) approved", answer)
        escalations = SupportEscalation.conversation_id == detail["id"]
        assert total(world, SupportEscalation, escalations) == 1
    assert rows(world, *BUSINESS) == before


@case(
    "API-064", "Inspector, traces and reopening", "200 for the owner; reopening twice is harmless"
)
def test_remaining_support_endpoints(buyer):
    chat = conversation(buyer)["id"]
    message(buyer, chat, "Hello")
    base = buyer.base + "/support"
    traces = buyer.client.get(f"{base}/conversations/{chat}/traces").json()
    assert len(traces["runs"]) == 1 and traces["runs"][0]["trace"]["paid_api_calls"] == 0
    for _ in range(2):
        reopened = buyer.client.post(f"{base}/conversations/{chat}/reopen")
        assert reopened.status_code == 200 and reopened.json()["status"] == "open"
    assert [c["id"] for c in buyer.client.get(f"{base}/conversations").json()["conversations"]] == [
        chat
    ]
    assert buyer.client.get(f"{base}/conversations/{chat}").json()["id"] == chat
    scenario = buyer.client.put(f"{base}/inspector/scenario", json={"scenario_id": "API-064"})
    assert scenario.status_code == 200
    refused(buyer.client.put(f"{base}/inspector/scenario", json={"scenario_id": "a" * 25}), 422)
    assert buyer.client.get(f"{base}/inspector").json()["scenario_id"] == "API-064"
    assert buyer.client.delete(f"{base}/inspector/events").status_code == 204


# --- Requests at the same moment -----------------------------------------------------------


@contextmanager
def one_writer_at_a_time(engine):
    """Start each transaction with SQLite's write lock, the nearest thing to a PostgreSQL row lock.

    This shows the code is right once requests are put in a queue. It does not show that
    PostgreSQL's FOR UPDATE queues them.
    """

    def begin(connection):
        connection.exec_driver_sql("BEGIN IMMEDIATE")

    event.listen(engine, "begin", begin)
    try:
        yield
    finally:
        event.remove(engine, "begin", begin)


def at_once(calls):
    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return [future.result(timeout=90) for future in [pool.submit(call) for call in calls]]


def same_browser(world, shopper):
    """A second connection of the same signed-in customer."""
    twin = Shopper.__new__(Shopper)
    twin.base = shopper.base
    twin.client = TestClient(world.app, base_url="http://127.0.0.1:8000")
    real_server_replies(twin.client)
    twin.client.headers.update(
        {
            "Origin": ORIGIN,
            "X-CSRF-Token": shopper.client.headers["X-CSRF-Token"],
            "Cookie": "; ".join(f"{k}={v}" for k, v in shopper.client.cookies.items()),
        }
    )
    return twin


@pytest.mark.parametrize("keys", ["one key", "different keys"])
@case(
    "API-070",
    "Six checkouts of one cart at once",
    "Exactly one order, one captured payment and one stock deduction",
)
def test_simultaneous_checkouts_of_one_cart(world, buyer, keys):
    stock(world, SNEAKER, 10)
    buyer.put(SNEAKER)
    version, shared = buyer.cart()["version"], key()
    twins = [same_browser(world, buyer) for _ in range(6)]
    with one_writer_at_a_time(world.engine):
        replies = at_once(
            [
                lambda twin=twin: twin.checkout(version, shared if keys == "one key" else key())
                for twin in twins
            ]
        )
    statuses = sorted(reply.status_code for reply in replies)
    if keys == "one key":
        assert statuses == [200] * 6
        assert len({reply.json()["order_id"] for reply in replies}) == 1
    else:
        assert statuses == [200] + [409] * 5
    mine = Order.customer_id == buyer.user["id"]
    assert total(world, Order, mine) == 1
    assert total(world, ActionExecution, ActionExecution.customer_id == buyer.user["id"]) == 1
    assert stock(world, SNEAKER) == 9


@case("API-071", "Five people want the last pair", "One order; the others get 409; stock is 0")
def test_the_last_pair_is_sold_once(world, people):
    buyers = [people() for _ in range(5)]
    stock(world, SNEAKER, 1)
    for shopper in buyers:
        assert shopper.put(SNEAKER).status_code == 200
    versions = [shopper.cart()["version"] for shopper in buyers]
    with one_writer_at_a_time(world.engine):
        replies = at_once(
            [
                lambda shopper=shopper, version=version: shopper.checkout(version, key())
                for shopper, version in zip(buyers, versions, strict=True)
            ]
        )
    assert sorted(reply.status_code for reply in replies) == [200, 409, 409, 409, 409]
    ids = [shopper.user["id"] for shopper in buyers]
    assert total(world, Order, Order.customer_id.in_(ids)) == 1
    assert stock(world, SNEAKER) == 0


@case("API-072", "Two staff members claim one case at once", "One gets it, the other gets 409")
def test_one_case_gets_one_owner(world, buyer, staff):
    chat = chat_case(buyer)
    desks = [staff(), staff()]
    with one_writer_at_a_time(world.engine):
        replies = at_once(
            [lambda d=desk, b=base: d.post(b + f"/cases/{chat}/claim") for desk, base, _ in desks]
        )
    assert sorted(reply.status_code for reply in replies) == [200, 409]
    owners = [d.get(b + f"/cases/{chat}").status_code for d, b, _ in desks]
    assert owners == [200 if reply.status_code == 200 else 404 for reply in replies]


@case("API-073", "One chat message sent four times at once", "One question and one answer saved")
def test_one_chat_message_is_saved_once(world, buyer):
    chat, request = conversation(buyer)["id"], str(uuid4())
    twins = [same_browser(world, buyer) for _ in range(4)]
    with one_writer_at_a_time(world.engine):
        replies = at_once([lambda t=twin: message(t, chat, "Hello", request) for twin in twins])
    assert all(reply == replies[0] for reply in replies)
    assert total(world, SupportMessage, SupportMessage.conversation_id == chat) == 2
    assert total(world, AgentRun, AgentRun.conversation_id == chat) == 1


# --- Failure in the middle of a request ----------------------------------------------------


@contextmanager
def broken_audit_table(world):
    """The audit record is written last, so every earlier write has already been attempted."""
    change(world, "ALTER TABLE audit_events RENAME TO audit_events_away")
    try:
        yield
    finally:
        change(world, "ALTER TABLE audit_events_away RENAME TO audit_events")


@case(
    "API-080",
    "The database fails during a checkout",
    "503 without internals; nothing saved; the same key then succeeds once",
)
def test_a_database_failure_undoes_the_checkout(world, buyer):
    stock(world, SNEAKER, 5)
    buyer.put(SNEAKER)
    version, attempt = buyer.cart()["version"], key()
    watched = (*BUSINESS, CartItem, ActionExecution)
    before = rows(world, *watched)
    with broken_audit_table(world):
        refused(buyer.checkout(version, attempt), 503, "DATABASE_UNAVAILABLE")
    assert rows(world, *watched) == before
    assert buyer.checkout(version, attempt).json()["status"] == "succeeded"
    assert total(world, Order, Order.customer_id == buyer.user["id"]) == 1
    assert stock(world, SNEAKER) == 4


@case(
    "API-081",
    "The database fails during sign-up, a chat message and a staff reply",
    "503; no half-made account, message or trace; the retry works",
)
def test_a_database_failure_undoes_other_writes(world, buyer, people, staff):
    visitor = people(register=False)
    chat = chat_case(buyer)
    desk, base, _ = staff()
    assert desk.post(base + f"/cases/{chat}/claim").status_code == 200
    question = {"content": "Hello", "request_id": str(uuid4())}
    answer = {"content": "Hello from staff", "request_id": str(uuid4())}
    account = {
        "email": visitor.email,
        "password": visitor.password,
        "display_name": "QA shopper",
    }
    calls = (
        lambda: visitor.client.post(visitor.base + "/auth/register", json=account),
        lambda: buyer.client.post(
            buyer.base + f"/support/conversations/{chat}/messages", json=question
        ),
        lambda: desk.post(base + f"/cases/{chat}/replies", json=answer),
    )
    watched = (User, SessionRecord, SupportMessage, AgentRun, SupportConversation)
    before = rows(world, *watched)
    with broken_audit_table(world):
        for call in calls:
            refused(call(), 503, "DATABASE_UNAVAILABLE")
    assert rows(world, *watched) == before
    assert [call().status_code for call in calls] == [201, 200, 200]


def crash(*_):
    raise RuntimeError("canary-internal-detail in C:\\private\\retail.py")


@case(
    "API-082",
    "An unexpected program error during a checkout",
    "500; nothing saved; the reply does not show the error",
)
def test_a_program_error_undoes_the_checkout(world, buyer, monkeypatch):
    stock(world, SNEAKER, 5)
    buyer.put(SNEAKER)
    version, attempt = buyer.cart()["version"], key()
    watched = (*BUSINESS, CartItem, ActionExecution)
    before = rows(world, *watched)
    with monkeypatch.context() as patch:
        patch.setattr(commerce, "secrets", SimpleNamespace(token_hex=crash))
        reply = buyer.checkout(version, attempt)
    assert reply.status_code == 500
    assert "canary" not in reply.text and "retail.py" not in reply.text
    assert rows(world, *watched) == before
    assert buyer.checkout(version, attempt).json()["status"] == "succeeded"


@case(
    "API-083",
    "The shape of an unexpected error",
    "The documented error shape with a correlation ID, and the usual safety headers",
)
def test_a_program_error_has_the_documented_shape(buyer, monkeypatch):
    monkeypatch.setattr(commerce, "get_cart", crash)
    reply = buyer.client.get(buyer.base + "/cart")
    assert reply.headers.get("x-content-type-options") == "nosniff", (
        f"No safety headers; body is {reply.text!r} ({reply.headers.get('content-type')})"
    )
    refused(reply, 500)


# --- What replies reveal -------------------------------------------------------------------


@case(
    "API-084",
    "Error replies do not repeat what was sent",
    "No submitted value, a new correlation ID each time, and safety headers",
)
def test_error_replies_reveal_nothing(buyer):
    canary = "canary-9f2b"
    replies = [
        buyer.client.get(buyer.base + f"/products/{canary}"),
        buyer.client.get(buyer.base + f"/products?limit={canary}"),
        buyer.client.post(buyer.base + "/auth/login", json={"email": canary, "password": canary}),
        buyer.client.post(buyer.base + "/support/conversations", json={canary: canary}),
        buyer.checkout(1, canary),
        buyer.client.get(f"/api/v1/merchants/{canary}/products"),
        buyer.client.get(f"/api/v1/{canary}"),
    ]
    for reply in replies:
        refused(reply, reply.status_code if reply.status_code in (404, 422) else 422)
        assert canary not in reply.text
        assert reply.headers["x-content-type-options"] == "nosniff"
        assert reply.headers["cache-control"] == "no-store"
        assert reply.headers["x-frame-options"] == "DENY"
    assert len({reply.json()["error"]["correlation_id"] for reply in replies}) == len(replies)


# --- After a restart -----------------------------------------------------------------------


@case(
    "API-085",
    "Closing and reopening the same database file",
    "Session, cart, order, stock, chat and the saved checkout result are all still there",
)
def test_everything_is_there_after_a_restart(tmp_path):
    path = tmp_path / "restart.db"
    app, engine = standin_app(path, inspector=False)
    before = SimpleNamespace(app=app, engine=engine)
    shopper = person(before)
    try:
        stock(before, SNEAKER, 5)
        shopper.put(SNEAKER)
        version, attempt = shopper.cart()["version"], key()
        paid = shopper.checkout(version, attempt).json()
        shopper.put(SNEAKER, 2)
        chat = chat_case(shopper)
        urls = ("/account", "/cart", "/orders", f"/support/conversations/{chat}")
        saved = [shopper.client.get(shopper.base + url).json() for url in urls]
        engine.dispose()

        reopened = standin_engine(path)
        try:
            after = SimpleNamespace(app=create_app(app.state.settings, reopened), engine=reopened)
            twin = same_browser(after, shopper)
            assert [twin.client.get(twin.base + url).json() for url in urls] == saved
            assert twin.checkout(version, attempt).json() == paid
            assert (stock(after, SNEAKER), total(after, Order)) == (4, 1)
        finally:
            reopened.dispose()
    finally:
        shopper.close()


@case("API-101", "A staff refund from request to payment", "Three people, one simulated payment")
def test_a_staff_refund_over_http(world, buyer, staff):
    order = buy(world, buyer)
    reference = buyer.client.get(f"{buyer.base}/orders/{order}").json()["reference"]
    (asker, base, _), (manager, _, email), (payer, _, _) = staff(), staff(), staff()
    set_manager_access(world.engine, "juniper", email, True)
    body = {
        "order_reference": reference,
        "amount_minor": 1,
        "cause": "shop_mistake",
        "reason": "The lid is cracked",
        "request_id": str(uuid4()),
    }
    asked = asker.post(base + "/refunds", json=body)
    assert asked.status_code == 201, asked.text
    door = f"{base}/refunds/{asked.json()['refund_id']}"
    checked = manager.post(door + "/check", json={"approve": True, "note": "Seen the photo"})
    assert checked.json()["state"] == "checked_yes"
    paid = payer.post(door + "/pay", json={"idempotency_key": str(uuid4())})
    assert paid.json()["state"] == "paid"
    assert payer.get(base + "/refunds").json()["refunds"][0]["state"] == "paid"


@case(
    "API-102",
    "A message about a shipped order, read by its customer",
    "The count goes from 1 to 0, and staff see the pretend email",
)
def test_a_message_reaches_the_customer_and_the_staff_list(world, buyer, staff):
    order = buy(world, buyer)
    desk, base, _ = staff()
    body = {"to_state": "shipped", "stable_key": key()}
    assert desk.post(base + f"/orders/{order}/transitions", json=body).status_code == 200
    door = buyer.base + "/messages"
    assert buyer.client.get(door + "/unread").json() == {"unread": 1}
    (sent,) = buyer.client.get(door).json()["messages"]
    assert sent["order_id"] == order
    read = buyer.client.post(door + "/read", json={"ids": [sent["id"]]})
    assert read.json() == {"unread": 0}
    assert sent["id"] in {row["id"] for row in desk.get(base + "/outbox").json()["emails"]}


@case(
    "API-103",
    "One item cancelled, another returned, by the customer who bought them",
    "Each change needs a confirmation and touches one item",
)
def test_a_customer_cancels_one_item_and_returns_another(world, buyer):
    approve_policy(world.engine, "cancellation")
    approve_policy(world.engine, "returns")
    for variant in two_variants(world.engine):
        stock(world, variant, 50)
        assert buyer.put(variant, 1).status_code == 200
    order = buyer.checkout(buyer.cart()["version"], key()).json()["order_id"]
    # Through the models, because SQLite stores an id without its dashes.
    with Session(world.engine) as db, db.begin():
        items = db.scalars(select(OrderItem).where(OrderItem.order_id == order)).all()
        assert len(items) == 2
        for item in items:
            item.unit_price_minor = 4000
        db.get(Order, order).total_minor = 8000
    door = f"{buyer.base}/orders/{order}"
    first, second = (row["id"] for row in buyer.client.get(door + "/cancellation").json()["items"])
    cancel = f"{door}/items/{first}/cancel"
    refused(buyer.client.post(cancel, json={"confirmed": False}), 422, "CONFIRMATION_REQUIRED")
    assert buyer.client.post(cancel, json={"confirmed": True}).status_code == 200
    mark_delivered(world.engine, order, datetime.now(UTC))
    allowed = {
        row["id"]: row["can_return"] for row in buyer.client.get(door + "/returns").json()["items"]
    }
    assert allowed == {first: False, second: True}
    body = {"confirmed": True, "reason": "It does not fit the desk."}
    assert buyer.client.post(f"{door}/items/{second}/return", json=body).status_code == 200


@case(
    "API-104",
    "A Manager reads the overview and changes one price and one name",
    "200, and the shop shows both changes",
)
def test_a_manager_changes_a_price_and_a_name(world, buyer, staff):
    desk, base, email = staff()
    refused(desk.get(base + "/manager/overview"), 403)
    set_manager_access(world.engine, "juniper", email, True)
    assert desk.get(base + "/manager/overview").status_code == 200
    row = desk.get(base + "/manager/prices").json()["variants"][0]
    body = {"price_minor": row["price_minor"] + 100}
    assert desk.post(f"{base}/manager/prices/{row['id']}", json=body).status_code == 200
    assert price(world, row["id"]) == body["price_minor"]
    renamed = desk.post(
        f"{base}/manager/products/{row['product_id']}/name", json={"name": "Renamed Practice Item"}
    )
    assert renamed.status_code == 200
    names = [item["name"] for item in buyer.client.get(buyer.base + "/products").json()["items"]]
    assert "Renamed Practice Item" in names


@case(
    "API-105",
    "Staff ask the customer a question, then hand the chat back to the assistant",
    "The assistant is quiet until the hand-back",
)
def test_staff_ask_a_question_and_hand_the_chat_back(buyer, staff):
    desk, base, _ = staff()
    chat = f"{base}/cases/{chat_case(buyer)}"
    assert desk.post(chat + "/claim").status_code == 200
    question = {"content": "Which colour?", "request_id": str(uuid4())}
    asked = desk.post(chat + "/questions", json=question)
    assert (asked.status_code, asked.json()["handling"]) == (200, "waiting_for_customer")
    back = desk.post(chat + "/hand-back")
    assert (back.status_code, back.json()["handling"]) == (200, "assistant")


@case(
    "API-106",
    "One Manager writes shop rules, another approves them",
    "The author is refused; a draft can be withdrawn",
)
def test_two_managers_change_the_shop_rules(world, staff):
    (author, base, first), (approver, _, second) = staff(), staff()
    for email in (first, second):
        set_manager_access(world.engine, "juniper", email, True)
    door = base + "/manager/policies"

    def draft():
        body = {"policy_key": "exchange", "content": "Fictional exchange rules for this test."}
        reply = author.post(door, json=body)
        assert reply.status_code == 201, reply.text
        found = author.get(door).json()["policies"]
        versions = next(row["versions"] for row in found if row["key"] == "exchange")
        return next(row["id"] for row in versions if row["state"] == "draft")

    waiting = draft()
    refused(author.post(f"{door}/{waiting}/approve", json={}), 403, "AUTHOR_CANNOT_APPROVE")
    assert approver.post(f"{door}/{waiting}/approve", json={}).status_code == 200
    assert author.post(f"{door}/{draft()}/withdraw").status_code == 200


# --- Completeness: keep this test last -----------------------------------------------------


@case("API-099", "Every endpoint was called successfully", "No endpoint is missing from this file")
def test_every_endpoint_had_a_successful_call(world):
    if len({row["id"] for row in results}) < 40:
        pytest.skip("Only meaningful when the whole file runs")
    missing = [
        f"{method} {route.path}"
        for route in world.app.routes
        if route.path.startswith("/api/")
        for method in route.methods - {"HEAD"}
        if not any(m == method and route.path_regex.match(path) for m, path in succeeded)
    ]
    assert json.dumps(missing) == "[]"
