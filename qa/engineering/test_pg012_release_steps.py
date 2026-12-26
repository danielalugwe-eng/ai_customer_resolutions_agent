"""The steps of docs/engineering/RELEASE_PREPARATION.md, "Changing the database", with invented data.

An old database gets orders and chats. A copy is upgraded first. Then the last order arrives, the
final backup is made, the old database is upgraded, and the backup is restored next to it.
"""

import json
import os
import subprocess
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr
from retail.app import create_app
from retail.auth import PASSWORDS
from retail.models import (
    Base,
    Cart,
    Checkout,
    FulfilmentEvent,
    Merchant,
    Order,
    OrderItem,
    Payment,
    User,
    Variant,
)
from retail.seed import seed_catalogue
from retail.settings import ROOT
from retail.support_models import (
    AgentRun,
    SupportConversation,
    SupportEscalation,
    SupportMessage,
)
from sqlalchemy import create_engine, insert, select, text, update
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import CreateSchema

from qa.engineering.conftest import engineering_test_urls
from qa.engineering.pg012_helpers import VARIANTS, signed_in_desk
from qa.engineering.run_disposable_engineering_tests import RELEASE_DATABASES
from qa.engineering.run_isolated_policy_tests import BIN
from qa.milestone_1.conftest import Shopper

SCHEMA = "shop"
OLD, BEFORE_DESK, NEW = "0005_support", "0017_refund_item", "0018_case_and_policy_desk"
PASSWORD = "Fictional-old-customer-phrase-7"
# Columns that did not exist at the old version.
WITHOUT_NEW_COLUMNS = (
    "to_jsonb(t) - 'policy_context' - 'actor_id' - 'assigned_staff_id' - 'senior'"
    " - 'cancelled_at' - 'returned_at' - 'return_reason'"
    " - 'handling' - 'drafted_by' - 'approved_by'"
)
NEW_TABLES = {
    "refund_requests",
    "refund_payments",
    "customer_messages",
}


class Release:
    """One of the three databases that the run created empty for this test."""

    def __init__(self, name):
        self.name = name
        self.url, self.runtime_url = (
            url.set(database=name).update_query_dict({"options": "-csearch_path=" + SCHEMA})
            for url in engineering_test_urls()
        )
        self.engine, self.runtime = (
            create_engine(url, poolclass=NullPool, hide_parameters=True)
            for url in (self.url, self.runtime_url)
        )

    def upgrade(self, settings, version):
        address = SecretStr(self.url.render_as_string(hide_password=False))
        ours = settings.model_copy(update={"migration_database_url": address})
        with pytest.MonkeyPatch.context() as configuration:
            configuration.setattr("retail.settings.get_settings", lambda: ours)
            command.upgrade(Config(str(ROOT / "backend/alembic.ini")), version)

    def version(self):
        with self.engine.connect() as db:
            return db.scalar(text("SELECT version_num FROM alembic_version"))

    def content(self):
        """Every row of every table, without the columns and tables that only the new version has."""
        with self.engine.connect() as db:
            return {
                name: sorted(
                    json.dumps(row, sort_keys=True)
                    for row in db.scalars(text(f"SELECT {WITHOUT_NEW_COLUMNS} FROM {name} t"))
                )
                for name in Base.metadata.tables.keys() - NEW_TABLES
            }

    def tool(self, name, *arguments):
        result = subprocess.run(
            [
                str(BIN / name),
                "--no-password",
                "--host=127.0.0.1",
                f"--port={self.url.port}",
                f"--username={self.url.username}",
                f"--dbname={self.name}",
                *arguments,
            ],
            env={**os.environ, "PGPASSWORD": self.url.password},
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        assert result.returncode == 0, result.stderr

    def back_up(self, path):
        assert not path.exists()
        self.tool("pg_dump.exe", "--format=custom", f"--file={path}")

    def restore(self, path):
        self.tool("pg_restore.exe", "--exit-on-error", "--single-transaction", str(path))

    def orders_the_application_sees(self, merchant_id):
        """Before a shop is chosen, and after."""
        orders = text("SELECT reference FROM orders")
        with self.runtime.connect() as db:
            before = set(db.scalars(orders))
            db.execute(
                text("SELECT set_config('retail.merchant_id', :shop, true)"), {"shop": merchant_id}
            )
            return before, set(db.scalars(orders))


def add(db, model, **values):
    """Insert only the named columns, because the old version does not have all of today's."""
    identifier = str(uuid4())
    db.execute(insert(model.__table__).values(id=identifier, **values))
    return identifier


def old_customer(db, slug):
    """A customer as the old version saved one, with a chat that waits for a person."""
    now = datetime.now(UTC)
    shop = {"merchant_id": db.scalar(select(Merchant.id).where(Merchant.slug == slug))}
    email = f"old-{slug}@example.com"
    customer = add(
        db,
        User,
        email=email,
        display_name="Old Customer",
        password_hash=PASSWORDS.hash(PASSWORD),
        kind="customer",
        active=True,
        **shop,
    )
    owner = {**shop, "customer_id": customer}
    cart = add(db, Cart, version=1, **owner)
    chat = add(
        db,
        SupportConversation,
        reference="S-OLD-" + slug,
        subject="An old chat",
        status="escalated",
        created_at=now,
        updated_at=now,
        **owner,
    )
    in_chat = {**owner, "conversation_id": chat, "created_at": now}
    request = str(uuid4())
    for sequence, role in enumerate(("customer", "assistant"), 1):
        add(
            db,
            SupportMessage,
            request_id=request,
            request_hash="0" * 64,
            intent="general",
            sequence=sequence,
            reference=f"M-OLD-{slug}-{sequence}",
            role=role,
            content=f"Old message {sequence}",
            evidence=[],
            **in_chat,
        )
    add(
        db,
        SupportEscalation,
        reference="ESC-OLD-" + slug,
        reason="customer_requested_human",
        status="recorded",
        **in_chat,
    )
    trace = {"mode": "deterministic", "provider": {}}
    add(db, AgentRun, request_id=request, trace=trace, **in_chat)
    return {"slug": slug, "email": email, "owner": owner, "cart": cart, "chat": chat}


def claim_before_the_desk(db, person):
    """A colleague claims the chat while the database cannot yet say who handles it."""
    shop = {"merchant_id": person["owner"]["merchant_id"]}
    colleague = add(
        db,
        User,
        email=f"old-staff-{uuid4().hex[:8]}@example.com",
        display_name="Old Colleague",
        password_hash=PASSWORDS.hash(PASSWORD),
        kind="staff",
        active=True,
        **shop,
    )
    db.execute(
        update(SupportEscalation)
        .where(SupportEscalation.conversation_id == person["chat"])
        .values(assigned_staff_id=colleague)
    )


def old_order(db, person, reference, cart_version):
    """An order as the old version saved one: it knows no policy context."""
    shop = {"merchant_id": person["owner"]["merchant_id"]}
    variant = db.execute(
        select(Variant.id, Variant.sku, Variant.price_minor, Variant.attributes).where(
            Variant.id == VARIANTS[person["slug"]]
        )
    ).one()
    checkout = add(
        db, Checkout, cart_id=person["cart"], cart_version=cart_version, **person["owner"]
    )
    order = add(
        db,
        Order,
        checkout_id=checkout,
        reference=reference,
        status="processing",
        total_minor=variant.price_minor,
        currency="USD",
        **person["owner"],
    )
    add(
        db,
        OrderItem,
        order_id=order,
        variant_id=variant.id,
        product_name="An old purchase",
        sku=variant.sku,
        attributes=variant.attributes,
        quantity=1,
        unit_price_minor=variant.price_minor,
        **shop,
    )
    add(
        db,
        Payment,
        checkout_id=checkout,
        order_id=order,
        provider="simulation",
        status="captured",
        amount_minor=variant.price_minor,
        currency="USD",
        **shop,
    )
    for before, after in ((None, "placed"), ("placed", "processing")):
        add(
            db,
            FulfilmentEvent,
            order_id=order,
            from_state=before,
            to_state=after,
            occurred_at=datetime.now(UTC),
            **shop,
        )
    return order


def test_the_release_steps_keep_every_order_and_chat(engineering_environment, tmp_path):
    settings = engineering_environment["app"].state.settings
    source, rehearsal, restored = (Release(name) for name in RELEASE_DATABASES)

    # The shop before the release.
    with source.engine.begin() as db:
        db.execute(CreateSchema(SCHEMA))
    source.upgrade(settings, OLD)
    seed_catalogue(source.engine)
    with source.engine.begin() as db:
        juniper, harbor = old_customer(db, "juniper"), old_customer(db, "harbor")
        old_order(db, juniper, "OLD-juniper", 1)
        old_order(db, harbor, "OLD-harbor", 1)
    assert source.version() == OLD

    # Step 1: rehearse on a copy.
    source.back_up(tmp_path / "rehearsal.dump")
    rehearsal.restore(tmp_path / "rehearsal.dump")
    assert rehearsal.content() == source.content()
    rehearsal.upgrade(settings, BEFORE_DESK)
    assert rehearsal.content() == source.content()
    with rehearsal.engine.begin() as db:
        claim_before_the_desk(db, harbor)
    claimed = rehearsal.content()
    rehearsal.upgrade(settings, NEW)
    assert rehearsal.version() == NEW
    assert rehearsal.content() == claimed
    # A chat that a person had already claimed stays with that person.
    with rehearsal.engine.connect() as db:
        handling = db.execute(
            select(SupportEscalation.conversation_id, SupportEscalation.handling).where(
                SupportEscalation.conversation_id.in_([juniper["chat"], harbor["chat"]])
            )
        ).tuples()
        assert dict(handling.all()) == {juniper["chat"]: "assistant", harbor["chat"]: "person"}

    # Steps 2 and 3: the last order arrives, writing stops, and the final backup is made.
    with source.engine.begin() as db:
        late = old_order(db, juniper, "OLD-late", 2)
    before = source.content()
    source.back_up(tmp_path / "final.dump")

    # Steps 4 and 5: upgrade, then compare the version and every row.
    source.upgrade(settings, NEW)
    assert source.version() == NEW
    assert source.content() == before

    # Steps 6 and 7: the application starts, and people find their old orders and chats.
    app = create_app(settings, source.runtime)
    with TestClient(app, base_url="http://127.0.0.1:8000") as started:
        assert started.get("/api/v1/health").status_code == 200
    shopper = Shopper(app)
    signed_in = shopper.client.post(
        shopper.base + "/auth/login", json={"email": juniper["email"], "password": PASSWORD}
    )
    assert signed_in.status_code == 200, signed_in.text
    order = shopper.client.get(f"{shopper.base}/orders/{late}")
    assert order.status_code == 200, order.text
    assert order.json()["policy_context"]["binding_state"] == "LEGACY_UNKNOWN"
    desk = signed_in_desk(app, source.engine)
    assert desk.claim(harbor["chat"]) == 404
    assert desk.claim(juniper["chat"]) == 200
    assert desk.reply(juniper["chat"], "notes") == 200  # Too long for the old version.
    assert desk.reply(juniper["chat"]) == 200
    chat = shopper.client.get(f"{shopper.base}/support/conversations/{juniper['chat']}")
    assert [m["role"] for m in chat.json()["messages"]] == ["customer", "assistant", "staff"]

    # The way back: the final backup has the late order, and the shops are still apart.
    restored.restore(tmp_path / "final.dump")
    assert restored.version() == OLD
    assert restored.content() == before
    for database in (source, restored):
        for person, references in (
            (juniper, {"OLD-juniper", "OLD-late"}),
            (harbor, {"OLD-harbor"}),
        ):
            shop = person["owner"]["merchant_id"]
            assert database.orders_the_application_sees(shop) == (set(), references)
