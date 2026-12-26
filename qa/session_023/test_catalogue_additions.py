"""Session 023: the eight owner-approved products added beside the sealed 18."""

import hashlib

import pytest
from fastapi.testclient import TestClient
from retail import image_review, seed
from retail.image_review import load_additions_review, load_image_review
from retail.models import Product, ProductImage, Variant
from retail.settings import ROOT
from sqlalchemy.orm import Session

from qa.session_005.standin import standin_app

ADDED = {"juniper": 5, "harbor": 3}
BASE = {"juniper": 9, "harbor": 9}


@pytest.fixture
def shop(tmp_path):
    app, engine = standin_app(tmp_path / "additions.db", False)
    yield TestClient(app), engine
    engine.dispose()


def products(client, slug):
    reply = client.get(f"/api/v1/merchants/{slug}/products")
    assert reply.status_code == 200, reply.text
    return reply.json()["items"]


def test_the_sealed_eighteen_still_load_unchanged(shop):
    client, engine = shop
    assert seed.seed_catalogue(engine)["status"] == "unchanged"
    assert {slug: len(products(client, slug)) for slug in BASE} == BASE


def test_additions_load_once_and_loading_again_changes_nothing(shop):
    client, engine = shop
    seed.seed_catalogue(engine)
    first = seed.seed_additions(engine)
    assert (first["status"], first["products"], first["variants"], first["inventory"]) == (
        "loaded",
        8,
        8,
        8,
    )
    assert seed.seed_additions(engine)["status"] == "unchanged"
    counts = {slug: len(products(client, slug)) for slug in BASE}
    assert counts == {slug: BASE[slug] + ADDED[slug] for slug in BASE}


def test_every_added_product_shows_its_picture_and_the_picture_loads(shop):
    client, engine = shop
    seed.seed_catalogue(engine)
    seed.seed_additions(engine)
    for slug in BASE:
        for item in products(client, slug):
            url = item["image"]["url"]
            assert url, item["name"]
            reply = client.get(url)
            assert reply.status_code == 200, item["name"]
            assert reply.headers["content-type"] == "image/png"


def test_a_changed_addition_price_is_refused_not_reported_unchanged(shop):
    _, engine = shop
    seed.seed_catalogue(engine)
    seed.seed_additions(engine)
    variant_id = seed.json.loads(seed.ADDITIONS_PATH.read_bytes())["tables"]["product_variants"][0][
        "id"
    ]
    with Session(engine) as db, db.begin():
        db.get(Variant, variant_id).price_minor += 1
    with pytest.raises(ValueError, match="refusing to overwrite"):
        seed.seed_additions(engine)


def test_a_changed_addition_picture_clearance_is_refused(shop):
    _, engine = shop
    seed.seed_catalogue(engine)
    seed.seed_additions(engine)
    subject_id = next(iter(load_additions_review()["subjects"]))["subject_id"]
    with Session(engine) as db, db.begin():
        db.get(ProductImage, subject_id).alt_text = "changed after review"
    with pytest.raises(ValueError, match="refusing to overwrite"):
        seed.seed_additions(engine)


def test_a_partly_present_addition_is_refused(shop):
    _, engine = shop
    seed.seed_catalogue(engine)
    first = seed.json.loads(seed.ADDITIONS_PATH.read_bytes())["tables"]["products"][0]
    with Session(engine) as db, db.begin():
        db.add(
            Product(
                id=first["id"],
                merchant_id=first["merchant_id"],
                name="Someone else's product",
                category="home_goods",
                description="",
            )
        )
    with pytest.raises(ValueError, match="already partly present"):
        seed.seed_additions(engine)


def test_a_changed_additions_file_is_refused(shop, monkeypatch):
    _, engine = shop
    seed.seed_catalogue(engine)
    monkeypatch.setattr(seed, "ADDITIONS_HASH", "0" * 64)
    with pytest.raises(ValueError, match="Catalogue additions differ"):
        seed.seed_additions(engine)


def test_a_changed_review_file_is_refused(monkeypatch):
    monkeypatch.setattr(image_review, "ADDITIONS_REVIEW_HASH", "0" * 64)
    with pytest.raises(ValueError, match="Current image clearance differs"):
        load_additions_review()


def test_the_review_matches_the_picture_files_and_is_approved():
    review = load_additions_review()
    subjects = review["subjects"]
    assert len(subjects) == 8
    for subject in subjects:
        raw = (ROOT / subject["final_asset_path"]).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == subject["final_asset_sha256"], subject[
            "product_name"
        ]
        assert subject["visual_review_status"] == "OWNER_APPROVED"
        assert subject["rights_review_status"] == "VERIFIED"
        assert subject["eligible_for_serving"] is True
        assert subject["attribution_requirements"].startswith("AI-generated product image")


def test_no_picture_is_used_twice_across_all_twenty_six():
    everything = load_image_review()["subjects"]
    assert len(everything) == 26
    hashes = [subject["final_asset_sha256"] for subject in everything]
    names = [subject["intended_filename"] for subject in everything]
    assert len(set(hashes)) == 26
    assert len(set(names)) == 26


def test_prices_are_whole_cents_in_usd(shop):
    _, engine = shop
    seed.seed_catalogue(engine)
    seed.seed_additions(engine)
    tables = seed.json.loads(seed.ADDITIONS_PATH.read_bytes())["tables"]
    for variant in tables["product_variants"]:
        assert isinstance(variant["catalogue_price_cents"], int)
        assert variant["catalogue_price_cents"] > 0
        assert variant["currency"] == "USD"


def test_the_added_products_are_fictional_and_named_in_one_place(shop):
    _, engine = shop
    seed.seed_catalogue(engine)
    seed.seed_additions(engine)
    tables = seed.json.loads(seed.ADDITIONS_PATH.read_bytes())["tables"]
    for product in tables["products"]:
        assert "Fictional demo product" in product["description"]
        assert product["source_kind"] == "synthetic"
    assert len({row["sku"] for row in tables["product_variants"]}) == 8


def test_a_picture_linked_to_another_product_is_refused(shop, monkeypatch, tmp_path):
    _, engine = shop
    seed.seed_catalogue(engine)
    tables = seed.json.loads(seed.ADDITIONS_PATH.read_bytes())["tables"]
    variant = tables["product_variants"][0]
    other = next(p["id"] for p in tables["products"] if p["id"] != variant["product_id"])
    variant["product_id"] = other
    changed = tmp_path / "additions.json"
    changed.write_text(seed.json.dumps({"tables": tables}), encoding="utf-8")
    monkeypatch.setattr(seed, "ADDITIONS_PATH", changed)
    monkeypatch.setattr(seed, "ADDITIONS_HASH", hashlib.sha256(changed.read_bytes()).hexdigest())
    with pytest.raises(ValueError, match="belongs to another product"):
        seed.seed_additions(engine)


def test_the_repair_script_ignores_the_additions_rows(shop):
    # The repair script must compare only the sealed 18. With 26 rows present it used to refuse.
    from scripts.images.apply_review import apply_review

    _, engine = shop
    seed.seed_catalogue(engine)
    seed.seed_additions(engine)
    result = apply_review(engine)
    assert result["original_subjects_modified"] == 0
    assert all(subject.startswith(("CATIMG-", "IMG-")) for subject in result["changed_subjects"])
    assert not any(
        subject["subject_id"] in result["changed_subjects"]
        for subject in load_additions_review()["subjects"]
    )
