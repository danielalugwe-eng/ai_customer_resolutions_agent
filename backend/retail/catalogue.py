import hashlib
import logging
from pathlib import Path
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from retail.errors import BusinessError
from retail.image_review import load_image_review
from retail.models import Inventory, Merchant, Product, ProductImage, Variant
from retail.settings import ROOT

ProductSort = Literal["name", "price_low", "price_high"]


# The approved catalogue files carry these endings. Shoppers see the text without them.
def shop_name(merchant: Merchant) -> str:
    return merchant.name.removesuffix(" Demo")


def shown_alt_text(image: ProductImage) -> str:
    return image.alt_text.removeprefix("AI-generated catalogue image of ").removesuffix(
        "; fictional demo"
    )


def shown_description(product: Product) -> str:
    return product.description.removesuffix(" Fictional demo product.")


def image_asset_path(image: ProductImage) -> Path | None:
    if (
        not image.eligible
        or image.visual_status != "approved"
        or image.rights_status != "verified"
        or not image.sha256
    ):
        return None
    try:
        review = load_image_review()
    except (OSError, ValueError):
        logging.getLogger("retail").warning("image.review_unavailable_or_changed")
        return None
    approved = next(
        (row for row in review["subjects"] if row["subject_id"] == image.subject_id), None
    )
    if (
        approved is None
        or not approved["eligible_for_serving"]
        or (image.merchant_id, image.product_id, image.filename, image.sha256)
        != (
            approved["merchant_id"],
            approved["product_id"],
            approved["intended_filename"],
            approved["final_asset_sha256"],
        )
    ):
        return None
    directory = (ROOT / "data/product_images/catalogue_18").resolve()
    path = (directory / image.filename).resolve()
    if (
        path.parent != directory
        or not path.is_file()
        or hashlib.sha256(path.read_bytes()).hexdigest() != image.sha256
    ):
        return None
    return path


def image_dto(image: ProductImage, merchant: Merchant) -> dict[str, Any]:
    available = image_asset_path(image) is not None
    return {
        "subject_id": image.subject_id,
        "url": f"/api/v1/merchants/{merchant.slug}/images/{image.subject_id}"
        if available
        else None,
        "alt_text": shown_alt_text(image),
        "status": "available" if available else "placeholder",
    }


def sale_unit(variant: Variant) -> str:
    return str(variant.attributes.get("sale_unit", "item"))


def product_dto(db: Session, merchant: Merchant, product: Product) -> dict[str, Any]:
    image = db.scalar(
        select(ProductImage).where(
            ProductImage.product_id == product.id, ProductImage.merchant_id == merchant.id
        )
    )
    assert image is not None
    rows = db.execute(
        select(Variant, Inventory)
        .join(Inventory, Inventory.variant_id == Variant.id)
        .where(
            Variant.product_id == product.id,
            Variant.merchant_id == merchant.id,
            Inventory.merchant_id == merchant.id,
        )
        .order_by(Variant.sku)
    ).all()
    variants = [
        {
            "id": variant.id,
            "sku": variant.sku,
            "attributes": variant.attributes,
            "price_minor": variant.price_minor,
            "currency": variant.currency,
            "available_quantity": inventory.on_hand - inventory.reserved,
            "sale_unit": sale_unit(variant),
        }
        for variant, inventory in rows
    ]
    return {
        "id": product.id,
        "merchant_id": merchant.id,
        "name": product.name,
        "category": product.category,
        "description": shown_description(product),
        "variants": variants,
        "image": image_dto(image, merchant),
        "price_from_minor": min(row["price_minor"] for row in variants),
        "currency": "USD",
    }


def get_product(db: Session, merchant: Merchant, product_id: str) -> dict[str, Any]:
    product = db.scalar(
        select(Product).where(Product.id == product_id, Product.merchant_id == merchant.id)
    )
    if product is None:
        raise BusinessError(404, "NOT_FOUND", "Product is unavailable.")
    return product_dto(db, merchant, product)


def list_products(
    db: Session,
    merchant: Merchant,
    search: str,
    category: str | None,
    limit: int,
    offset: int,
    sort: ProductSort = "name",
) -> dict[str, Any]:
    query = select(Product).where(Product.merchant_id == merchant.id)
    if search:
        query = query.where(Product.name.icontains(search, autoescape=True))
    if category:
        query = query.where(Product.category == category)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    if sort != "name":
        price = (
            select(func.min(Variant.price_minor))
            .where(Variant.product_id == Product.id, Variant.merchant_id == merchant.id)
            .scalar_subquery()
        )
        query = query.order_by(price.desc() if sort == "price_high" else price)
    products = db.scalars(
        query.order_by(Product.name, Product.id).limit(limit).offset(offset)
    ).all()
    return {
        "items": [product_dto(db, merchant, product) for product in products],
        "total": total,
        "limit": limit,
        "offset": offset,
    }
