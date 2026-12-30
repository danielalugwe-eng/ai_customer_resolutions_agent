import hashlib
import json
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text

from qa.milestone_1.conftest import Shopper

ROOT = Path(__file__).resolve().parents[2]
REVIEW = json.loads(
    (ROOT / "data/manifests/STOREFRONT_IMAGE_REVIEW_2026-12-15.json").read_text(encoding="utf-8")
)["subjects"]
APPROVED = {
    row["subject_id"]: {
        **row,
        "relative_path": row["final_asset_path"],
        "sha256": row["final_asset_sha256"],
    }
    for row in REVIEW
}
MERCHANTS = {
    "291b4e27-a340-52de-9ae9-c70fe5213928": "juniper",
    "8e8b01e0-745d-5968-be27-97166650ea7d": "harbor",
}


def test_all_18_products_show_their_own_exact_picture(qa_environment):
    seen = set()
    with TestClient(qa_environment["app"]) as client:
        for merchant_id, slug in MERCHANTS.items():
            items = client.get(f"/api/v1/merchants/{slug}/products").json()["items"]
            assert len(items) == 9
            for product in items:
                assert product["merchant_id"] == merchant_id
                image = product["image"]
                assert image["alt_text"]
                expected = APPROVED[image["subject_id"]]
                assert (
                    expected["merchant_id"] == merchant_id
                    and expected["product_id"] == product["id"]
                )
                assert image["status"] == "available"
                assert image["url"] == f"/api/v1/merchants/{slug}/images/{image['subject_id']}"
                response = client.get(image["url"])
                assert response.status_code == 200
                assert response.headers["content-type"] == "image/png"
                assert hashlib.sha256(response.content).hexdigest() == expected["sha256"]
                assert response.content == (ROOT / expected["relative_path"]).read_bytes()
                seen.add(image["subject_id"])
    assert seen == set(APPROVED) and len(seen) == 18


def test_cross_merchant_static_paths_and_unknown_assets_are_denied(qa_environment):
    with TestClient(qa_environment["app"]) as client:
        for subject, expected in APPROVED.items():
            wrong = (
                "harbor"
                if expected["merchant_id"] == "291b4e27-a340-52de-9ae9-c70fe5213928"
                else "juniper"
            )
            assert client.get(f"/api/v1/merchants/{wrong}/images/{subject}").status_code == 404
        for path in [
            "/api/v1/merchants/juniper/images/not-a-subject",
            "/data/manifests/STOREFRONT_IMAGE_REVIEW_2026-11-22.json",
            "/data/synthetic/retail_catalogue_18.json",
            "/data/product_images/catalogue_18/juniper-j01-everyday-sneakers-main.png",
            "/api/v1/merchants/juniper/images/..%2F..%2F.local%2Fm1.env",
        ]:
            assert client.get(path).status_code == 404


def test_changed_asset_hash_and_escaped_file_reference_fail_closed(qa_environment):
    admin = qa_environment["migration_engine"]
    subject = "CATIMG-J01"
    with admin.connect() as connection:
        original = dict(
            connection.execute(
                text("SELECT sha256,filename FROM product_images WHERE subject_id=:id"),
                {"id": subject},
            )
            .mappings()
            .one()
        )
    try:
        with TestClient(qa_environment["app"]) as client:
            for changes in [
                {"sha256": "0" * 64, "filename": original["filename"]},
                {"sha256": original["sha256"], "filename": "../../.local/m1.env"},
                {
                    "sha256": APPROVED["CATIMG-J02"]["sha256"],
                    "filename": "./" + Path(APPROVED["CATIMG-J02"]["relative_path"]).name,
                },
                {
                    "sha256": APPROVED["CATIMG-H01"]["sha256"],
                    "filename": "./" + Path(APPROVED["CATIMG-H01"]["relative_path"]).name,
                },
            ]:
                with admin.begin() as connection:
                    connection.execute(
                        text(
                            "UPDATE product_images SET sha256=:sha256,filename=:filename WHERE subject_id=:id"
                        ),
                        {"id": subject, **changes},
                    )
                assert client.get("/api/v1/merchants/juniper/images/" + subject).status_code == 404
    finally:
        with admin.begin() as connection:
            connection.execute(
                text(
                    "UPDATE product_images SET sha256=:sha256,filename=:filename WHERE subject_id=:id"
                ),
                {"id": subject, **original},
            )


def test_missing_or_changed_review_snapshot_fails_closed(qa_environment, monkeypatch):
    from retail import catalogue

    def unavailable():
        raise ValueError("Independent probe: the pinned review is unavailable")

    monkeypatch.setattr(catalogue, "load_image_review", unavailable)
    with TestClient(qa_environment["app"]) as client:
        for slug in MERCHANTS.values():
            items = client.get(f"/api/v1/merchants/{slug}/products").json()["items"]
            assert all(
                item["image"]["url"] is None and item["image"]["status"] == "placeholder"
                for item in items
            )
        assert client.get("/api/v1/merchants/juniper/images/CATIMG-J01").status_code == 404


def test_cart_and_order_keep_owned_image_and_purchase_snapshots(qa_environment):
    for slug, subject in [("juniper", "CATIMG-J01"), ("harbor", "CATIMG-H05")]:
        customer = Shopper(qa_environment["app"], slug)
        try:
            customer.register()
            asset = APPROVED[subject]
            variant = asset["variant_ids"][0]
            assert customer.put(variant).status_code == 200
            cart = customer.cart()
            assert cart["items"][0]["image"]["subject_id"] == subject
            assert f"/merchants/{slug}/images/" in cart["items"][0]["image"]["url"]
            before = cart["total_minor"]
            paid = customer.checkout(cart["version"], "image-qa-" + uuid4().hex)
            assert paid.status_code == 200
            order = customer.client.get(customer.base + "/orders/" + paid.json()["order_id"])
            assert order.status_code == 200
            assert order.json()["total_minor"] == before
            assert order.json()["items"][0]["image"]["subject_id"] == subject
            assert order.json()["items"][0]["sku"] == cart["items"][0]["sku"]
        finally:
            customer.close()


def test_all_26_variants_keep_their_product_and_merchant_subject(qa_environment):
    with qa_environment["migration_engine"].connect() as connection:
        rows = (
            connection.execute(
                text(
                    "SELECT v.id,v.product_id,v.merchant_id,v.image_subject_id,i.product_id AS image_product,i.merchant_id AS image_merchant FROM product_variants v JOIN product_images i ON i.subject_id=v.image_subject_id"
                )
            )
            .mappings()
            .all()
        )
    assert len(rows) == 26
    for row in rows:
        assert (
            row["product_id"] == row["image_product"]
            and row["merchant_id"] == row["image_merchant"]
        )
    assert sum(row["image_subject_id"] == "CATIMG-J01" for row in rows) == 6
    assert sum(row["image_subject_id"] == "CATIMG-H05" for row in rows) == 4


def test_proposed_policies_remain_inactive_and_support_requires_approval(qa_environment, shopper):
    with qa_environment["migration_engine"].connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM policy_versions")) == 0
        policies = (
            connection.execute(
                text(
                    "SELECT record FROM source_records WHERE table_name='policy_versions' ORDER BY id"
                )
            )
            .scalars()
            .all()
        )
    source = json.loads(
        (ROOT / "data/synthetic/retail_catalogue_18.json").read_text(encoding="utf-8")
    )["tables"]["policy_versions"]
    assert sorted(policies, key=lambda row: row["id"]) == sorted(source, key=lambda row: row["id"])
    assert all(row["owner_approved"] is False for row in policies)
    opened = shopper.client.post(shopper.base + "/support/conversations", json={})
    assert opened.status_code == 201
    result = shopper.client.post(
        shopper.base + "/support/conversations/" + opened.json()["id"] + "/messages",
        json={"content": "What is your returns policy?", "request_id": str(uuid4())},
    )
    assert result.status_code == 200
    answer = result.json()["messages"][-1]["content"]
    assert "A person needs to check it for you" in answer
    assert "30-day" not in answer and "30 calendar" not in answer
    assert result.json()["status"] == "escalated"
