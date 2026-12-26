"""Session 024: a Manager sets one product option's price, and every change is audited.

Runs on the SQLite stand-in. Run on its own:
    backend/.venv/Scripts/python.exe -B -X utf8 -m pytest -p no:cacheprovider -q qa/session_024/test_manager_prices.py
"""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from retail.cli import set_manager_access
from retail.models import AuditEvent, Merchant, Variant
from sqlalchemy import select
from sqlalchemy.orm import Session

from qa.session_005.standin import provision_staff, standin_app

PASSWORD = "Fictional-standin-manager-24"


@pytest.fixture
def standin(tmp_path_factory):
    app, engine = standin_app(tmp_path_factory.mktemp("prices") / "prices.db", inspector=False)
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


def first_variant(engine, slug):
    with Session(engine) as db:
        merchant_id = db.scalar(select(Merchant.id).where(Merchant.slug == slug))
        return db.scalars(
            select(Variant).where(Variant.merchant_id == merchant_id).order_by(Variant.sku)
        ).first()


def price_events(engine, variant_id):
    with Session(engine) as db:
        refs = db.scalars(
            select(AuditEvent.target_ref).where(AuditEvent.event == "catalogue.price_changed")
        ).all()
    return [ref for ref in refs if ref.startswith(str(variant_id) + ":")]


def test_a_manager_sees_the_price_list_for_the_shop(standin):
    client, base = signed_in(standin, "juniper", manager=True)
    body = client.get(base + "/staff/manager/prices").json()
    assert body["currency"] == "USD"
    assert len(body["variants"]) > 0
    assert all(row["sku"] and row["product"] for row in body["variants"])


def test_a_manager_changes_one_price_and_the_change_is_audited(standin):
    _, engine = standin
    client, base = signed_in(standin, "juniper", manager=True)
    variant = first_variant(engine, "juniper")
    old = variant.price_minor
    new = old + 150
    reply = client.post(f"{base}/staff/manager/prices/{variant.id}", json={"price_minor": new})
    assert reply.status_code == 200, reply.text
    assert reply.json()["price_minor"] == new
    with Session(engine) as db:
        assert db.get(Variant, variant.id).price_minor == new
    assert price_events(engine, variant.id) == [f"{variant.id}:{old}>{new}"]


def test_setting_the_same_price_changes_nothing_and_writes_nothing(standin):
    _, engine = standin
    client, base = signed_in(standin, "juniper", manager=True)
    variant = first_variant(engine, "juniper")
    reply = client.post(
        f"{base}/staff/manager/prices/{variant.id}", json={"price_minor": variant.price_minor}
    )
    assert reply.status_code == 200, reply.text
    assert price_events(engine, variant.id) == []


@pytest.mark.parametrize("bad", [-1, 1_000_001, "2500", 12.5, None])
def test_an_impossible_price_is_refused(standin, bad):
    _, engine = standin
    client, base = signed_in(standin, "juniper", manager=True)
    variant = first_variant(engine, "juniper")
    reply = client.post(f"{base}/staff/manager/prices/{variant.id}", json={"price_minor": bad})
    assert reply.status_code == 422
    with Session(engine) as db:
        assert db.get(Variant, variant.id).price_minor != bad


def test_staff_who_are_not_managers_cannot_change_prices(standin):
    _, engine = standin
    client, base = signed_in(standin, "juniper", manager=False)
    variant = first_variant(engine, "juniper")
    reply = client.post(f"{base}/staff/manager/prices/{variant.id}", json={"price_minor": 1})
    assert reply.status_code == 403
    assert reply.json()["error"]["code"] == "MANAGER_REQUIRED"
    assert client.get(base + "/staff/manager/prices").status_code == 403


def test_a_manager_cannot_change_another_shops_price(standin):
    _, engine = standin
    client, base = signed_in(standin, "juniper", manager=True)
    other = first_variant(engine, "harbor")
    reply = client.post(f"{base}/staff/manager/prices/{other.id}", json={"price_minor": 1})
    assert reply.status_code == 404
    assert reply.json()["error"]["code"] == "VARIANT_NOT_FOUND"
    with Session(engine) as db:
        assert db.get(Variant, other.id).price_minor != 1


def test_a_price_change_needs_the_csrf_token(standin):
    _, engine = standin
    client, base = signed_in(standin, "juniper", manager=True)
    variant = first_variant(engine, "juniper")
    client.headers.pop("X-CSRF-Token")
    reply = client.post(f"{base}/staff/manager/prices/{variant.id}", json={"price_minor": 1})
    assert reply.status_code in {401, 403}
    with Session(engine) as db:
        assert db.get(Variant, variant.id).price_minor != 1
