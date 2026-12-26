"""Session 024: the Manager control room overview is read-only, shop-scoped and Manager-only.

Runs on the SQLite stand-in. Run on its own:
    backend/.venv/Scripts/python.exe -B -X utf8 -m pytest -p no:cacheprovider -q qa/session_024
"""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from retail.cli import set_manager_access
from retail.models import Inventory, Merchant, Product, Variant
from sqlalchemy import select
from sqlalchemy.orm import Session

from qa.session_005.standin import provision_staff, standin_app

PASSWORD = "Fictional-standin-manager-24"


@pytest.fixture
def standin(tmp_path_factory):
    app, engine = standin_app(tmp_path_factory.mktemp("control") / "control.db", inspector=False)
    yield app, engine
    engine.dispose()


def signed_in(standin, slug: str, manager: bool):
    app, engine = standin
    email = f"staff-{uuid4().hex[:10]}@example.com"
    provision_staff(engine, slug, email, PASSWORD)
    if manager:
        set_manager_access(engine, slug, email, True)
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    client.headers["Origin"] = "http://127.0.0.1:5173"
    base = f"/api/v1/merchants/{slug}"
    client.headers["X-CSRF-Token"] = client.get(base + "/staff/auth/csrf").json()["csrf_token"]
    reply = client.post(base + "/staff/auth/login", json={"email": email, "password": PASSWORD})
    assert reply.status_code == 200, reply.text
    client.headers["X-CSRF-Token"] = reply.json()["csrf_token"]
    return client, base


def product_count(engine, slug: str) -> int:
    with Session(engine) as db:
        merchant_id = db.scalar(select(Merchant.id).where(Merchant.slug == slug))
        return len(db.scalars(select(Product.id).where(Product.merchant_id == merchant_id)).all())


def test_a_manager_sees_the_overview_with_the_real_product_count(standin):
    client, base = signed_in(standin, "juniper", manager=True)
    reply = client.get(base + "/staff/manager/overview")
    assert reply.status_code == 200, reply.text
    body = reply.json()
    assert body["catalogue"]["products"] == product_count(standin[1], "juniper")
    assert body["ai"]["support_model_mode"] == "deterministic"
    assert isinstance(body["recent_events"], list)


def test_staff_who_are_not_managers_are_refused(standin):
    client, base = signed_in(standin, "juniper", manager=False)
    reply = client.get(base + "/staff/manager/overview")
    assert reply.status_code == 403
    assert reply.json()["error"]["code"] == "MANAGER_REQUIRED"


def test_a_customer_cannot_open_the_control_room(standin):
    app, _ = standin
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    reply = client.get("/api/v1/merchants/juniper/staff/manager/overview")
    assert reply.status_code in {401, 403}


def test_a_manager_sees_only_their_own_shop(standin):
    _, engine = standin
    with Session(engine) as db:
        merchant_id = db.scalar(select(Merchant.id).where(Merchant.slug == "harbor"))
        variant = db.scalars(
            select(Variant).where(Variant.merchant_id == merchant_id).order_by(Variant.sku)
        ).first()
        stock = db.scalar(select(Inventory).where(Inventory.variant_id == variant.id))
        stock.on_hand = 2
        stock.reserved = 0
        db.commit()
        harbor_sku = variant.sku
    client, base = signed_in(standin, "juniper", manager=True)
    body = client.get(base + "/staff/manager/overview").json()
    assert harbor_sku not in {row["sku"] for row in body["stock"]["low"]}


def test_low_stock_items_are_listed_and_healthy_ones_are_not(standin):
    _, engine = standin
    with Session(engine) as db:
        from retail.models import Merchant

        merchant_id = db.scalar(select(Merchant.id).where(Merchant.slug == "juniper"))
        variant = db.scalars(
            select(Variant).where(Variant.merchant_id == merchant_id).order_by(Variant.sku)
        ).first()
        stock = db.scalar(select(Inventory).where(Inventory.variant_id == variant.id))
        stock.on_hand = 3
        stock.reserved = 0
        db.commit()
        sku = variant.sku
    client, base = signed_in(standin, "juniper", manager=True)
    body = client.get(base + "/staff/manager/overview").json()
    listed = {row["sku"]: row["available"] for row in body["stock"]["low"]}
    assert listed.get(sku) == 3
    assert all(available <= body["stock"]["low_stock_level"] for available in listed.values())
