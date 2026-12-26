"""Apply only reviewed image metadata; never reset retail or policy records."""

import json
from datetime import UTC, datetime
from uuid import uuid4

from dotenv import dotenv_values
from retail.database import make_engine
from retail.models import ProductImage
from retail.seed import load_approved_sources, verify_runtime_catalogue
from retail.support_models import SupportConversation
from sqlalchemy import Engine, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from scripts.images.review_assets import ROOT, TARGET, build, digest
from scripts.m2.prepare_local import snapshot

RECEIPT = (
    ROOT
    / "docs/engineering/image_policy_finalization_2026_11_22/evidence/LIVE_IMAGE_UPDATE.json"
)


def apply_review(engine: Engine) -> dict:
    payload, mappings, reviews = load_approved_sources()
    historical = json.loads(
        (ROOT / "data/manifests/M1_IMAGE_REVIEW_2026-11-19.json").read_text(
            encoding="utf-8"
        )
    )
    old = {row["subject_id"]: row for row in historical["subjects"]}
    if json.loads(TARGET.read_text(encoding="utf-8")) != build():
        raise ValueError("Current review cannot be reproduced from its evidence")
    changed = []
    with Session(engine) as db, db.begin():
        # Only the sealed 18 subjects: the 2026-12-25 additions have their own review.
        images = db.scalars(
            select(ProductImage)
            .where(ProductImage.subject_id.in_(sorted(reviews)))
            .order_by(ProductImage.subject_id)
            .with_for_update()
        ).all()
        if {image.subject_id for image in images} != set(reviews):
            raise ValueError("Runtime image subjects differ")
        for image in images:
            row = reviews[image.subject_id]
            if (image.merchant_id, image.product_id, image.filename, image.sha256) != (
                row["merchant_id"],
                row["product_id"],
                row["intended_filename"],
                row["final_asset_sha256"],
            ):
                raise ValueError(
                    "Image identity/mapping differs; refusing an overwrite"
                )
            baseline = old[image.subject_id]
            previous = (
                "approved"
                if baseline["visual_review_status"] == "OWNER_APPROVED"
                else "pending",
                "pending",
                False,
                baseline["alt_text"],
            )
            desired = (
                "approved"
                if row["visual_review_status"] == "OWNER_APPROVED"
                else "pending",
                "verified" if row["rights_review_status"] == "VERIFIED" else "pending",
                row["eligible_for_serving"],
                row["alt_text"],
            )
            current = (
                image.visual_status,
                image.rights_status,
                image.eligible,
                image.alt_text,
            )
            if current not in (previous, desired):
                raise ValueError("Unexpected review progress; request owner review")
            if current != desired:
                if not image.subject_id.startswith("CATIMG-"):
                    raise ValueError(
                        "Original eight subjects cannot be promoted by this repair"
                    )
                image.rights_status = desired[1]
                image.eligible = desired[2]
                image.alt_text = desired[3]
                changed.append(image.subject_id)
        db.flush()
        verify_runtime_catalogue(db, payload["tables"], mappings, reviews)
    return {
        "changed_subjects": changed,
        "eligible_images": sum(
            bool(row["eligible_for_serving"]) for row in reviews.values()
        ),
        "original_subjects_modified": 0,
    }


def main() -> None:
    if RECEIPT.exists():
        raise SystemExit(
            "The image-update receipt already exists; nothing was overwritten"
        )
    values = dotenv_values(ROOT / ".local/m1.env")
    raw_url = values["MIGRATION_DATABASE_URL"]
    if not raw_url:
        raise ValueError("Private migration URL is required")
    url = make_url(raw_url)
    if (url.host, url.port, url.database, url.username) != (
        "127.0.0.1",
        55432,
        "retail_m1_dev",
        "m1_migrator",
    ) or url.query:
        raise ValueError(
            "Only the reviewed local dev database without schema overrides is permitted"
        )
    engine = make_engine(raw_url)
    try:
        all_tables = inspect(engine).get_table_names()
        expected_tables = set(SupportConversation.metadata.tables) | {"alembic_version"}
        with engine.connect() as connection:
            revision = connection.scalar(
                text("SELECT version_num FROM alembic_version")
            )
        if set(all_tables) != expected_tables or revision != "0005_support":
            raise ValueError("Expected the M2 schema; review unexpected state")
        protected = sorted(name for name in all_tables if name != "product_images")
        before = snapshot(raw_url, protected)
        with Session(engine) as db:
            images = db.scalars(
                select(ProductImage).order_by(ProductImage.subject_id)
            ).all()
            previous = [
                {
                    column.key: getattr(image, column.key)
                    for column in inspect(ProductImage).columns
                }
                for image in images
            ]
        backup = (
            ROOT
            / ".local/image_policy_finalization_2026_11_22"
            / ("product_images_before_" + uuid4().hex + ".json")
        )
        backup.parent.mkdir(parents=True, exist_ok=True)
        with backup.open("x", encoding="utf-8") as stream:
            json.dump(previous, stream, indent=2)
            stream.write("\n")
        result = apply_review(engine)
        after = snapshot(raw_url, protected)
        if before != after:
            raise ValueError(
                "Non-image state changed during repair; preserve evidence and request review"
            )
        receipt = {
            "status": "PASS",
            "recorded_at": datetime.now(UTC).isoformat(),
            "review": TARGET.relative_to(ROOT).as_posix(),
            "review_sha256": digest(TARGET),
            "image_metadata_backup": backup.relative_to(ROOT).as_posix(),
            "image_metadata_backup_sha256": digest(backup),
            "protected_tables_before": before,
            "protected_tables_after": after,
            "non_image_state_unchanged": True,
            **result,
            "rollback": "Use the private image-metadata backup only after reviewed scope checks. Revert only the authorized image rights/eligible/alt-text fields; never restore or reset retail/policy tables. No automatic destructive rollback.",
        }
        RECEIPT.parent.mkdir(parents=True, exist_ok=True)
        with RECEIPT.open("x", encoding="utf-8") as stream:
            json.dump(receipt, stream, indent=2)
            stream.write("\n")
        print(
            json.dumps(
                {
                    "status": "PASS",
                    "changed_subjects": result["changed_subjects"],
                    "eligible_images": result["eligible_images"],
                    "protected_tables_unchanged": len(protected),
                    "original_subjects_modified": 0,
                }
            )
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
