import csv
import hashlib
import json
import runpy
from typing import Any

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from retail.image_review import load_additions_review, load_image_review
from retail.models import Inventory, Merchant, Product, ProductImage, SourceRecord, Variant
from retail.settings import ROOT

SOURCE_HASH = "153a2949b85c205d046f8d896992aaab995df4eccf87f8d70f99929e410bb8bf"
MAP_HASH = "8d003ad4a4f776cabbe4138fab7efb04e9ea5b8c4fda56e63177aaeb54ec24a5"
ADDITIONS_PATH = ROOT / "data/synthetic/catalogue_additions_2026_12_25.json"
ADDITIONS_HASH = "66ade02a782f16453c68428a34ddae12ef3e1b872ab7a98a19193cfcbd0bfb55"


def load_approved_sources() -> tuple[dict[str, Any], dict[str, dict[str, str]], dict[str, Any]]:
    source = ROOT / "data/synthetic/retail_catalogue_18.json"
    mapping = ROOT / "data/exports/catalogue_18/PRODUCT_VARIANT_IMAGE_MAP.csv"
    if hashlib.sha256(source.read_bytes()).hexdigest() != SOURCE_HASH:
        raise ValueError("Approved catalogue source hash differs; review is required")
    if hashlib.sha256(mapping.read_bytes()).hexdigest() != MAP_HASH:
        raise ValueError("Approved variant image mapping hash differs; review is required")
    payload = json.loads(source.read_text(encoding="utf-8"))
    # Reuse the repository's source validator; the prepared file is not recreated or rewritten.
    validator = runpy.run_path(str(ROOT / "data/generate_synthetic.py"))["verify"]
    validator(payload)
    with mapping.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    map_by_variant = {row["Variant ID"]: row for row in rows}
    review = load_image_review(include_additions=False)
    reviews = {row["subject_id"]: row for row in review["subjects"]}
    tables = payload["tables"]
    if (
        sum(map(len, tables.values())),
        len(tables["merchants"]),
        len(tables["products"]),
        len(tables["product_variants"]),
        len(tables["inventory"]),
        len(rows),
        len(reviews),
    ) != (208, 2, 18, 26, 26, 26, 18):
        raise ValueError("Approved catalogue counts differ")
    for variant in tables["product_variants"]:
        row = map_by_variant[variant["id"]]
        subject = reviews[row["Image subject ID"]]
        if (
            row["Merchant ID"] != variant["merchant_id"]
            or row["Product ID"] != variant["product_id"]
            or row["SKU"] != variant["sku"]
            or subject["merchant_id"] != variant["merchant_id"]
            or subject["product_id"] != variant["product_id"]
            or variant["id"] not in subject["variant_ids"]
            or row["Intended filename"] != subject["intended_filename"]
        ):
            raise ValueError("Variant and image subject relationships differ")
    return payload, map_by_variant, reviews


def seed_catalogue(engine: Engine) -> dict[str, Any]:
    payload, mappings, reviews = load_approved_sources()
    tables = payload["tables"]
    with Session(engine) as db, db.begin():
        stored = db.scalar(
            select(func.count())
            .select_from(SourceRecord)
            .where(SourceRecord.source_hash == SOURCE_HASH)
        )
        if stored:
            if stored != 208:
                raise ValueError("Partial source archive; refusing to overwrite")
            for table, records in tables.items():
                for record in records:
                    current = db.get(SourceRecord, record["id"])
                    if (
                        current is None
                        or current.table_name != table
                        or current.record != record
                        or current.source_hash != SOURCE_HASH
                    ):
                        raise ValueError("Stored source archive differs; refusing to overwrite")
            verify_runtime_catalogue(db, tables, mappings, reviews)
            return {
                "status": "unchanged",
                "source_records": 208,
                "merchants": 2,
                "products": 18,
                "variants": 26,
                "inventory": 26,
                "image_subjects": 18,
                "source_sha256": SOURCE_HASH,
                "live_inventory_preserved": True,
            }
        if db.scalar(select(func.count()).select_from(Product)):
            raise ValueError("Existing catalogue without source archive; refusing to overwrite")
        for table, records in tables.items():
            for record in records:
                db.add(
                    SourceRecord(
                        id=record["id"], table_name=table, source_hash=SOURCE_HASH, record=record
                    )
                )
        for index, record in enumerate(tables["merchants"]):
            db.add(
                Merchant(id=record["id"], slug=("juniper", "harbor")[index], name=record["name"])
            )
        db.flush()
        for record in tables["products"]:
            db.add(
                Product(
                    id=record["id"],
                    merchant_id=record["merchant_id"],
                    name=record["name"],
                    category=record["category"],
                    description=record.get("description", ""),
                )
            )
        db.flush()
        for subject in reviews.values():
            # Eligibility is a joint visual + rights decision, bound to the reviewed bytes.
            approved = subject["visual_review_status"] == "OWNER_APPROVED"
            verified = subject["rights_review_status"] == "VERIFIED"
            eligible = bool(subject["eligible_for_serving"])
            if subject["visual_review_status"] not in {"OWNER_APPROVED", "NOT_APPROVED"} or subject[
                "rights_review_status"
            ] not in {"VERIFIED", "PENDING_APPLICABLE_ACCOUNT_AGREEMENT"}:
                raise ValueError("Unknown image review status; review is required")
            if eligible and not (approved and verified and subject["final_asset_sha256"]):
                raise ValueError("Image eligibility lacks visual or rights evidence")
            db.add(
                ProductImage(
                    subject_id=subject["subject_id"],
                    merchant_id=subject["merchant_id"],
                    product_id=subject["product_id"],
                    filename=subject["intended_filename"],
                    alt_text=subject["alt_text"],
                    visual_status="approved" if approved else "pending",
                    rights_status="verified" if verified else "pending",
                    eligible=eligible,
                    sha256=subject["final_asset_sha256"],
                )
            )
        db.flush()
        for record in tables["product_variants"]:
            db.add(
                Variant(
                    id=record["id"],
                    merchant_id=record["merchant_id"],
                    product_id=record["product_id"],
                    image_subject_id=mappings[record["id"]]["Image subject ID"],
                    sku=record["sku"],
                    attributes=record["attributes"],
                    price_minor=record["catalogue_price_cents"],
                    currency=record["currency"],
                )
            )
        db.flush()
        for record in tables["inventory"]:
            db.add(
                Inventory(
                    id=record["id"],
                    merchant_id=record["merchant_id"],
                    variant_id=record["variant_id"],
                    on_hand=record["on_hand"],
                    reserved=record["reserved"],
                )
            )
        db.flush()
        verify_runtime_catalogue(db, tables, mappings, reviews)
    return {
        "status": "loaded",
        "source_records": 208,
        "merchants": 2,
        "products": 18,
        "variants": 26,
        "inventory": 26,
        "image_subjects": 18,
        "source_sha256": SOURCE_HASH,
        "live_inventory_preserved": True,
    }


def verify_runtime_catalogue(
    db: Session,
    tables: dict[str, Any],
    mappings: dict[str, dict[str, str]],
    reviews: dict[str, Any],
) -> None:
    # Count only the sealed 18-product archive; later additions have their own check.
    for model, name, key, ids in (
        (Merchant, "merchants", Merchant.id, [r["id"] for r in tables["merchants"]]),
        (Product, "products", Product.id, [r["id"] for r in tables["products"]]),
        (Variant, "product_variants", Variant.id, [r["id"] for r in tables["product_variants"]]),
        (Inventory, "inventory", Inventory.id, [r["id"] for r in tables["inventory"]]),
        (ProductImage, "product_images", ProductImage.subject_id, list(reviews)),
    ):
        if db.scalar(select(func.count()).select_from(model).where(key.in_(ids))) != len(ids):
            raise ValueError(f"Stored {name} count differs; refusing to overwrite")
    for index, record in enumerate(tables["merchants"]):
        merchant = db.get(Merchant, record["id"])
        if merchant is None or (merchant.name, merchant.slug) != (
            record["name"],
            ("juniper", "harbor")[index],
        ):
            raise ValueError("Stored merchant differs; refusing to overwrite")
    for subject in reviews.values():
        image = db.get(ProductImage, subject["subject_id"])
        if image is None or (image.merchant_id, image.product_id, image.filename, image.sha256) != (
            subject["merchant_id"],
            subject["product_id"],
            subject["intended_filename"],
            subject["final_asset_sha256"],
        ):
            raise ValueError("Stored image identity differs; refusing to overwrite")
        if (image.visual_status, image.rights_status, image.eligible, image.alt_text) != (
            "approved" if subject["visual_review_status"] == "OWNER_APPROVED" else "pending",
            "verified" if subject["rights_review_status"] == "VERIFIED" else "pending",
            subject["eligible_for_serving"],
            subject["alt_text"],
        ):
            raise ValueError(
                "Stored image clearance differs; apply the reviewed image repair instead of resetting seed data"
            )
    for record in tables["products"]:
        product = db.get(Product, record["id"])
        if product is None or (
            product.merchant_id,
            product.name,
            product.category,
            product.description,
        ) != (
            record["merchant_id"],
            record["name"],
            record["category"],
            record.get("description", ""),
        ):
            raise ValueError("Stored product differs; refusing to overwrite")
    for record in tables["product_variants"]:
        variant = db.get(Variant, record["id"])
        if variant is None or (
            variant.merchant_id,
            variant.product_id,
            variant.sku,
            variant.attributes,
            variant.price_minor,
            variant.currency,
            variant.image_subject_id,
        ) != (
            record["merchant_id"],
            record["product_id"],
            record["sku"],
            record["attributes"],
            record["catalogue_price_cents"],
            record["currency"],
            mappings[record["id"]]["Image subject ID"],
        ):
            raise ValueError("Stored variant differs; refusing to overwrite")
    for record in tables["inventory"]:
        inventory = db.get(Inventory, record["id"])
        if inventory is None or (
            inventory.merchant_id,
            inventory.variant_id,
            inventory.reserved,
        ) != (
            record["merchant_id"],
            record["variant_id"],
            record["reserved"],
        ):
            raise ValueError("Stored inventory relationship differs; refusing to overwrite")


def seed_additions(engine: Engine) -> dict[str, Any]:
    """Add the eight owner-approved 2026-12-25 products beside the sealed 18.

    Run after seed_catalogue. Running it again changes nothing; a partial set is refused.
    """
    raw = ADDITIONS_PATH.read_bytes()
    if hashlib.sha256(raw).hexdigest() != ADDITIONS_HASH:
        raise ValueError("Catalogue additions differ; review is required")
    tables = json.loads(raw)["tables"]
    if (len(tables["products"]), len(tables["product_variants"]), len(tables["inventory"])) != (
        8,
        8,
        8,
    ):
        raise ValueError("Catalogue additions counts differ")
    review = load_additions_review()
    subjects = {row["subject_id"]: row for row in review["subjects"]}
    if len(subjects) != 8:
        raise ValueError("Catalogue additions picture count differs")
    for subject in subjects.values():
        if not (
            subject["visual_review_status"] == "OWNER_APPROVED"
            and subject["rights_review_status"] == "VERIFIED"
            and subject["eligible_for_serving"] is True
            and subject["final_asset_sha256"]
        ):
            raise ValueError("Image eligibility lacks visual or rights evidence")
    subject_for_variant = {
        variant_id: subject
        for subject in subjects.values()
        for variant_id in subject["variant_ids"]
    }
    if set(subject_for_variant) != {row["id"] for row in tables["product_variants"]}:
        raise ValueError("Catalogue additions variants and pictures differ")
    if any(
        subject_for_variant[row["id"]]["product_id"] != row["product_id"]
        for row in tables["product_variants"]
    ):
        raise ValueError("Catalogue additions picture belongs to another product")
    with Session(engine) as db, db.begin():
        stored = db.scalar(
            select(func.count())
            .select_from(SourceRecord)
            .where(SourceRecord.source_hash == ADDITIONS_HASH)
        )
        if stored:
            if stored != 24:
                raise ValueError("Partial catalogue additions; refusing to overwrite")
            verify_additions(db, tables, subjects)
            return additions_summary("unchanged")
        product_ids = [row["id"] for row in tables["products"]]
        if db.scalar(select(func.count()).select_from(Product).where(Product.id.in_(product_ids))):
            raise ValueError("Catalogue additions already partly present; refusing to overwrite")
        for table, records in tables.items():
            for record in records:
                db.add(
                    SourceRecord(
                        id=record["id"], table_name=table, source_hash=ADDITIONS_HASH, record=record
                    )
                )
        for record in tables["products"]:
            db.add(
                Product(
                    id=record["id"],
                    merchant_id=record["merchant_id"],
                    name=record["name"],
                    category=record["category"],
                    description=record["description"],
                )
            )
        db.flush()
        for subject in subjects.values():
            db.add(
                ProductImage(
                    subject_id=subject["subject_id"],
                    merchant_id=subject["merchant_id"],
                    product_id=subject["product_id"],
                    filename=subject["intended_filename"],
                    alt_text=subject["alt_text"],
                    visual_status="approved",
                    rights_status="verified",
                    eligible=True,
                    sha256=subject["final_asset_sha256"],
                )
            )
        db.flush()
        for record in tables["product_variants"]:
            db.add(
                Variant(
                    id=record["id"],
                    merchant_id=record["merchant_id"],
                    product_id=record["product_id"],
                    image_subject_id=subject_for_variant[record["id"]]["subject_id"],
                    sku=record["sku"],
                    attributes=record["attributes"],
                    price_minor=record["catalogue_price_cents"],
                    currency=record["currency"],
                )
            )
        db.flush()
        for record in tables["inventory"]:
            db.add(
                Inventory(
                    id=record["id"],
                    merchant_id=record["merchant_id"],
                    variant_id=record["variant_id"],
                    on_hand=record["on_hand"],
                    reserved=record["reserved"],
                )
            )
        db.flush()
        verify_additions(db, tables, subjects)
    return additions_summary("loaded")


def additions_summary(status: str) -> dict[str, Any]:
    return {
        "status": status,
        "source_records": 24,
        "products": 8,
        "variants": 8,
        "inventory": 8,
        "image_subjects": 8,
        "source_sha256": ADDITIONS_HASH,
    }


def verify_additions(db: Session, tables: dict[str, Any], subjects: dict[str, Any]) -> None:
    # Same kinds of check as verify_runtime_catalogue. on_hand is left out on purpose:
    # live orders change stock, so only the reserved count is treated as fixed.
    for model, key, ids in (
        (Product, Product.id, [r["id"] for r in tables["products"]]),
        (Variant, Variant.id, [r["id"] for r in tables["product_variants"]]),
        (Inventory, Inventory.id, [r["id"] for r in tables["inventory"]]),
        (ProductImage, ProductImage.subject_id, list(subjects)),
    ):
        if db.scalar(select(func.count()).select_from(model).where(key.in_(ids))) != len(ids):
            raise ValueError("Stored catalogue additions differ; refusing to overwrite")
    for table, records in tables.items():
        for record in records:
            current = db.get(SourceRecord, record["id"])
            if (
                current is None
                or current.table_name != table
                or current.record != record
                or current.source_hash != ADDITIONS_HASH
            ):
                raise ValueError("Stored catalogue additions differ; refusing to overwrite")
    for record in tables["products"]:
        product = db.get(Product, record["id"])
        if product is None or (
            product.merchant_id,
            product.name,
            product.category,
            product.description,
        ) != (
            record["merchant_id"],
            record["name"],
            record["category"],
            record["description"],
        ):
            raise ValueError("Stored catalogue additions differ; refusing to overwrite")
    subject_for_variant = {
        variant_id: subject
        for subject in subjects.values()
        for variant_id in subject["variant_ids"]
    }
    for record in tables["product_variants"]:
        variant = db.get(Variant, record["id"])
        if variant is None or (
            variant.merchant_id,
            variant.product_id,
            variant.sku,
            variant.attributes,
            variant.price_minor,
            variant.currency,
            variant.image_subject_id,
        ) != (
            record["merchant_id"],
            record["product_id"],
            record["sku"],
            record["attributes"],
            record["catalogue_price_cents"],
            record["currency"],
            subject_for_variant[record["id"]]["subject_id"],
        ):
            raise ValueError("Stored catalogue additions differ; refusing to overwrite")
    for record in tables["inventory"]:
        inventory = db.get(Inventory, record["id"])
        if inventory is None or (
            inventory.merchant_id,
            inventory.variant_id,
            inventory.reserved,
        ) != (
            record["merchant_id"],
            record["variant_id"],
            record["reserved"],
        ):
            raise ValueError("Stored catalogue additions differ; refusing to overwrite")
    for subject in subjects.values():
        image = db.get(ProductImage, subject["subject_id"])
        if image is None or (
            image.merchant_id,
            image.product_id,
            image.filename,
            image.sha256,
            image.alt_text,
            image.visual_status,
            image.rights_status,
            image.eligible,
        ) != (
            subject["merchant_id"],
            subject["product_id"],
            subject["intended_filename"],
            subject["final_asset_sha256"],
            subject["alt_text"],
            "approved",
            "verified",
            True,
        ):
            raise ValueError("Stored catalogue additions differ; refusing to overwrite")
