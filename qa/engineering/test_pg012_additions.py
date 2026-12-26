"""The eight owner-approved products added beside the sealed 18 work on PostgreSQL.

The shared test schema loads the sealed 18 and then the additions. These tests check that the
additions are there, that loading them again changes nothing, and that every added product shows
its approved picture to a shopper.
"""

import pytest
from fastapi.testclient import TestClient
from retail import seed
from retail.image_review import load_additions_review
from retail.models import Merchant, Product, ProductImage, Variant
from sqlalchemy import func, select
from sqlalchemy.orm import Session

PER_SHOP = {"juniper": 14, "harbor": 12}


@pytest.fixture
def engine(engineering_environment):
    return engineering_environment["migration_engine"]


def test_the_additions_were_loaded_in_the_shared_schema(engineering_environment):
    assert engineering_environment["additions_counts"]["status"] == "loaded"


def test_loading_the_additions_again_changes_nothing(engine):
    assert seed.seed_additions(engine)["status"] == "unchanged"


def test_each_shop_has_its_sealed_products_plus_the_additions(engine):
    with Session(engine) as db:
        for slug, expected in PER_SHOP.items():
            merchant_id = db.scalar(select(Merchant.id).where(Merchant.slug == slug))
            count = db.scalar(
                select(func.count()).select_from(Product).where(Product.merchant_id == merchant_id)
            )
            assert count == expected, slug
        assert db.scalar(select(func.count()).select_from(Variant)) == 34


def test_every_added_picture_is_approved_and_eligible_in_the_database(engine):
    with Session(engine) as db:
        for subject in load_additions_review()["subjects"]:
            image = db.get(ProductImage, subject["subject_id"])
            assert image is not None, subject["subject_id"]
            assert (image.visual_status, image.rights_status, image.eligible) == (
                "approved",
                "verified",
                True,
            ), subject["subject_id"]
            assert image.sha256 == subject["final_asset_sha256"]


def test_shoppers_see_every_product_and_its_picture(engineering_environment):
    client = TestClient(engineering_environment["app"])
    for slug, expected in PER_SHOP.items():
        reply = client.get(f"/api/v1/merchants/{slug}/products")
        assert reply.status_code == 200, reply.text
        items = reply.json()["items"]
        assert len(items) == expected, slug
        for item in items:
            picture = client.get(item["image"]["url"])
            assert picture.status_code == 200, item["name"]
            assert picture.headers["content-type"] == "image/png"
