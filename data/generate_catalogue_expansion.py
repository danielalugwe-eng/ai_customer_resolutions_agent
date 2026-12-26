"""Prepare owner-authorized CAT-G2 candidates without changing the original fixture."""

import argparse
from copy import deepcopy
import csv
import hashlib
import io
import json
from pathlib import Path

from generate_synthetic import identity, verify


ROOT = Path(__file__).resolve().parents[1]
INPUT_HASHES = {
    "data/synthetic/retail_seed.json": "6c69a67a738f35e045d34c8c25327fa767724ebe55b690d1ea0d8ba7582fff27",
    "collaboration/snapshots/2026-11-12-before-g1-g3-approval/PRODUCT_CATALOGUE_EXPANSION_PROPOSAL.md": "2699975d11c27b5fd741ce12075a501785996bfa6e80adedd9bc5a918422effa",
    "collaboration/handoffs/incoming/OWNER_APPROVAL_CATALOGUE_G1_G3_2026-11-12.md": "ffcef0ab81de99ce86cfcc83a47b7e214787497023edcaa5e5cac8255370ccef",
    "data/exports/PRODUCT_IMAGE_MANIFEST.csv": "cc266b9ade6606a9fc89482ec203b9f19212bc267646818c09c46c72217a2313",
    "data/generate_synthetic.py": "1f349031d699b39482ed7f7e447ffb08bdb7a904472c42bfdc3b51deb453c9da",
    "docs/engineering/CATALOGUE_G2_DATA_PREPARATION_AUTHORIZATION.md": "eda10fb9e4e178d952bd15042a38948f0090c4b3bece3410de432fcc940580e4",
    "docs/product/CATALOGUE_G1_G3_APPROVAL_2026-11-12.md": "deb59991ab9ca27d4dd653de16c43140d890d34bae2b630386876d577d98da28",
    "docs/product/CATALOGUE_DESIGN_DECISION_2026-11-11.md": "9eb214f2543e7c6fa9cf2f03918d62ae9e894b5230e4be9d5ea4998689410737",
    "data/exports/APPROVED_PRODUCT_VISUAL_ATTRIBUTES.md": "cf0ec24898fa88759fd979edcf6733ce9d5726e54aae4538d8526b69189b1e3f",
}
OUTPUT_PATHS = (
    "data/synthetic/catalogue_expansion_preview.json",
    "data/synthetic/retail_catalogue_18.json",
    "data/manifests/catalogue_18_image_subject_mapping.json",
    "data/manifests/catalogue_18_preparation.json",
)
SCRATCH = "qa/runs/catalogue_18/g2"

# Fixed owner-reviewed allocations; inserting random draws into the old builder
# would change existing Harbor records even with the original seed.
PRODUCTS = (
    ("J01", 0, 4, "Everyday sneakers", "clothing", 5900, "cream-white",
     "cream-white low-top synthetic-leather/mesh footwear with white rubber soles",
     (("EU39", "eu39", 8), ("EU40", "eu40", 12), ("EU41", "eu41", 16),
      ("EU42", "eu42", 16), ("EU43", "eu43", 12), ("EU44", "eu44", 8))),
    ("J02", 0, 5, "Smartwatch", "electronics", 7900, "dark navy",
     "dark navy silicone strap, rectangular black display and minimalist casing",
     (("standard", "", 24),)),
    ("J03", 0, 6, "Crossbody bag", "accessories", 3500, "tan brown",
     "tan-brown synthetic leather, adjustable strap and one zippered main compartment",
     (("standard", "", 30),)),
    ("J04", 0, 7, "Reusable water bottle", "home_goods", 2400, "silver",
     "brushed silver stainless steel, screw-top lid and 750 mL capacity",
     (("standard", "", 40),)),
    ("J05", 0, 8, "Wireless mouse", "electronics", 2900, "black",
     "matte black curved shell, scroll wheel and two primary buttons",
     (("standard", "", 30),)),
    ("H01", 1, 4, "Table lamp", "home_goods", 4900, "beige",
     "beige ceramic base, cream fabric shade and simple circular shape",
     (("standard", "", 20),)),
    ("H02", 1, 5, "Everyday backpack", "accessories", 4500, "black",
     "black woven canvas, padded shoulder straps and front zipper pocket",
     (("standard", "", 28),)),
    ("H03", 1, 6, "Bluetooth speaker", "electronics", 3900, "charcoal",
     "charcoal-grey cylindrical body with a fabric grille",
     (("standard", "", 26),)),
    ("H04", 1, 7, "Cotton towel set", "home_goods", 3200, "sage green",
     "two sage-green rectangular cotton bath towels with a soft woven texture",
     (("standard", "", 36),)),
    ("H05", 1, 8, "Hooded sweatshirt", "clothing", 4600, "dark navy",
     "dark navy cotton-blend pullover with drawstrings and kangaroo pocket",
     (("S", "s", 12), ("M", "m", 18), ("L", "l", 18), ("XL", "xl", 12))),
)


def json_bytes(value):
    return (json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def load_inputs():
    return {name: (ROOT / name).read_bytes() for name in INPUT_HASHES}


def check_inputs(inputs):
    if set(inputs) != set(INPUT_HASHES):
        raise ValueError("Unexpected or missing pinned input")
    for name, expected in INPUT_HASHES.items():
        if hashlib.sha256(inputs[name]).hexdigest() != expected:
            raise ValueError("Protected input differs: " + name)


def build_additions():
    additions = {"products": [], "product_variants": [], "inventory": []}
    for label, merchant_index, product_index, name, category, price, color, description, options in PRODUCTS:
        common = {"merchant_id": identity(f"merchant-{merchant_index}"), "source_kind": "synthetic"}
        product_id = identity(f"product-{merchant_index}-{product_index}")
        additions["products"].append({
            **common, "id": product_id, "name": name, "category": category, "description": description,
        })
        for size, suffix, stock in options:
            tail = f"{merchant_index}-{product_index}" + ("-" + suffix if suffix else "")
            variant_id = identity("variant-" + tail)
            sale_unit = "pair" if label == "J01" else "set" if label == "H04" else "item"
            additions["product_variants"].append({
                **common, "id": variant_id, "product_id": product_id,
                "sku": "DEMO-" + tail.upper(),
                "attributes": {"color": color, "size": size, "sale_unit": sale_unit,
                               "pieces_per_sale_unit": 2 if label in ("J01", "H04") else 1},
                "catalogue_price_cents": price, "currency": "USD",
                "image_status": "awaiting_asset_level_license_verification",
            })
            additions["inventory"].append({
                **common, "id": identity("inventory-" + tail), "variant_id": variant_id,
                "on_hand": stock, "reserved": 0,
            })
    return additions


def validate_combined(baseline, combined):
    expected = deepcopy(baseline)
    for table, rows in build_additions().items():
        expected["tables"][table].extend(rows)
    # Canonical JSON comparison distinguishes True/1 and 5900.0/5900, which
    # Python dictionary equality would otherwise treat as equal.
    if json_bytes(combined) != json_bytes(expected):
        raise ValueError("Candidate differs from the unchanged baseline plus exact approved additions")
    tables = combined["tables"]
    skus = [row["sku"] for row in tables["product_variants"]]
    if len(skus) != len(set(skus)):
        raise ValueError("Variant SKU collision")
    return verify(combined)


def build_mapping(combined, manifest_rows, input_hashes):
    tables = combined["tables"]
    merchants = {row["id"]: row["name"] for row in tables["merchants"]}
    variants = {row["id"]: row for row in tables["product_variants"]}
    subjects = []
    links = []

    def add_subject(subject_id, product_id, filename, variant_ids, preserved_row=None):
        grouped = [variants[variant_id] for variant_id in variant_ids]
        merchant_id = grouped[0]["merchant_id"]
        if any(row["merchant_id"] != merchant_id or row["product_id"] != product_id for row in grouped):
            raise ValueError("Image subject crosses product or merchant")
        subject = {
            "subject_id": subject_id, "merchant_id": merchant_id,
            "merchant_name": merchants[merchant_id], "product_id": product_id,
            "intended_filename": filename, "variant_ids": variant_ids,
            "skus": [row["sku"] for row in grouped],
        }
        if preserved_row is not None:
            if (preserved_row["Merchant ID"], preserved_row["Product ID"], preserved_row["SKU"]) != (
                    merchant_id, product_id, grouped[0]["sku"]):
                raise ValueError("Existing manifest ownership differs")
            subject["preserved_manifest_row"] = preserved_row.copy()
        else:
            subject.update({
                "generation_status": "NOT_GENERATED", "visual_review_status": "NOT_REVIEWED",
                "rights_review_status": "NOT_REVIEWED", "actual_file": "NOT SPECIFIED",
                "actual_date": "NOT SPECIFIED", "actual_hash": "NOT SPECIFIED",
            })
        subjects.append(subject)
        links.extend({"merchant_id": merchant_id, "product_id": product_id,
                      "variant_id": row["id"], "sku": row["sku"], "subject_id": subject_id}
                     for row in grouped)

    if len(manifest_rows) != 8:
        raise ValueError("Expected eight preserved image subjects")
    for row in manifest_rows:
        add_subject(row["Image subject ID"], row["Product ID"], row["Intended filename"],
                    [row["Variant IDs"]], row)
    for label, merchant_index, product_index, name, *_ in PRODUCTS:
        product_id = identity(f"product-{merchant_index}-{product_index}")
        variant_ids = [row["id"] for row in tables["product_variants"] if row["product_id"] == product_id]
        merchant_name = "juniper" if merchant_index == 0 else "harbor"
        filename = f"{merchant_name}-{label.lower()}-{name.lower().replace(' ', '-')}-main.png"
        add_subject("CATIMG-" + label, product_id, filename, variant_ids)
    if (len(subjects), len(links)) != (18, 26):
        raise ValueError("Image mapping counts differ")
    for field in ("subject_id", "intended_filename"):
        if len({row[field] for row in subjects}) != 18:
            raise ValueError("Duplicate image subject or filename")
    if {row["variant_id"] for row in links} != set(variants) or len(links) != len(variants):
        raise ValueError("Image mapping must cover each variant exactly once")
    return {
        "schema_version": 1,
        "baseline_sha256": input_hashes["data/synthetic/retail_seed.json"],
        "approval_sha256": input_hashes["collaboration/handoffs/incoming/OWNER_APPROVAL_CATALOGUE_G1_G3_2026-11-12.md"],
        "image_manifest_sha256": input_hashes["data/exports/PRODUCT_IMAGE_MANIFEST.csv"],
        "combined_sha256": hashlib.sha256(json_bytes(combined)).hexdigest(),
        "subjects": subjects, "variant_mappings": links,
    }


def validate_mapping(mapping, combined, manifest_rows, input_hashes):
    if json_bytes(mapping) != json_bytes(build_mapping(combined, manifest_rows, input_hashes)):
        raise ValueError("Image mapping differs from approved bindings or preserved progress")


def build_outputs(inputs):
    check_inputs(inputs)
    baseline = json.loads(inputs["data/synthetic/retail_seed.json"])
    combined = deepcopy(baseline)
    additions = build_additions()
    for table, rows in additions.items():
        combined["tables"][table].extend(rows)
    validation = validate_combined(baseline, combined)
    manifest_rows = list(csv.DictReader(io.StringIO(inputs["data/exports/PRODUCT_IMAGE_MANIFEST.csv"].decode("utf-8"))))
    hashes = {name: hashlib.sha256(raw).hexdigest() for name, raw in inputs.items()}
    mapping = build_mapping(combined, manifest_rows, hashes)
    validate_mapping(mapping, combined, manifest_rows, hashes)
    outputs = {
        OUTPUT_PATHS[0]: json_bytes({"schema_version": 1, "source_kind": "synthetic", "tables": additions}),
        OUTPUT_PATHS[1]: json_bytes(combined),
        OUTPUT_PATHS[2]: json_bytes(mapping),
    }
    code = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in ("data/generate_catalogue_expansion.py", "qa/verify_catalogue_expansion.py")}
    outputs[OUTPUT_PATHS[3]] = json_bytes({
        "schema_version": 1, "source_kind": "synthetic",
        "scope": "CAT-G2 offline candidates; owner acceptance pending",
        "inputs": hashes, "code": code,
        "outputs": {name: hashlib.sha256(raw).hexdigest() for name, raw in outputs.items()},
        "counts": {"baseline": 162, "new": 46, "combined": 208},
        "tables": {name: len(rows) for name, rows in combined["tables"].items()},
        "validation": validation,
        "limits": "Static offline fixtures only; no active database, image generation, CAT-G3 or application execution.",
    })
    return outputs


def checked_path(path):
    absolute = path.absolute()
    for part in (absolute, *absolute.parents):
        if part.is_symlink() or part.is_junction():
            raise ValueError("Refusing redirected path: " + str(part))
        if part != absolute and part.exists() and not part.is_dir():
            raise ValueError("Output parent is not a directory: " + str(part))
    resolved = absolute.resolve()
    if not resolved.is_relative_to(ROOT):
        raise ValueError("Path escapes repository: " + str(path))
    return resolved


def resolve_output_root(path):
    resolved = checked_path(Path(path))
    allowed = {ROOT, *(ROOT / SCRATCH / name for name in ("repro-a", "repro-b", "negative-cases", "refusal"))}
    if resolved in allowed:
        return resolved
    if resolved.parent == ROOT / SCRATCH and resolved.name.startswith("recovery-"):
        registry = checked_path(ROOT / SCRATCH / "recovery_roots.json")
        if registry.is_file() and resolved.relative_to(ROOT).as_posix() in json.loads(registry.read_bytes())["output_roots"]:
            return resolved
    raise ValueError("Output root is outside the exact CAT-G2 allowlist")


def write_outputs(outputs, output_root):
    root = resolve_output_root(output_root)
    if set(outputs) != set(OUTPUT_PATHS) or outputs != build_outputs(load_inputs()):
        raise ValueError("Output set or pinned inputs differ at write boundary")
    destinations = {name: checked_path(root / name) for name in OUTPUT_PATHS}
    existing = []
    for name, path in destinations.items():
        if path.exists():
            if not path.is_file() or path.read_bytes() != outputs[name]:
                raise FileExistsError("Conflicting candidate; no writes performed: " + str(path))
            existing.append(name)
    if existing:
        if len(existing) != len(OUTPUT_PATHS):
            raise FileExistsError("Incomplete candidate retained; use a recorded recovery root")
        return "UNCHANGED"
    # Publish the preparation manifest last; a partial set is never a complete candidate.
    for name, path in destinations.items():
        check_inputs(load_inputs())
        checked_path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        checked_path(path)
        with path.open("xb") as stream:
            stream.write(outputs[name])
    return "CREATED"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", required=True, type=Path)
    args = parser.parse_args()
    status = write_outputs(build_outputs(load_inputs()), args.output_root)
    print(f"{status}: 46 additions; 208 combined records; 18 products; 26 variants; 18 planned image subjects")


if __name__ == "__main__":
    main()
