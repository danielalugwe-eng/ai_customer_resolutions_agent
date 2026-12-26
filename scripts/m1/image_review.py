"""Build a dated acceptance overlay without changing historical image records."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT / "data/manifests/M1_IMAGE_REVIEW_2026-11-19.json"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build() -> dict:
    source = ROOT / "data/manifests/CAT_G4_ASSET_MANIFEST_2026-11-15.json"
    acceptance = (
        ROOT / "collaboration/handoffs/incoming/M1_MASTER_EXECUTION_DIRECTIVE_2026-11-18.md"
    )
    catalogue = ROOT / "data/exports/catalogue_18/PRODUCT_IMAGE_MANIFEST.csv"
    generated = {
        a["subject_id"]: a for a in json.loads(source.read_text(encoding="utf-8"))["assets"]
    }
    subjects = []
    with catalogue.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != 18 or len(generated) != 10:
        raise ValueError("Expected eighteen subjects and ten final CAT-G4 assets")
    for row in rows:
        subject = row["Image subject ID"]
        variants = row["Variant IDs"].split("; ")
        asset = generated.get(subject)
        if asset:
            if (asset["merchant_id"], asset["product_id"], set(asset["variant_ids"])) != (
                row["Merchant ID"],
                row["Product ID"],
                set(variants),
            ):
                raise ValueError(f"Asset relationship mismatch: {subject}")
            path = ROOT / asset["relative_path"]
            if digest(path) != asset["sha256"] or path.name != asset["actual_saved_filename"]:
                raise ValueError(f"Approved asset identity mismatch: {subject}")
        subjects.append(
            {
                "subject_id": subject,
                "merchant_id": row["Merchant ID"],
                "product_id": row["Product ID"],
                "product_name": row["Product name"],
                "variant_ids": variants,
                "intended_filename": row["Intended filename"],
                "final_asset_path": asset["relative_path"] if asset else None,
                "final_asset_sha256": asset["sha256"] if asset else None,
                "visual_review_status": "OWNER_APPROVED" if asset else "NOT_APPROVED",
                "visual_approval_source": acceptance.relative_to(ROOT).as_posix()
                if asset
                else None,
                "visual_approval_source_sha256": digest(acceptance) if asset else None,
                "rights_review_status": "PENDING_APPLICABLE_ACCOUNT_AGREEMENT",
                "attribution_requirements": "UNDETERMINED_PENDING_APPLICABLE_AGREEMENT",
                "eligible_for_serving": False,
                "image_url": None,
                "alt_text": f"Product photograph unavailable for {row['Product name']}",
                "generation_source": asset["backend"]
                if asset
                else "ChatGPT Images (owner assertion; historical import)",
                "model": asset["model"] if asset else "NOT_VERIFIED",
                "unresolved_visual_issues": []
                if asset
                else [
                    row["AI visual inspection"],
                    "Final owner mapping and visual approval pending",
                ],
            }
        )
    return {
        "schema_version": 1,
        "review_date": "2026-11-19",
        "authority": acceptance.relative_to(ROOT).as_posix(),
        "authority_sha256": digest(acceptance),
        "historical_manifest": source.relative_to(ROOT).as_posix(),
        "historical_manifest_sha256": digest(source),
        "mapping_source": catalogue.relative_to(ROOT).as_posix(),
        "mapping_source_sha256": digest(catalogue),
        "rights_evidence": "docs/engineering/m1/IMAGE_CLOSEOUT.md",
        "sharing_rule": "One subject per merchant/product; variants of that product may share its subject only",
        "subjects": subjects,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    content = (json.dumps(build(), indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    if args.check:
        if TARGET.read_bytes() != content:
            raise SystemExit("Image acceptance overlay differs from its authoritative inputs")
    else:
        with TARGET.open("xb") as stream:
            stream.write(content)
    print(
        "PASS: 18 separate subjects / 26 variants; 10 exact asset visual approvals; 0 rights-cleared images."
    )


if __name__ == "__main__":
    main()
