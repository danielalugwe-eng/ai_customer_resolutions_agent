"""Build the 2026-12-25 catalogue additions: eight owner-approved product pictures.

Run once from the repository root:  backend/.venv/Scripts/python.exe data/build_catalogue_additions_2026_12_25.py

It writes three things and changes nothing else:
- the eight picture files, copied byte for byte into data/product_images/catalogue_18/
- data/synthetic/catalogue_additions_2026_12_25.json (products, variants, inventory)
- data/manifests/STOREFRONT_IMAGE_REVIEW_2026-12-25.json (picture clearance, owner-approved)

The sealed 18-product catalogue and its files are not touched.
"""

import hashlib
import json
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NEW_IMAGES = ROOT / "new images"
ZIP_NAME = "juniper_harbor_six_product_images (1).zip"
PICTURE_DIR = ROOT / "data/product_images/catalogue_18"
ADDITIONS = ROOT / "data/synthetic/catalogue_additions_2026_12_25.json"
REVIEW = ROOT / "data/manifests/STOREFRONT_IMAGE_REVIEW_2026-12-25.json"
APPROVAL = ROOT / "docs/product/OWNER_PICTURE_APPROVAL_2026-12-25.md"
APPROVAL_REL = "docs/product/OWNER_PICTURE_APPROVAL_2026-12-25.md"

JUNIPER = "291b4e27-a340-52de-9ae9-c70fe5213928"
HARBOR = "8e8b01e0-745d-5968-be27-97166650ea7d"
NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "ai-customer-resolutions:catalogue-additions:2026-12-25")

# (shop, key, name, category, description, colour, price in cents, picture source, sku)
PRODUCTS = (
    (
        JUNIPER,
        "desk-stand",
        "Desk notebook stand",
        "accessories",
        "Angled aluminium stand that lifts a laptop to eye level. Fictional demo product.",
        "silver",
        5900,
        ("zip", "juniper-desk-notebook-stand.png"),
        "ADD-JUN-01",
    ),
    (
        JUNIPER,
        "travel-mug",
        "Insulated travel mug",
        "home_goods",
        "Double-walled steel mug with a leak-resistant lid. Fictional demo product.",
        "charcoal",
        2400,
        ("zip", "juniper-insulated-travel-mug.png"),
        "ADD-JUN-02",
    ),
    (
        JUNIPER,
        "charger",
        "Compact portable charger",
        "electronics",
        "Pocket power bank with a braided USB-C cable. Fictional demo product.",
        "white",
        3900,
        ("zip", "juniper-portable-charger.png"),
        "ADD-JUN-03",
    ),
    (
        JUNIPER,
        "laptop-stand-brushed",
        "Brushed aluminum laptop stand",
        "electronics",
        "Brushed aluminum stand with adjustable height. Fictional demo product.",
        "silver",
        6400,
        ("loose", "Modern Brushed Aluminum Laptop Stand-1.png"),
        "ADD-JUN-04",
    ),
    (
        JUNIPER,
        "laptop-stand-minimal",
        "Minimalist silver laptop stand",
        "electronics",
        "Slim silver stand with an open base for airflow. Fictional demo product.",
        "silver",
        5200,
        ("loose", "Minimalist Silver Laptop Stand-2.png"),
        "ADD-JUN-05",
    ),
    (
        HARBOR,
        "basket",
        "Woven storage basket",
        "home_goods",
        "Round natural woven basket for shelves and corners. Fictional demo product.",
        "natural",
        2800,
        ("zip", "harbor-woven-storage-basket.png"),
        "ADD-HAR-01",
    ),
    (
        HARBOR,
        "pour-over",
        "Ceramic pour-over coffee set",
        "home_goods",
        "White glazed pour-over dripper and matching jug. Fictional demo product.",
        "white",
        4500,
        ("zip", "harbor-pour-over-coffee-set.png"),
        "ADD-HAR-02",
    ),
    (
        HARBOR,
        "throw",
        "Linen throw blanket",
        "home_goods",
        "Soft oatmeal linen throw with fringed edges. Fictional demo product.",
        "oatmeal",
        5800,
        ("zip", "harbor-linen-throw-blanket.png"),
        "ADD-HAR-03",
    ),
)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def picture_bytes(source: tuple[str, str], archive: zipfile.ZipFile) -> bytes:
    kind, name = source
    if kind == "zip":
        return archive.read(name)
    return (NEW_IMAGES / name).read_bytes()


def main() -> None:
    tables: dict[str, list[dict]] = {"products": [], "product_variants": [], "inventory": []}
    subjects: list[dict] = []
    with zipfile.ZipFile(NEW_IMAGES / ZIP_NAME) as archive:
        for shop, key, name, category, description, colour, price, source, sku in PRODUCTS:
            product_id = str(uuid.uuid5(NAMESPACE, f"product:{key}"))
            variant_id = str(uuid.uuid5(NAMESPACE, f"variant:{key}"))
            inventory_id = str(uuid.uuid5(NAMESPACE, f"inventory:{key}"))
            subject_id = f"IMG-{variant_id}"
            filename = f"img-{variant_id}-main.png"
            raw = picture_bytes(source, archive)
            (PICTURE_DIR / filename).write_bytes(raw)
            tables["products"].append(
                {
                    "id": product_id,
                    "merchant_id": shop,
                    "name": name,
                    "category": category,
                    "description": description,
                    "source_kind": "synthetic",
                }
            )
            tables["product_variants"].append(
                {
                    "id": variant_id,
                    "merchant_id": shop,
                    "product_id": product_id,
                    "sku": sku,
                    "attributes": {"color": colour, "size": "standard"},
                    "catalogue_price_cents": price,
                    "currency": "USD",
                    "image_status": "approved",
                    "source_kind": "synthetic",
                }
            )
            tables["inventory"].append(
                {
                    "id": inventory_id,
                    "merchant_id": shop,
                    "variant_id": variant_id,
                    "on_hand": 25,
                    "reserved": 0,
                    "source_kind": "synthetic",
                }
            )
            subjects.append(
                {
                    "subject_id": subject_id,
                    "merchant_id": shop,
                    "product_id": product_id,
                    "product_name": name,
                    "variant_ids": [variant_id],
                    "intended_filename": filename,
                    "final_asset_path": f"data/product_images/catalogue_18/{filename}",
                    "final_asset_sha256": sha(raw),
                    "visual_review_status": "OWNER_APPROVED",
                    "visual_approval_source": APPROVAL_REL,
                    # Reading the file raises if it is missing, so no empty hash is written.
                    "visual_approval_source_sha256": sha(APPROVAL.read_bytes()),
                    "rights_review_status": "VERIFIED",
                    "attribution_requirements": "AI-generated product image; fictional demo store",
                    "eligible_for_serving": True,
                    "image_url": f"/api/v1/merchants/{'juniper' if shop == JUNIPER else 'harbor'}/images/{subject_id}",
                    "alt_text": f"AI-generated catalogue image of {name}; fictional demo",
                    "generation_source": "ChatGPT, from docs/product/CHATGPT_PRODUCT_PICTURE_PROMPTS.md"
                    if source[0] == "zip"
                    else "Not stated; owner to confirm",
                    "model": "NOT_VERIFIED",
                    "unresolved_visual_issues": [],
                }
            )
    ADDITIONS.write_text(
        json.dumps(
            {
                "metadata": {
                    "name": "Catalogue additions 2026-12-25",
                    "purpose": "Eight owner-approved products with pictures, added beside the sealed 18.",
                    "source_kind": "synthetic",
                },
                "tables": tables,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    REVIEW.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "review_date": "2026-12-25",
                "authority": APPROVAL_REL,
                "authority_sha256": sha(APPROVAL.read_bytes()),
                "assessment": "Eight pictures owner-approved on 2026-12-25 for the local demonstration. "
                "Each picture is used once. Rights basis: owner statement; see the approval record.",
                "subjects": subjects,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    print("additions sha256", sha(ADDITIONS.read_bytes()))
    print("review sha256", sha(REVIEW.read_bytes()))


if __name__ == "__main__":
    main()
