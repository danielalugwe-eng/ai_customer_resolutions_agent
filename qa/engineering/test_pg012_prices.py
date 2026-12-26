"""Session 024 on PostgreSQL: a Manager changes one product option's price, and it is audited.

Covers what SQLite cannot: the application role may change the price column (migration 0015),
the change is saved and audited under the database's own rules, and a staff member who is not a
Manager is refused by the database-backed session as well.
"""

import pytest
from retail.models import AuditEvent, Merchant, Product, User, Variant
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from qa.engineering.pg012_helpers import signed_in_desk


@pytest.fixture
def engine(engineering_environment):
    return engineering_environment["migration_engine"]


def first_variant(engine):
    with Session(engine) as db:
        merchant_id = db.scalar(select(Merchant.id).where(Merchant.slug == "juniper"))
        return db.scalars(
            select(Variant).where(Variant.merchant_id == merchant_id).order_by(Variant.sku)
        ).first()


def test_a_manager_changes_a_price_on_postgres_and_it_is_audited(engineering_environment, engine):
    app = engineering_environment["app"]
    desk = signed_in_desk(app, engine)
    with Session(engine) as db, db.begin():
        db.execute(update(User).where(User.id == desk.user_id).values(senior=True))
    variant = first_variant(engine)
    old = variant.price_minor
    new = old + 275

    listed = desk.client.get(desk.base + "/manager/prices")
    assert listed.status_code == 200, listed.text

    try:
        saved = desk.client.post(
            f"{desk.base}/manager/prices/{variant.id}", json={"price_minor": new}
        )
        assert saved.status_code == 200, saved.text
        assert saved.json()["price_minor"] == new

        with Session(engine) as db:
            assert db.get(Variant, variant.id).price_minor == new
            refs = db.scalars(
                select(AuditEvent.target_ref).where(
                    AuditEvent.event == "catalogue.price_changed",
                    AuditEvent.target_ref.startswith(str(variant.id)),
                )
            ).all()
        assert refs == [f"{variant.id}:{old}>{new}"]
    finally:
        # The database is shared by every Postgres test in the run, so put the price back.
        restored = desk.client.post(
            f"{desk.base}/manager/prices/{variant.id}", json={"price_minor": old}
        )
        assert restored.status_code == 200, restored.text


def test_a_staff_member_who_is_not_a_manager_cannot_change_a_price(engineering_environment, engine):
    app = engineering_environment["app"]
    desk = signed_in_desk(app, engine)
    variant = first_variant(engine)
    before = variant.price_minor
    refused = desk.client.post(
        f"{desk.base}/manager/prices/{variant.id}", json={"price_minor": before + 100}
    )
    assert refused.status_code == 403
    with Session(engine) as db:
        assert db.get(Variant, variant.id).price_minor == before


def test_a_manager_renames_a_product_on_postgres(engineering_environment, engine):
    desk = signed_in_desk(engineering_environment["app"], engine)
    with Session(engine) as db, db.begin():
        db.execute(update(User).where(User.id == desk.user_id).values(senior=True))
    product_id = first_variant(engine).product_id
    with Session(engine) as db:
        old = db.get(Product, product_id).name
    url = f"{desk.base}/manager/products/{product_id}/name"
    try:
        saved = desk.client.post(url, json={"name": "Fictional Renamed Product"})
        assert saved.status_code == 200, saved.text
        with Session(engine) as db:
            assert db.get(Product, product_id).name == "Fictional Renamed Product"
    finally:
        # The database is shared by every Postgres test in the run, so put the name back.
        restored = desk.client.post(url, json={"name": old})
        assert restored.status_code == 200, restored.text
