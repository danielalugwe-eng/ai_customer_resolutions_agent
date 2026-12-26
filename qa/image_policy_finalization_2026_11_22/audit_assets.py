"""Independently bind source mappings, actual PNG bytes and historical approvals."""

import csv
import hashlib
import json
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load(name: str) -> dict:
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def main() -> None:
    source = load("data/synthetic/retail_catalogue_18.json")["tables"]
    products = {row["id"]: row for row in source["products"]}
    variants = {row["id"]: row for row in source["product_variants"]}
    g4 = load("data/manifests/CAT_G4_ASSET_MANIFEST_2026-11-15.json")
    old = load("data/manifests/M1_IMAGE_REVIEW_2026-11-19.json")
    imported = load("data/manifests/chatgpt_image_import.json")
    with (ROOT / "data/exports/catalogue_18/PRODUCT_VARIANT_IMAGE_MAP.csv").open(
        encoding="utf-8", newline=""
    ) as stream:
        mappings = list(csv.DictReader(stream))
    by_subject = {row["subject_id"]: row for row in old["subjects"]}
    assert len(products) == len(by_subject) == 18
    assert len(variants) == len(mappings) == 26
    results = []
    for asset in g4["assets"]:
        path = ROOT / asset["relative_path"]
        data = path.read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        width, height = struct.unpack(">II", data[16:24])
        digest = hashlib.sha256(data).hexdigest()
        assert digest == asset["sha256"]
        assert (width, height) == (asset["width"], asset["height"])
        assert width == height and width >= 1024
        assert path.name == asset["actual_saved_filename"] == asset["intended_filename"]
        product = products[asset["product_id"]]
        assert product["merchant_id"] == asset["merchant_id"]
        subject = by_subject[asset["subject_id"]]
        assert subject["final_asset_sha256"] == digest
        assert subject["visual_review_status"] == "OWNER_APPROVED"
        assert (
            subject["product_id"] == asset["product_id"]
            and subject["merchant_id"] == asset["merchant_id"]
        )
        assigned = [
            row for row in mappings if row["Image subject ID"] == asset["subject_id"]
        ]
        assert {row["Variant ID"] for row in assigned} == set(asset["variant_ids"])
        for mapping in assigned:
            variant = variants[mapping["Variant ID"]]
            assert (
                variant["merchant_id"] == asset["merchant_id"]
                and variant["product_id"] == asset["product_id"]
            )
            assert mapping["Intended filename"] == path.name
        results.append(
            {
                "subject_id": asset["subject_id"],
                "product_id": asset["product_id"],
                "merchant_id": asset["merchant_id"],
                "product_name": product["name"],
                "path": path.relative_to(ROOT).as_posix(),
                "sha256": digest,
                "width": width,
                "height": height,
                "variant_count": len(assigned),
                "historical_visual_status": subject["visual_review_status"],
                "historical_rights_status": subject["rights_review_status"],
            }
        )
    originals = [
        row for row in old["subjects"] if not row["subject_id"].startswith("CATIMG-")
    ]
    assert len(originals) == 8 and len(results) == 10
    original_file_checks = []
    for row in imported["files"]:
        path = ROOT / row["source_path"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == row["sha256"]
        original_file_checks.append(
            {"path": row["source_path"], "sha256": row["sha256"]}
        )
    blocked = [
        {
            "subject_id": row["subject_id"],
            "product_id": row["product_id"],
            "merchant_id": row["merchant_id"],
            "product_name": row["product_name"],
            "visual_review_status": row["visual_review_status"],
            "final_asset_path": row["final_asset_path"],
            "issues": row["unresolved_visual_issues"],
        }
        for row in originals
    ]
    assert all(row["visual_review_status"] == "NOT_APPROVED" for row in blocked)
    assert len({row["path"] for row in results}) == 10
    receipt = {
        "status": "PASS",
        "date": "2026-11-22",
        "scope": "Independent actual-file/header/hash/source-map/historical-approval audit; not new owner visual approval or legal clearance",
        "total_products": 18,
        "total_variants": 26,
        "new_final_assets": results,
        "original_subjects_blocked": blocked,
        "original_input_files_preserved": original_file_checks,
        "generation_or_image_modifications": 0,
    }
    output = Path(__file__).resolve().parent / "evidence/ASSET_AUDIT.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "status": "PASS",
                "new_final_pngs": len(results),
                "original_subjects_pending": len(blocked),
                "original_input_files_verified": len(original_file_checks),
                "mapping_rows": len(mappings),
            }
        )
    )


if __name__ == "__main__":
    main()
