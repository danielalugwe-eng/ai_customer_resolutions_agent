"""Steps shared by the PG012 tests. Every person, order and message is invented."""

from itertools import count
from uuid import uuid4

from fastapi.testclient import TestClient
from retail.auth import PASSWORDS
from retail.models import Merchant, User
from retail.support_models import SupportEscalation
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from qa.milestone_1.conftest import Shopper
from qa.milestone_2.test_support_security import conversation

PASSWORD = "Fictional staff phrase 12"
ADDRESSES = count(1)
# Not the sneaker of the older tests: there are only 16 of those for the whole run.
VARIANTS = {
    "juniper": "63583809-6068-5623-89ef-7149c81cd981",
    "harbor": "1c802bdc-d907-5ea2-9ab6-05323a09a10d",
}


def registered(app, slug="juniper"):
    shopper = Shopper(app, slug)
    shopper.register()
    return shopper


def buy(shopper):
    assert shopper.put(VARIANTS[shopper.slug]).status_code == 200
    result = shopper.checkout(shopper.cart()["version"], "pg012-" + uuid4().hex)
    assert result.status_code == 200 and result.json()["order_id"], result.text
    return result.json()["order_id"]


def write(shopper, chat, content):
    return shopper.client.post(
        f"{shopper.base}/support/conversations/{chat}/messages",
        json={"content": content, "request_id": str(uuid4())},
    )


def waiting_case(shopper):
    chat = conversation(shopper)["id"]
    asked = write(shopper, chat, "I want to speak to a human")
    assert asked.status_code == 200 and asked.json()["status"] == "escalated"
    return chat


def assign(engine, chat, staff_id):
    with Session(engine) as db, db.begin():
        db.execute(
            update(SupportEscalation)
            .where(SupportEscalation.conversation_id == chat)
            .values(assigned_staff_id=staff_id)
        )


def new_staff(engine, slug="juniper", email=None, active=True):
    email = email or f"staff-{uuid4().hex}@example.com"
    with Session(engine) as db, db.begin():
        user = User(
            merchant_id=db.scalar(select(Merchant.id).where(Merchant.slug == slug)),
            email=email,
            display_name="Fictional staff",
            password_hash=PASSWORDS.hash(PASSWORD),
            kind="staff",
            active=active,
        )
        db.add(user)
        db.flush()
        return email, user.id


class Desk:
    """One browser of one staff member."""

    def __init__(self, app, email, slug="juniper"):
        self.base = f"/api/v1/merchants/{slug}/staff"
        self.cases = self.base + "/cases"
        self.email = email
        self.client = TestClient(
            app,
            base_url="http://127.0.0.1:8000",
            client=(f"198.51.100.{next(ADDRESSES)}", 50000),
        )
        self.client.headers["Origin"] = "http://127.0.0.1:5173"
        csrf = self.client.get(self.base + "/auth/csrf").json()["csrf_token"]
        self.client.headers["X-CSRF-Token"] = csrf

    def sign_in(self):
        reply = self.client.post(
            self.base + "/auth/login", json={"email": self.email, "password": PASSWORD}
        )
        if reply.status_code == 200:
            self.client.headers["X-CSRF-Token"] = reply.json()["csrf_token"]
        return reply.status_code

    def look(self, chat=None):
        return self.client.get(self.cases + (f"/{chat}" if chat else ""))

    def claim(self, chat):
        return self.client.post(f"{self.cases}/{chat}/claim").status_code

    def reply(self, chat, kind="replies"):
        body = {"content": "A fictional answer.", "request_id": str(uuid4())}
        return self.client.post(f"{self.cases}/{chat}/{kind}", json=body).status_code


def signed_in_desk(app, engine, slug="juniper", email=None):
    email, identifier = new_staff(engine, slug, email)
    desk = Desk(app, email, slug)
    assert desk.sign_in() == 200
    desk.user_id = identifier
    return desk
