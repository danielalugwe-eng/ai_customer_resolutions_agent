"""Session 024: a Manager renames one product, and every change is audited. SQLite stand-in."""

import pytest
from retail.models import AuditEvent, OrderItem, Product, Variant
from sqlalchemy import select
from sqlalchemy.orm import Session

from qa.milestone_1.conftest import Shopper
from qa.session_024.test_manager_prices import first_variant, signed_in, standin  # noqa: F401


def product_of(engine, slug):
    with Session(engine) as db:
        return db.get(Product, first_variant(engine, slug).product_id)


def rename(client, base, product_id, name):
    return client.post(f"{base}/staff/manager/products/{product_id}/name", json={"name": name})


def records(engine):
    with Session(engine) as db:
        return db.scalars(
            select(AuditEvent.target_ref).where(AuditEvent.event == "catalogue.product_renamed")
        ).all()


def test_a_rename_reaches_the_shop_and_the_audit_log(standin):  # noqa: F811
    client, base = signed_in(standin, "juniper", manager=True)
    product = product_of(standin[1], "juniper")
    reply = rename(client, base, product.id, "  Fictional Desk Lamp ")
    assert reply.status_code == 200, reply.text
    names = [item["name"] for item in client.get(base + "/products").json()["items"]]
    assert "Fictional Desk Lamp" in names and product.name not in names
    assert records(standin[1]) == [f"{product.id}:{product.name}"[:100]]


def test_the_same_name_writes_nothing(standin):  # noqa: F811
    client, base = signed_in(standin, "juniper", manager=True)
    product = product_of(standin[1], "juniper")
    assert rename(client, base, product.id, product.name).status_code == 200
    assert records(standin[1]) == []


def test_an_order_keeps_the_name_it_was_sold_under(standin):  # noqa: F811
    app, engine = standin
    product = product_of(engine, "juniper")
    with Session(engine) as db:
        variant_id = db.scalar(select(Variant.id).where(Variant.product_id == product.id))
    shopper = Shopper(app, "juniper")
    shopper.register()
    assert shopper.put(variant_id).status_code == 200
    placed = shopper.checkout(shopper.cart()["version"], "names-order-key-0001").json()
    client, base = signed_in(standin, "juniper", manager=True)
    assert rename(client, base, product.id, "Another Name").status_code == 200
    with Session(engine) as db:
        sold = db.scalar(
            select(OrderItem.product_name).where(OrderItem.order_id == placed["order_id"])
        )
    assert sold == product.name


@pytest.mark.parametrize("bad", ["", "   ", "x" * 81, "a\nb", "a\u202eb", 5, None])
def test_an_unusable_name_is_refused(standin, bad):  # noqa: F811
    client, base = signed_in(standin, "juniper", manager=True)
    product = product_of(standin[1], "juniper")
    assert rename(client, base, product.id, bad).status_code == 422
    assert product_of(standin[1], "juniper").name == product.name


def test_other_staff_other_shops_and_a_missing_token_are_refused(standin):  # noqa: F811
    engine = standin[1]
    own, other = product_of(engine, "juniper"), product_of(engine, "harbor")
    staff, base = signed_in(standin, "juniper", manager=False)
    assert rename(staff, base, own.id, "Nope").status_code == 403
    client, base = signed_in(standin, "juniper", manager=True)
    assert rename(client, base, other.id, "Nope").status_code == 404
    client.headers.pop("X-CSRF-Token")
    assert rename(client, base, own.id, "Nope").status_code in {401, 403}
    assert product_of(engine, "juniper").name == own.name
    assert product_of(engine, "harbor").name == other.name
