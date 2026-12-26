import json
from uuid import uuid4

import pytest
from pydantic import ValidationError
from retail.models import ActionExecution, Order
from retail.schemas import CheckoutInput
from sqlalchemy import CheckConstraint, select, text
from sqlalchemy.dialects.postgresql import dialect
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from qa.engineering.conftest import guarded_test_url
from qa.engineering.run_disposable_engineering_tests import DATABASE
from qa.milestone_1.conftest import Shopper

SNEAKER = "a7768b01-1692-5ee8-99f3-20834224c4c6"
UNBOUND = {
    "binding_state": "UNBOUND_DEMO",
    "policy_bundle_id": None,
    "policy_version": None,
    "policy_content_sha256": None,
    "human_review_required": True,
}


def purchase(shopper, outcome="success"):
    assert shopper.put(SNEAKER).status_code == 200
    version = shopper.cart()["version"]
    key = "engineering-policy-" + uuid4().hex
    response = shopper.checkout(version, key, outcome)
    assert response.status_code == 200, response.text
    return response.json(), version, key


@pytest.mark.parametrize(
    "url",
    [
        f"sqlite:///{DATABASE}",
        f"postgresql+psycopg://m1_runtime@localhost:55433/{DATABASE}",
        f"postgresql+psycopg://m1_runtime@127.0.0.1:55433/retail_m1_dev",
        f"postgresql+psycopg://m1_runtime@192.0.2.1:55433/{DATABASE}",
        f"postgresql+psycopg://m1_migrator@127.0.0.1:55433/{DATABASE}",
        f"postgresql+psycopg://m1_runtime@127.0.0.1:55433/{DATABASE}?host=192.0.2.30",
        f"postgresql+psycopg://m1_runtime@127.0.0.1:55433/{DATABASE}?hostaddr=192.0.2.30",
        f"postgresql+psycopg://m1_runtime@127.0.0.1:55433/{DATABASE}?dbname=retail_m1_dev",
        f"postgresql+psycopg://m1_runtime@127.0.0.1:55433/{DATABASE}?user=unexpected_role",
        f"postgresql+psycopg://m1_runtime@127.0.0.1:55433/{DATABASE}?port=5433",
        f"postgresql+psycopg://m1_runtime@127.0.0.1:55433/{DATABASE}?service=unreviewed",
        f"postgresql+psycopg://m1_runtime@127.0.0.1:55433/{DATABASE}?options=-csearch_path=public",
    ],
)
def test_resource_guard_rejects_unapproved_targets_before_engine_creation(url):
    with pytest.raises(ValueError):
        guarded_test_url(url, "m1_runtime")


def test_customer_cannot_supply_policy_authority():
    with pytest.raises(ValidationError):
        CheckoutInput.model_validate(
            {
                "cart_version": 1,
                "simulation_outcome": "success",
                "policy_context": UNBOUND,
            }
        )


def test_policy_constraint_is_literal_ddl_without_embedded_bind_parameters():
    constraint = next(
        item
        for item in Order.__table__.constraints
        if isinstance(item, CheckConstraint)
        and item.name == "valid_order_policy_context"
    )
    assert constraint.sqltext.compile(dialect=dialect()).params == {}


def test_checkout_order_and_stored_replay_share_explicit_unbound_context(
    engineering_environment, engineering_shopper
):
    shopper = engineering_shopper
    result, version, key = purchase(shopper)
    assert result["policy_context"] == UNBOUND
    replay = shopper.checkout(version, key)
    assert replay.status_code == 200 and replay.json() == result
    order = shopper.client.get(shopper.base + "/orders/" + result["order_id"])
    assert order.status_code == 200 and order.json()["policy_context"] == UNBOUND
    with Session(engineering_environment["migration_engine"]) as db:
        stored_order = db.get(Order, result["order_id"])
        assert stored_order.policy_context == UNBOUND
        action = db.scalar(
            select(ActionExecution).where(ActionExecution.idempotency_key == key)
        )
        assert action.result["policy_context"] == UNBOUND
        assert (
            db.scalar(
                text("SELECT count(*) FROM policy_versions WHERE status='approved'")
            )
            == 0
        )


def test_failed_payment_does_not_claim_a_policy_bound_purchase(engineering_shopper):
    result, _, _ = purchase(engineering_shopper, "failure")
    assert result["status"] == "failed"
    assert result["order_id"] is None and result["policy_context"] is None


def test_legacy_null_is_projected_for_review_without_backfill(
    engineering_environment, engineering_shopper
):
    result, _, _ = purchase(engineering_shopper)
    with engineering_environment["migration_engine"].begin() as db:
        db.execute(
            text("UPDATE orders SET policy_context=NULL WHERE id=:id"),
            {"id": result["order_id"]},
        )
    response = engineering_shopper.client.get(
        engineering_shopper.base + "/orders/" + result["order_id"]
    )
    assert response.status_code == 200
    assert response.json()["policy_context"] == {
        **UNBOUND,
        "binding_state": "LEGACY_UNKNOWN",
    }
    with Session(engineering_environment["migration_engine"]) as db:
        assert db.get(Order, result["order_id"]).policy_context is None
        assert (
            db.scalar(
                text(
                    "SELECT column_default FROM information_schema.columns WHERE table_schema=:schema AND table_name='orders' AND column_name='policy_context'"
                ),
                {"schema": engineering_environment["schema"]},
            )
            is None
        )


def test_policy_context_is_not_visible_to_another_customer_or_merchant(
    engineering_environment, engineering_shopper
):
    result, _, _ = purchase(engineering_shopper)
    for slug in ("juniper", "harbor"):
        other = Shopper(engineering_environment["app"], slug)
        other.register()
        try:
            response = other.client.get(other.base + "/orders/" + result["order_id"])
            assert response.status_code == 404
            assert "policy_context" not in response.json()
        finally:
            other.close()


def test_runtime_role_cannot_rewrite_order_policy_context(
    engineering_environment, engineering_shopper
):
    result, _, _ = purchase(engineering_shopper)
    with engineering_environment["runtime_engine"].connect() as db:
        assert not db.scalar(
            text(
                "SELECT has_column_privilege(current_user,'orders','policy_context','UPDATE')"
            )
        )
        assert db.scalar(
            text("SELECT has_column_privilege(current_user,'orders','status','UPDATE')")
        )
        db.execute(
            text("SELECT set_config('retail.merchant_id', :merchant, true)"),
            {"merchant": engineering_shopper.user["merchant_id"]},
        )
        with pytest.raises(DBAPIError):
            db.execute(
                text("UPDATE orders SET policy_context=NULL WHERE id=:id"),
                {"id": result["order_id"]},
            )
        db.rollback()


@pytest.mark.parametrize(
    "context",
    [
        {
            **UNBOUND,
            "binding_state": "BOUND_APPROVED",
            "policy_bundle_id": str(uuid4()),
        },
        {**UNBOUND, "policy_version": "unapproved"},
        {**UNBOUND, "human_review_required": False},
        None,
    ],
)
def test_database_rejects_fabricated_policy_authority(
    engineering_environment, engineering_shopper, context
):
    result, _, _ = purchase(engineering_shopper)
    with engineering_environment["migration_engine"].connect() as db:
        with pytest.raises(IntegrityError):
            db.execute(
                text(
                    "UPDATE orders SET policy_context=CAST(:context AS jsonb) WHERE id=:id"
                ),
                {"context": json.dumps(context), "id": result["order_id"]},
            )
        db.rollback()
