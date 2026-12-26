"""Independent checks for the owner-authorized offline CAT-G2 candidate."""
import argparse
import copy
import csv
import hashlib
import importlib
import io
import json
from pathlib import Path
import subprocess
import sys
import uuid
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SCRATCH = ROOT / "qa/runs/catalogue_18/g2"
NAMESPACE = uuid.UUID("9b9fc150-31bd-45e5-9607-2ec631200e12")
OUTPUTS = (
    "data/synthetic/catalogue_expansion_preview.json",
    "data/synthetic/retail_catalogue_18.json",
    "data/manifests/catalogue_18_preparation.json",
    "data/manifests/catalogue_18_image_subject_mapping.json",
)
BASELINE = "data/synthetic/retail_seed.json"
IMAGE_MANIFEST = "data/exports/PRODUCT_IMAGE_MANIFEST.csv"
INPUTS = (
    BASELINE, IMAGE_MANIFEST,
    "collaboration/snapshots/2026-11-12-before-g1-g3-approval/PRODUCT_CATALOGUE_EXPANSION_PROPOSAL.md",
    "collaboration/handoffs/incoming/OWNER_APPROVAL_CATALOGUE_G1_G3_2026-11-12.md",
    "data/generate_synthetic.py",
    "docs/engineering/CATALOGUE_G2_DATA_PREPARATION_AUTHORIZATION.md",
    "docs/product/CATALOGUE_G1_G3_APPROVAL_2026-11-12.md",
    "docs/product/CATALOGUE_DESIGN_DECISION_2026-11-11.md",
    "data/exports/APPROVED_PRODUCT_VISUAL_ATTRIBUTES.md",
)

# These expected values come from the frozen owner-reviewed proposal, not the generator.
PRODUCTS = (
    ("J01", 0, 4, "Everyday sneakers", "clothing", 5900, "cream-white", "cream-white low-top synthetic-leather/mesh footwear with white rubber soles", (("EU39", 8), ("EU40", 12), ("EU41", 16), ("EU42", 16), ("EU43", 12), ("EU44", 8)), "juniper-j01-everyday-sneakers-main.png"),
    ("J02", 0, 5, "Smartwatch", "electronics", 7900, "dark navy", "dark navy silicone strap, rectangular black display and minimalist casing", (("standard", 24),), "juniper-j02-smartwatch-main.png"),
    ("J03", 0, 6, "Crossbody bag", "accessories", 3500, "tan brown", "tan-brown synthetic leather, adjustable strap and one zippered main compartment", (("standard", 30),), "juniper-j03-crossbody-bag-main.png"),
    ("J04", 0, 7, "Reusable water bottle", "home_goods", 2400, "silver", "brushed silver stainless steel, screw-top lid and 750 mL capacity", (("standard", 40),), "juniper-j04-reusable-water-bottle-main.png"),
    ("J05", 0, 8, "Wireless mouse", "electronics", 2900, "black", "matte black curved shell, scroll wheel and two primary buttons", (("standard", 30),), "juniper-j05-wireless-mouse-main.png"),
    ("H01", 1, 4, "Table lamp", "home_goods", 4900, "beige", "beige ceramic base, cream fabric shade and simple circular shape", (("standard", 20),), "harbor-h01-table-lamp-main.png"),
    ("H02", 1, 5, "Everyday backpack", "accessories", 4500, "black", "black woven canvas, padded shoulder straps and front zipper pocket", (("standard", 28),), "harbor-h02-everyday-backpack-main.png"),
    ("H03", 1, 6, "Bluetooth speaker", "electronics", 3900, "charcoal", "charcoal-grey cylindrical body with a fabric grille", (("standard", 26),), "harbor-h03-bluetooth-speaker-main.png"),
    ("H04", 1, 7, "Cotton towel set", "home_goods", 3200, "sage green", "two sage-green rectangular cotton bath towels with a soft woven texture", (("standard", 36),), "harbor-h04-cotton-towel-set-main.png"),
    ("H05", 1, 8, "Hooded sweatshirt", "clothing", 4600, "dark navy", "dark navy cotton-blend pullover with drawstrings and kangaroo pocket", (("S", 12), ("M", 18), ("L", 18), ("XL", 12)), "harbor-h05-hooded-sweatshirt-main.png"),
)


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def same_json(actual, expected, message):
    actual_text = json.dumps(actual, sort_keys=True, ensure_ascii=False, allow_nan=False)
    expected_text = json.dumps(expected, sort_keys=True, ensure_ascii=False, allow_nan=False)
    require(actual_text == expected_text, message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON member: " + key)
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError("Non-finite JSON number: " + value)


def decode(raw):
    return json.loads(raw, object_pairs_hook=unique_object, parse_constant=reject_constant)


def expected_additions():
    expected = {"products": [], "product_variants": [], "inventory": []}
    for label, merchant_number, slot, name, category, price, color, description, options, _ in PRODUCTS:
        merchant = str(uuid.uuid5(NAMESPACE, f"merchant-{merchant_number}"))
        product = str(uuid.uuid5(NAMESPACE, f"product-{merchant_number}-{slot}"))
        expected["products"].append({"id": product, "merchant_id": merchant, "source_kind": "synthetic", "name": name, "category": category, "description": description})
        for size, quantity in options:
            suffix = "" if size == "standard" else "-" + size.lower()
            key = f"variant-{merchant_number}-{slot}{suffix}"
            variant = str(uuid.uuid5(NAMESPACE, key))
            sku = f"DEMO-{merchant_number}-{slot}" + ("" if size == "standard" else "-" + size)
            sale_unit = "pair" if label == "J01" else "set" if label == "H04" else "item"
            attributes = {"color": color, "size": size, "sale_unit": sale_unit, "pieces_per_sale_unit": 2 if label in ("J01", "H04") else 1}
            expected["product_variants"].append({"id": variant, "merchant_id": merchant, "source_kind": "synthetic", "product_id": product, "sku": sku, "attributes": attributes, "catalogue_price_cents": price, "currency": "USD", "image_status": "awaiting_asset_level_license_verification"})
            inventory_id = str(uuid.uuid5(NAMESPACE, key.replace("variant-", "inventory-", 1)))
            expected["inventory"].append({"id": inventory_id, "merchant_id": merchant, "source_kind": "synthetic", "variant_id": variant, "on_hand": quantity, "reserved": 0})
    return expected


def check_combined(baseline, combined):
    expected = copy.deepcopy(baseline)
    additions = expected_additions()
    for table, rows in additions.items():
        expected["tables"][table].extend(rows)
    same_json(combined, expected, "Combined fixture differs from exact preserved baseline plus approved additions")
    all_rows = [row for rows in combined["tables"].values() for row in rows]
    require(len(all_rows) == 208, "Combined count must be 208")
    require(len({row["id"] for row in all_rows}) == 208, "Global ID collision")
    variants = combined["tables"]["product_variants"]
    require(len({row["sku"] for row in variants}) == 26, "SKU collision")
    return additions


def protected_hashes():
    before = decode((SCRATCH / "protected_before.json").read_bytes())["files"]
    for relative, expected in before.items():
        path = ROOT / relative
        require(path.is_file() and sha(path.read_bytes()) == expected, "Protected file changed or missing: " + relative)
    return len(before)


def check_mapping(mapping, combined, manifest_rows):
    tables = combined["tables"]
    merchants = {row["id"]: row["name"] for row in tables["merchants"]}
    variants = {row["id"]: row for row in tables["product_variants"]}
    subjects = []
    links = []
    for row in manifest_rows:
        variant = variants[row["Variant IDs"]]
        subjects.append({
            "subject_id": row["Image subject ID"], "merchant_id": variant["merchant_id"],
            "merchant_name": merchants[variant["merchant_id"]], "product_id": variant["product_id"],
            "intended_filename": row["Intended filename"], "variant_ids": [variant["id"]],
            "skus": [variant["sku"]], "preserved_manifest_row": row,
        })
        links.append({"merchant_id": variant["merchant_id"], "product_id": variant["product_id"],
                      "variant_id": variant["id"], "sku": variant["sku"], "subject_id": row["Image subject ID"]})
    for label, merchant_number, slot, _, _, _, _, _, _, filename in PRODUCTS:
        product_id = str(uuid.uuid5(NAMESPACE, f"product-{merchant_number}-{slot}"))
        merchant_id = str(uuid.uuid5(NAMESPACE, f"merchant-{merchant_number}"))
        members = [row for row in tables["product_variants"] if row["product_id"] == product_id]
        subject_id = "CATIMG-" + label
        subjects.append({
            "subject_id": subject_id, "merchant_id": merchant_id, "merchant_name": merchants[merchant_id],
            "product_id": product_id, "intended_filename": filename,
            "variant_ids": [row["id"] for row in members], "skus": [row["sku"] for row in members],
            "generation_status": "NOT_GENERATED", "visual_review_status": "NOT_REVIEWED",
            "rights_review_status": "NOT_REVIEWED", "actual_file": "NOT SPECIFIED",
            "actual_date": "NOT SPECIFIED", "actual_hash": "NOT SPECIFIED",
        })
        links.extend({"merchant_id": merchant_id, "product_id": product_id, "variant_id": row["id"],
                      "sku": row["sku"], "subject_id": subject_id} for row in members)
    same_json(mapping["subjects"], subjects, "Image subjects or existing progress differ")
    same_json(mapping["variant_mappings"], links, "Explicit variant image links differ")
    require(len({row["subject_id"] for row in subjects}) == 18, "Subject count/uniqueness")
    require(len({row["intended_filename"] for row in subjects}) == 18, "Filename collision")
    require(len({row["variant_id"] for row in links}) == 26, "Variant link count/uniqueness")


def check_packet(raw_outputs):
    require(set(raw_outputs) == set(OUTPUTS), "Unexpected output file set")
    values = {name: decode(raw) for name, raw in raw_outputs.items()}
    baseline = decode((ROOT / BASELINE).read_bytes())
    additions = check_combined(baseline, values[OUTPUTS[1]])
    same_json(values[OUTPUTS[0]], {"schema_version": 1, "source_kind": "synthetic", "tables": additions}, "Preview does not contain exactly the approved 46 additions")
    rows = list(csv.DictReader(io.StringIO((ROOT / IMAGE_MANIFEST).read_text(encoding="utf-8"))))
    mapping = values[OUTPUTS[3]]
    require(set(mapping) == {"schema_version", "baseline_sha256", "approval_sha256", "image_manifest_sha256", "combined_sha256", "subjects", "variant_mappings"}, "Mapping schema fields")
    require(type(mapping["schema_version"]) is int and mapping["schema_version"] == 1, "Mapping schema version")
    same_json({key: mapping[key] for key in ("baseline_sha256", "approval_sha256", "image_manifest_sha256", "combined_sha256")}, {
        "baseline_sha256": sha((ROOT / BASELINE).read_bytes()),
        "approval_sha256": sha((ROOT / "collaboration/handoffs/incoming/OWNER_APPROVAL_CATALOGUE_G1_G3_2026-11-12.md").read_bytes()),
        "image_manifest_sha256": sha((ROOT / IMAGE_MANIFEST).read_bytes()),
        "combined_sha256": sha(raw_outputs[OUTPUTS[1]]),
    }, "Mapping provenance hashes")
    check_mapping(mapping, values[OUTPUTS[1]], rows)
    manifest = values[OUTPUTS[2]]
    require(set(manifest) == {"schema_version", "source_kind", "scope", "inputs", "code", "outputs", "counts", "tables", "validation", "limits"}, "Preparation manifest schema")
    require(type(manifest["schema_version"]) is int and manifest["schema_version"] == 1, "Preparation schema version")
    require(manifest["source_kind"] == "synthetic" and manifest["scope"] == "CAT-G2 offline candidates; owner acceptance pending", "Candidate authorization state")
    same_json(manifest["counts"], {"baseline": 162, "new": 46, "combined": 208}, "Manifest counts")
    expected_counts = {name: len(records) for name, records in values[OUTPUTS[1]]["tables"].items()}
    same_json(manifest["tables"], expected_counts, "Manifest table counts")
    expected_output_hashes = {name: sha(raw_outputs[name]) for name in (OUTPUTS[0], OUTPUTS[1], OUTPUTS[3])}
    same_json(manifest["outputs"], expected_output_hashes, "Manifest output hashes")
    same_json(manifest["code"], {name: sha((ROOT / name).read_bytes()) for name in ("data/generate_catalogue_expansion.py", "qa/verify_catalogue_expansion.py")}, "Preparation code hashes")
    same_json(manifest["inputs"], {name: sha((ROOT / name).read_bytes()) for name in INPUTS}, "Pinned input set or hashes differ")
    require(manifest["validation"]["status"] == "PASS" and manifest["validation"]["records"] == 208, "Generic validation status/count")
    same_json(manifest["validation"]["tables"], expected_counts, "Generic validation table counts")
    require("Static" in manifest["limits"] or "static" in manifest["limits"], "Static validation limit must be stated")
    return values


def expect_rejection(action, label, exception=ValueError, message=None):
    try:
        action()
    except exception as error:
        if message is not None:
            require(message in str(error), "Unexpected rejection reason for " + label + ": " + str(error))
        return label
    raise AssertionError("Invalid case accepted: " + label)


def exercise_validation(generator, raw_outputs):
    values = check_packet(raw_outputs)
    baseline = decode((ROOT / BASELINE).read_bytes())
    combined = values[OUTPUTS[1]]
    cases = (
        ("old purchase snapshot", lambda item: item["tables"]["order_items"][0].__setitem__("purchase_price_cents", 1)),
        ("baseline metadata", lambda item: item["metadata"].__setitem__("seed", 1)),
        ("missing product", lambda item: item["tables"]["products"].pop()),
        ("missing size", lambda item: item["tables"]["product_variants"].pop()),
        ("missing EU44", lambda item: item["tables"]["product_variants"].pop(13)),
        ("extra inventory", lambda item: item["tables"]["inventory"].append(copy.deepcopy(item["tables"]["inventory"][-1]))),
        ("changed category", lambda item: item["tables"]["products"][-1].__setitem__("category", "electronics")),
        ("changed description", lambda item: item["tables"]["products"][-1].__setitem__("description", "unapproved warranty")),
        ("global ID collision", lambda item: item["tables"]["products"][-1].__setitem__("id", item["tables"]["customers"][0]["id"])),
        ("wrong UUID binding", lambda item: item["tables"]["product_variants"][-1].__setitem__("id", str(uuid.uuid5(uuid.NAMESPACE_DNS, "wrong")))),
        ("wrong inventory UUID binding", lambda item: item["tables"]["inventory"][-1].__setitem__("id", str(uuid.uuid5(uuid.NAMESPACE_DNS, "wrong-inventory")))),
        ("duplicate SKU", lambda item: item["tables"]["product_variants"][-1].__setitem__("sku", "DEMO-0-0")),
        ("unapproved SKU", lambda item: item["tables"]["product_variants"][-1].__setitem__("sku", "DEMO-1-8-XXL")),
        ("wrong product FK", lambda item: item["tables"]["product_variants"][-1].__setitem__("product_id", item["tables"]["customers"][0]["id"])),
        ("foreign variant merchant", lambda item: item["tables"]["product_variants"][-1].__setitem__("merchant_id", item["tables"]["merchants"][0]["id"])),
        ("foreign inventory merchant", lambda item: item["tables"]["inventory"][-1].__setitem__("merchant_id", item["tables"]["merchants"][0]["id"])),
        ("wrong currency", lambda item: item["tables"]["product_variants"][-1].__setitem__("currency", "EUR")),
        ("changed approved price", lambda item: item["tables"]["product_variants"][-1].__setitem__("catalogue_price_cents", 4601)),
        ("fractional price", lambda item: item["tables"]["product_variants"][-1].__setitem__("catalogue_price_cents", 4600.0)),
        ("Boolean price", lambda item: item["tables"]["product_variants"][-1].__setitem__("catalogue_price_cents", True)),
        ("fractional stock", lambda item: item["tables"]["inventory"][-1].__setitem__("on_hand", 12.0)),
        ("Boolean stock", lambda item: item["tables"]["inventory"][-1].__setitem__("on_hand", True)),
        ("negative stock", lambda item: item["tables"]["inventory"][-1].__setitem__("on_hand", -1)),
        ("nonzero reserved", lambda item: item["tables"]["inventory"][-1].__setitem__("reserved", 13)),
        ("Boolean zero reserved", lambda item: item["tables"]["inventory"][-1].__setitem__("reserved", False)),
        ("fractional zero reserved", lambda item: item["tables"]["inventory"][-1].__setitem__("reserved", 0.0)),
        ("sneakers sold singly", lambda item: item["tables"]["product_variants"][8]["attributes"].__setitem__("sale_unit", "item")),
        ("towels counted individually", lambda item: item["tables"]["product_variants"][-5]["attributes"].__setitem__("pieces_per_sale_unit", 1)),
        ("Boolean piece quantity", lambda item: item["tables"]["product_variants"][-1]["attributes"].__setitem__("pieces_per_sale_unit", True)),
        ("wrong size", lambda item: item["tables"]["product_variants"][-1]["attributes"].__setitem__("size", "XXL")),
        ("wrong colour", lambda item: item["tables"]["product_variants"][-1]["attributes"].__setitem__("color", "red")),
        ("extra product spec", lambda item: item["tables"]["products"][-1].__setitem__("warranty", "five years")),
        ("inventory wrong variant", lambda item: item["tables"]["inventory"][-1].__setitem__("variant_id", item["tables"]["product_variants"][0]["id"])),
    )
    passed = []
    for label, mutate in cases:
        candidate = copy.deepcopy(combined)
        mutate(candidate)
        expect_rejection(lambda: check_combined(baseline, candidate), "independent oracle: " + label, AssertionError)
        passed.append(expect_rejection(lambda: generator.validate_combined(baseline, candidate), "generator boundary: " + label))
    input_bytes = generator.load_inputs()
    for relative in input_bytes:
        changed = dict(input_bytes)
        changed[relative] += b"\nQA-CHANGED-INPUT"
        passed.append(expect_rejection(lambda: generator.build_outputs(changed), "input hash: " + relative))
    manifest_rows = list(csv.DictReader(io.StringIO((ROOT / IMAGE_MANIFEST).read_text(encoding="utf-8"))))
    input_hashes = {name: sha(raw) for name, raw in input_bytes.items()}
    mapping_cases = (
        ("missing image link", lambda item: item["variant_mappings"].pop()),
        ("duplicate image link", lambda item: item["variant_mappings"].append(copy.deepcopy(item["variant_mappings"][-1]))),
        ("cross-product image link", lambda item: item["variant_mappings"][-1].__setitem__("subject_id", "CATIMG-J01")),
        ("cross-merchant image link", lambda item: item["variant_mappings"][-1].__setitem__("merchant_id", item["variant_mappings"][0]["merchant_id"])),
        ("foreign subject product", lambda item: item["subjects"][-1].__setitem__("product_id", item["subjects"][0]["product_id"])),
        ("foreign subject merchant", lambda item: item["subjects"][-1].__setitem__("merchant_id", item["subjects"][0]["merchant_id"])),
        ("duplicate filename", lambda item: item["subjects"][-1].__setitem__("intended_filename", item["subjects"][0]["intended_filename"])),
        ("missing size subject member", lambda item: item["subjects"][-1]["variant_ids"].pop()),
        ("old review reset", lambda item: item["subjects"][0]["preserved_manifest_row"].__setitem__("Generation status", "READY FOR GENERATION")),
        ("old prompt rewrite", lambda item: item["subjects"][0]["preserved_manifest_row"].__setitem__("Main image prompt", "different")),
        ("false generated status", lambda item: item["subjects"][-1].__setitem__("generation_status", "GENERATED")),
        ("false visual approval", lambda item: item["subjects"][-1].__setitem__("visual_review_status", "APPROVED")),
        ("false rights approval", lambda item: item["subjects"][-1].__setitem__("rights_review_status", "APPROVED")),
        ("invented actual asset", lambda item: item["subjects"][-1].__setitem__("actual_file", "made-up.png")),
        ("wrong mapping provenance", lambda item: item.__setitem__("baseline_sha256", "0" * 64)),
    )
    for label, mutate in mapping_cases:
        candidate = copy.deepcopy(values[OUTPUTS[3]])
        mutate(candidate)
        expect_rejection(lambda: check_mapping(candidate, combined, manifest_rows) if label != "wrong mapping provenance" else require(candidate["baseline_sha256"] == sha((ROOT / BASELINE).read_bytes()), "wrong hash"), "independent oracle: " + label, AssertionError)
        passed.append(expect_rejection(lambda: generator.validate_mapping(candidate, combined, manifest_rows, input_hashes), "generator boundary: " + label))
    return passed


def read_outputs(root):
    return {name: (root / name).read_bytes() for name in OUTPUTS}


def output_state(root):
    return {name: {"sha256": sha((root / name).read_bytes()), "mtime_ns": (root / name).stat().st_mtime_ns} for name in OUTPUTS}


def checked_root(value):
    path = Path(value).absolute().resolve()
    fixed = {ROOT, *(SCRATCH / name for name in ("repro-a", "repro-b", "negative-cases", "refusal"))}
    if path in fixed:
        return path
    registry = SCRATCH / "recovery_roots.json"
    if path.parent == SCRATCH and path.name.startswith("recovery-") and registry.is_file():
        require(path.relative_to(ROOT).as_posix() in decode(registry.read_bytes())["output_roots"], "Unregistered recovery root")
        return path
    raise AssertionError("Checker root outside exact CAT-G2 read scope")


def repeat_generator(root):
    before = output_state(root)
    command = [sys.executable, "-B", "data/generate_catalogue_expansion.py", "--output-root", str(root)]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True)
    require(result.stdout.startswith("UNCHANGED:"), "Identical run did not report UNCHANGED")
    same_json(output_state(root), before, "Identical run changed bytes or mtimes")
    return {"command": command, "exit_code": result.returncode, "stdout": result.stdout.strip(), "bytes_and_mtimes_unchanged": True}


def checked_evidence_path(path):
    absolute = path.absolute()
    require(absolute.is_relative_to(SCRATCH) and ".." not in absolute.parts, "Evidence path outside approved scratch scope")
    for part in (absolute, *absolute.parents):
        require(not part.is_symlink() and not part.is_junction(), "Redirected evidence path: " + str(part))
        if part != absolute and part.exists():
            require(part.is_dir(), "Evidence parent is not a directory: " + str(part))
    resolved = absolute.resolve()
    require(resolved.is_relative_to(SCRATCH), "Resolved evidence path escapes scratch scope")
    return resolved


def ensure_evidence(path, raw):
    path = checked_evidence_path(path)
    if path.exists():
        require(path.is_file() and path.read_bytes() == raw, "Existing test evidence conflicts: " + str(path))
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        checked_evidence_path(path)
        with path.open("xb") as stream:
            stream.write(raw)


def make_junction(link, target):
    parent = checked_evidence_path(link.parent)
    target = checked_evidence_path(target)
    require(target.is_dir(), "Junction target must be an existing safe scratch directory")
    require(link.name not in (".", ".."), "Invalid junction endpoint")
    link = parent / link.name
    require(not link.is_symlink(), "Unexpected symbolic-link endpoint")
    if link.is_junction():
        require(link.resolve() == target, "Unexpected existing junction target")
        return
    require(not link.exists(), "Unexpected existing junction evidence")
    parent.mkdir(parents=True, exist_ok=True)
    checked_evidence_path(parent)
    quoted_link = str(link).replace("'", "''")
    quoted_target = str(target).replace("'", "''")
    command = f"New-Item -ItemType Junction -Path '{quoted_link}' -Target '{quoted_target}' | Out-Null"
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command], cwd=ROOT, capture_output=True, text=True, check=True)
    require(link.is_junction() and link.resolve() == target.resolve(), "Junction creation did not match target")


def exercise_refusals(generator, raw_outputs, refusal):
    require(refusal == SCRATCH / "refusal", "Refusal writes require the exact approved scratch root")
    recovery = SCRATCH / ("recovery-after-interruption-" + sha(raw_outputs[OUTPUTS[2]])[:12])
    root_link = SCRATCH / "recovery-redirected-root"
    redirected = SCRATCH / "recovery-redirected-destination"
    late_conflict = SCRATCH / "recovery-late-conflict"
    blocked_parent = SCRATCH / "recovery-parent-blocked"
    registry = {"output_roots": [path.relative_to(ROOT).as_posix() for path in (recovery, root_link, redirected, late_conflict, blocked_parent)]}
    registry_path = checked_evidence_path(SCRATCH / "recovery_roots.json")
    if registry_path.exists():
        registered = decode(registry_path.read_bytes())
        require(set(registered) == {"output_roots"} and type(registered["output_roots"]) is list, "Invalid recovery registry schema")
        require(len(registered["output_roots"]) == len(set(registered["output_roots"])), "Duplicate recovery registration")
        for relative in registered["output_roots"]:
            child = ROOT / relative
            require(child.parent == SCRATCH and child.name.startswith("recovery-") and ".." not in child.parts, "Recovery registration outside approved scratch children")
        require(set(registry["output_roots"]).issubset(registered["output_roots"]), "Register new packet recovery root before exercising refusals")
    else:
        ensure_evidence(registry_path, (json.dumps(registry, indent=2, sort_keys=True) + "\n").encode())
    canary = refusal / OUTPUTS[0]
    ensure_evidence(canary, b"QA CONFLICT CANARY; KEEP THIS EVIDENCE\n")
    canary_before = {"hash": sha(canary.read_bytes()), "mtime_ns": canary.stat().st_mtime_ns}
    passed = [expect_rejection(lambda: generator.write_outputs(raw_outputs, refusal), "conflicting output refusal", FileExistsError, "Conflicting candidate")]
    same_json({"hash": sha(canary.read_bytes()), "mtime_ns": canary.stat().st_mtime_ns}, canary_before, "Conflict canary overwritten")
    require(not any((refusal / name).exists() for name in OUTPUTS[1:]), "Conflict check wrote another destination")
    late_canary = late_conflict / OUTPUTS[2]
    ensure_evidence(late_canary, b"LAST MANIFEST CONFLICT; KEEP THIS EVIDENCE\n")
    late_before = {"hash": sha(late_canary.read_bytes()), "mtime_ns": late_canary.stat().st_mtime_ns}
    passed.append(expect_rejection(lambda: generator.write_outputs(raw_outputs, late_conflict), "late-destination conflict before all writes", FileExistsError, "Conflicting candidate"))
    require(not any((late_conflict / name).exists() for name in OUTPUTS if name != OUTPUTS[2]), "Late conflict wrote an earlier output")
    same_json({"hash": sha(late_canary.read_bytes()), "mtime_ns": late_canary.stat().st_mtime_ns}, late_before, "Late conflict changed canary")
    parent_canary = blocked_parent / "data/manifests"
    ensure_evidence(parent_canary, b"REGULAR FILE AT PARENT PATH; KEEP THIS EVIDENCE\n")
    parent_before = {"hash": sha(parent_canary.read_bytes()), "mtime_ns": parent_canary.stat().st_mtime_ns}
    passed.append(expect_rejection(lambda: generator.write_outputs(raw_outputs, blocked_parent), "non-directory parent before all writes", ValueError, "not a directory"))
    require(not any((blocked_parent / name).exists() for name in OUTPUTS), "Blocked parent wrote a candidate")
    same_json({"hash": sha(parent_canary.read_bytes()), "mtime_ns": parent_canary.stat().st_mtime_ns}, parent_before, "Parent refusal changed canary")
    for invalid in (ROOT / "data", ROOT / "..", SCRATCH / "not-approved", SCRATCH / "repro-a/../.."):
        passed.append(expect_rejection(lambda: generator.write_outputs(raw_outputs, invalid), "output-root refusal: " + str(invalid)))
    unexpected_outputs = dict(raw_outputs)
    unexpected_outputs[BASELINE] = b"MUST NOT BE WRITTEN"
    recovery_before = {name: {"sha256": sha((recovery / name).read_bytes()), "mtime_ns": (recovery / name).stat().st_mtime_ns} for name in OUTPUTS if (recovery / name).exists()}
    passed.append(expect_rejection(lambda: generator.write_outputs(unexpected_outputs, recovery), "unexpected output path"))
    inputs = generator.load_inputs()
    changed_inputs = dict(inputs)
    changed_inputs[BASELINE] += b"\nCHANGED PINNED INPUT"
    with patch.object(generator, "load_inputs", return_value=changed_inputs):
        passed.append(expect_rejection(lambda: generator.write_outputs(raw_outputs, recovery), "changed input at write boundary"))
    recovery_after = {name: {"sha256": sha((recovery / name).read_bytes()), "mtime_ns": (recovery / name).stat().st_mtime_ns} for name in OUTPUTS if (recovery / name).exists()}
    same_json(recovery_after, recovery_before, "Refusal changed existing recovery output")
    make_junction(root_link, refusal)
    passed.append(expect_rejection(lambda: generator.write_outputs(raw_outputs, root_link), "redirected root refusal", ValueError, "redirected"))
    make_junction(redirected / "data", refusal / "data")
    passed.append(expect_rejection(lambda: generator.write_outputs(raw_outputs, redirected), "redirected individual destination refusal", ValueError, "redirected"))
    same_json({"hash": sha(canary.read_bytes()), "mtime_ns": canary.stat().st_mtime_ns}, canary_before, "Redirected writes touched canary")

    partial = SCRATCH / "negative-cases"
    retained = partial / OUTPUTS[0]
    prior = (refusal / "interruption_evidence.json")
    if prior.is_file():
        require(decode(prior.read_bytes())["partial_sha256"] == sha(raw_outputs[OUTPUTS[0]]), "Previous interruption evidence belongs to different candidate")
        require(retained.is_file() and retained.read_bytes() == raw_outputs[OUTPUTS[0]], "Retained partial candidate changed")
        require(not any((partial / name).exists() for name in OUTPUTS[1:]), "Retained partial candidate unexpectedly completed")
        interruption = "RECHECKED RETAINED FAILURE EVIDENCE"
    else:
        require(not any((partial / name).exists() for name in OUTPUTS), "Unexpected prior negative-case output; preserve and review")
        original_open = Path.open
        exclusive_creations = 0

        def fail_second_creation(path, mode="r", *args, **kwargs):
            nonlocal exclusive_creations
            if mode == "xb" and path.is_relative_to(partial):
                exclusive_creations += 1
                if exclusive_creations == 2:
                    raise OSError("QA controlled interruption after first scratch artifact")
            return original_open(path, mode, *args, **kwargs)

        with patch.object(Path, "open", fail_second_creation):
            passed.append(expect_rejection(lambda: generator.write_outputs(raw_outputs, partial), "controlled mid-write interruption", OSError, "QA controlled interruption"))
        require(retained.is_file() and retained.read_bytes() == raw_outputs[OUTPUTS[0]], "Interruption did not retain expected first artifact")
        require(not any((partial / name).exists() for name in OUTPUTS[1:]), "Interruption produced a complete candidate")
        ensure_evidence(prior, (json.dumps({"partial_sha256": sha(retained.read_bytes()), "full_packet_accepted": False, "cause": "controlled second exclusive creation failure"}, indent=2, sort_keys=True) + "\n").encode())
        interruption = "CONTROLLED FAILURE EXECUTED"
    retained_before = {"hash": sha(retained.read_bytes()), "mtime_ns": retained.stat().st_mtime_ns}
    passed.append(expect_rejection(lambda: generator.write_outputs(raw_outputs, partial), "partial candidate retry refusal", FileExistsError, "Incomplete candidate"))
    passed.append(expect_rejection(lambda: check_packet(read_outputs(partial)), "partial packet validation refusal", FileNotFoundError))
    same_json({"hash": sha(retained.read_bytes()), "mtime_ns": retained.stat().st_mtime_ns}, retained_before, "Partial retry changed retained evidence")
    recovery_status = generator.write_outputs(raw_outputs, recovery)
    check_packet(read_outputs(recovery))
    return {"passed": passed, "interruption": interruption, "recovery_root": recovery.relative_to(ROOT).as_posix(), "recovery_status": recovery_status, "canary_unchanged": True, "partial_candidate_withdrawn": True, "original_restore_needed": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", required=True)
    parser.add_argument("--compare-root")
    parser.add_argument("--exercise-refusals")
    args = parser.parse_args()
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT / "data"))
    generator = importlib.import_module("generate_catalogue_expansion")
    protected_count = protected_hashes()
    root = checked_root(args.output_root)
    raw_outputs = read_outputs(root)
    check_packet(raw_outputs)
    result = {"status": "PASS", "protected_files": protected_count, "counts": {"new": 46, "combined": 208, "products": 18, "variants": 26, "inventory": 26, "image_subjects": 18}, "hashes": {name: sha(raw) for name, raw in raw_outputs.items()}, "validation_rejections": exercise_validation(generator, raw_outputs), "identical_rerun": repeat_generator(root), "limits": "Offline data preparation only; no database, runtime authorization, image generation, rights acceptance, CAT-G3 or M1 implementation tested."}
    if args.compare_root:
        other = checked_root(args.compare_root)
        require(read_outputs(other) == raw_outputs, "Independent output roots differ byte-for-byte")
        result["reproducibility"] = {"status": "PASS", "files": 4, "other_root": other.relative_to(ROOT).as_posix()}
    if args.exercise_refusals:
        result["refusals"] = exercise_refusals(generator, raw_outputs, checked_root(args.exercise_refusals))
    protected_hashes()
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
