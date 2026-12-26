"""Independent source and protected-file checks; no application mutations."""

import csv
import hashlib
import json
import os
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    baseline_path = ROOT / "docs/engineering/m1/evidence/PROTECTED_BASELINE_2026-11-19.json"
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    failures: list[str] = []
    for item in baseline["files"]:
        path = ROOT / item["path"]
        if not path.is_file():
            failures.append(f"Missing protected file: {item['path']}")
        else:
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != item["sha256"]:
                    failures.append(f"Changed protected file: {item['path']}")

    for item in baseline["junctions"]:
        path = ROOT / item["path"]
        if not path.is_junction() or os.readlink(path).casefold() != item["target"].casefold():
            failures.append(f"Changed protected junction: {item['path']}")

    original = json.loads((ROOT / "data/synthetic/retail_seed.json").read_text(encoding="utf-8"))[
        "tables"
    ]
    expanded = json.loads(
        (ROOT / "data/synthetic/retail_catalogue_18.json").read_text(encoding="utf-8")
    )["tables"]
    assert sum(map(len, original.values())) == 162
    assert sum(map(len, expanded.values())) == 208
    for table, rows in original.items():
        expanded_rows = {row["id"]: row for row in expanded[table]}
        assert all(expanded_rows[row["id"]] == row for row in rows), table

    merchants = {row["id"]: row for row in expanded["merchants"]}
    products = {row["id"]: row for row in expanded["products"]}
    variants = {row["id"]: row for row in expanded["product_variants"]}
    inventory = {row["variant_id"]: row for row in expanded["inventory"]}
    assert (len(merchants), len(products), len(variants), len(inventory)) == (2, 18, 26, 26)
    assert set(inventory) == set(variants)
    assert len({row["sku"] for row in variants.values()}) == 26
    for variant in variants.values():
        product = products[variant["product_id"]]
        assert (
            variant["merchant_id"]
            == product["merchant_id"]
            == inventory[variant["id"]]["merchant_id"]
        )
        assert product["merchant_id"] in merchants
        assert inventory[variant["id"]]["reserved"] == 0
        assert inventory[variant["id"]]["on_hand"] >= 0

    with (ROOT / "data/exports/catalogue_18/PRODUCT_VARIANT_IMAGE_MAP.csv").open(
        newline="", encoding="utf-8-sig"
    ) as stream:
        mappings = list(csv.DictReader(stream))
    assert len(mappings) == 26
    assert {row["Variant ID"] for row in mappings} == set(variants)
    subject_products: dict[str, set[str]] = defaultdict(set)
    subject_merchants: dict[str, set[str]] = defaultdict(set)
    subject_filenames: dict[str, set[str]] = defaultdict(set)
    subject_variants: dict[str, list[dict]] = defaultdict(list)
    for mapping in mappings:
        variant = variants[mapping["Variant ID"]]
        assert mapping["SKU"] == variant["sku"]
        assert mapping["Product ID"] == variant["product_id"]
        assert mapping["Merchant ID"] == variant["merchant_id"]
        subject = mapping["Image subject ID"]
        subject_products[subject].add(mapping["Product ID"])
        subject_merchants[subject].add(mapping["Merchant ID"])
        subject_filenames[subject].add(mapping["Intended filename"])
        subject_variants[subject].append(variant)
    assert len(subject_products) == 18
    assert all(
        len(values) == 1
        for groups in (subject_products, subject_merchants, subject_filenames)
        for values in groups.values()
    )
    assert len({next(iter(values)) for values in subject_filenames.values()}) == 18
    assert {row["attributes"]["size"] for row in subject_variants["CATIMG-J01"]} == {
        f"EU{size}" for size in range(39, 45)
    }
    assert {row["attributes"]["size"] for row in subject_variants["CATIMG-H05"]} == {
        "S",
        "M",
        "L",
        "XL",
    }
    assert all(
        row["attributes"]["sale_unit"] == "pair" and row["attributes"]["pieces_per_sale_unit"] == 2
        for row in subject_variants["CATIMG-J01"]
    )
    assert all(
        row["attributes"]["sale_unit"] == "set" and row["attributes"]["pieces_per_sale_unit"] == 2
        for row in subject_variants["CATIMG-H04"]
    )

    assets = json.loads(
        (ROOT / "data/manifests/CAT_G4_ASSET_MANIFEST_2026-11-15.json").read_text(encoding="utf-8")
    )["assets"]
    assert len(assets) == 10
    for asset in assets:
        with (ROOT / asset["relative_path"]).open("rb") as stream:
            assert hashlib.file_digest(stream, "sha256").hexdigest() == asset["sha256"]
        assert set(asset["variant_ids"]) == {
            row["id"] for row in subject_variants[asset["subject_id"]]
        }
        assert subject_products[asset["subject_id"]] == {asset["product_id"]}
        assert subject_merchants[asset["subject_id"]] == {asset["merchant_id"]}

    overlay = json.loads(
        (ROOT / "data/manifests/M1_IMAGE_REVIEW_2026-11-19.json").read_text(encoding="utf-8")
    )
    authority = ROOT / overlay["authority"]
    assert hashlib.sha256(authority.read_bytes()).hexdigest() == overlay["authority_sha256"]
    assert len(overlay["subjects"]) == 18
    assert {row["subject_id"] for row in overlay["subjects"]} == set(subject_variants)
    asset_by_subject = {row["subject_id"]: row for row in assets}
    visual_approvals = 0
    for item in overlay["subjects"]:
        subject = item["subject_id"]
        assert subject_merchants[subject] == {item["merchant_id"]}
        assert subject_products[subject] == {item["product_id"]}
        assert set(item["variant_ids"]) == {row["id"] for row in subject_variants[subject]}
        assert item["rights_review_status"] == "PENDING_APPLICABLE_ACCOUNT_AGREEMENT"
        assert item["eligible_for_serving"] is False
        assert item["image_url"] is None
        assert item["alt_text"]
        if subject in asset_by_subject:
            asset = asset_by_subject[subject]
            assert item["visual_review_status"] == "OWNER_APPROVED"
            assert item["final_asset_sha256"] == asset["sha256"]
            assert item["final_asset_path"] == asset["relative_path"]
            assert item["visual_approval_source_sha256"] == overlay["authority_sha256"]
            visual_approvals += 1
        else:
            assert item["visual_review_status"] == "NOT_APPROVED"
            assert item["final_asset_sha256"] is None
    assert visual_approvals == 10

    result = {
        "status": "PASS" if not failures else "REVISE",
        "protected_files": len(baseline["files"]),
        "protected_junctions": len(baseline["junctions"]),
        "source_records": 208,
        "original_records_preserved": 162,
        "merchants": 2,
        "products": 18,
        "variants": 26,
        "inventory": 26,
        "image_subjects": 18,
        "cat_g4_exact_image_hashes": 10,
        "hash_bound_owner_visual_approvals": visual_approvals,
        "rights_cleared_assets": 0,
        "placeholder_mappings": 18,
        "failures": failures,
        "scope": "Source files, source relationships and hashes only; application behavior is separately tested.",
    }
    print(json.dumps(result, indent=2))
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
