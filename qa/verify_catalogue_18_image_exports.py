"""Independent checks for the staged CAT-G3 catalogue image packet."""

import argparse
import ast
import copy
import csv
import importlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys
from unittest.mock import patch
import zipfile

import verify_catalogue_expansion as accepted


ROOT = Path(__file__).resolve().parents[1]
SCRATCH = ROOT / "qa/runs/catalogue_18/g3"
STAGED = "data/exports/catalogue_18/"
OUTPUTS = tuple(STAGED + name for name in (
    "CHATGPT_PRODUCT_IMAGE_INVENTORY.csv", "CHATGPT_PRODUCT_IMAGE_INVENTORY.md",
    "CHATGPT_PRODUCT_IMAGE_PROMPTS.md", "PRODUCT_IMAGE_MANIFEST.csv",
    "CHATGPT_IMAGES_HANDOFF.md", "PRODUCT_VARIANT_IMAGE_MAP.csv",
    "catalogue_18_export_manifest.json",
))
BASELINE_FILE = SCRATCH / "baseline/protected_before.json"
ORIGINAL_EXPORTER = SCRATCH / "baseline/export_product_images.py"
EXPORTER = "data/export_product_images.py"
FROZEN = "collaboration/snapshots/2026-11-12-before-g1-g3-approval/PRODUCT_CATALOGUE_EXPANSION_PROPOSAL.md"
INVENTORY_FIELDS = (
    "Merchant ID", "Merchant name", "Product ID", "Variant ID", "SKU", "Product name", "Category",
    "Variant attributes", "Catalogue price cents", "Currency", "On hand", "Reserved",
    "IMAGE_SUBJECT_ID", "Intended filename", "Source-record facts", "Owner-approved visual attributes",
    "Generation status", "Visual review status", "Prompt status", "Generation readiness", "Unresolved details",
)
MAP_FIELDS = ("Merchant ID", "Product ID", "Variant ID", "SKU", "Image subject ID", "Intended filename")
EXTRA_MANIFEST_FIELDS = ("Variant SKUs", "Variant count", "Prompt status", "Generation readiness", "Unresolved details")
PAIR_OLD = "Proposed presentation: one matching pair; this sale-unit/presentation choice awaits owner review."
PAIR_APPROVED = "Show one matching pair, the owner-approved sale unit."


def parse_csv(raw):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8")))
    fields = reader.fieldnames
    accepted.require(fields is not None and len(fields) == len(set(fields)), "Missing or duplicate CSV header")
    rows = list(reader)
    accepted.require(all(set(row) == set(fields) and all(type(value) is str for value in row.values()) for row in rows), "Malformed CSV row")
    return fields, rows


def accepted_inputs():
    raw = {name: (ROOT / name).read_bytes() for name in accepted.OUTPUTS}
    values = accepted.check_packet(raw)
    fields, progress = parse_csv((ROOT / accepted.IMAGE_MANIFEST).read_bytes())
    return values[accepted.OUTPUTS[1]], values[accepted.OUTPUTS[3]], values[accepted.OUTPUTS[2]], fields, progress


def approved_prompt(subject_id):
    text = (ROOT / FROZEN).read_text(encoding="utf-8")
    match = re.search(r"^### " + re.escape(subject_id) + r"[^\n]*\n\n([^\n]+)", text, re.MULTILINE)
    accepted.require(match is not None, "Approved draft paragraph missing: " + subject_id)
    prompt = match.group(1)
    if subject_id == "CATIMG-J01":
        accepted.require(prompt.count(PAIR_OLD) == 1, "Reviewed pair sentence differs")
        prompt = prompt.replace(PAIR_OLD, PAIR_APPROVED)
    return prompt + "\n"


def preserved_files():
    checkpoint = accepted.decode(BASELINE_FILE.read_bytes())
    before = checkpoint["files"]
    accepted.require(before[EXPORTER] == "98402a688b1cdb318c613172758a79c26f4a0527e1265f55dc841d32ad9b8718", "Pre-edit exporter differs from approved plan")
    accepted.require(accepted.sha(ORIGINAL_EXPORTER.read_bytes()) == before[EXPORTER], "Original exporter backup differs from pre-edit baseline")
    for name, digest in before.items():
        if name != EXPORTER:
            path = ROOT / name
            accepted.require(path.is_file() and accepted.sha(path.read_bytes()) == digest, "Protected G3 file changed or missing: " + name)
    for relative, target in checkpoint["junctions"].items():
        path = ROOT / relative
        accepted.require(path.is_junction() and str(path.resolve()) == target, "Pre-existing G2 test junction changed: " + relative)
    return len(before) - 1


def check_packet(raw_outputs):
    accepted.require(set(raw_outputs) == set(OUTPUTS), "Expected exactly seven staged paths")
    fixture, mapping, _, old_fields, old_rows = accepted_inputs()
    tables = fixture["tables"]
    products = {row["id"]: row for row in tables["products"]}
    variants = {row["id"]: row for row in tables["product_variants"]}
    inventory = {row["variant_id"]: row for row in tables["inventory"]}
    merchants = {row["id"]: row["name"] for row in tables["merchants"]}
    links = {row["variant_id"]: row for row in mapping["variant_mappings"]}
    subjects = {row["subject_id"]: row for row in mapping["subjects"]}
    old = {row["Image subject ID"]: row for row in old_rows}
    inv_fields, inv_rows = parse_csv(raw_outputs[OUTPUTS[0]])
    accepted.same_json(inv_fields, list(INVENTORY_FIELDS), "Inventory CSV schema differs")
    accepted.require(len(inv_rows) == 26 and len({row["Variant ID"] for row in inv_rows}) == 26, "Inventory must have 26 unique variants")
    accepted.require({row["Variant ID"] for row in inv_rows} == set(variants), "Inventory coverage differs")
    for row in inv_rows:
        variant = variants[row["Variant ID"]]
        product = products[variant["product_id"]]
        stock = inventory[variant["id"]]
        subject = subjects[links[variant["id"]]["subject_id"]]
        expected = {
            "Merchant ID": variant["merchant_id"], "Merchant name": merchants[variant["merchant_id"]],
            "Product ID": product["id"], "Variant ID": variant["id"], "SKU": variant["sku"],
            "Product name": product["name"], "Category": product["category"],
            "Catalogue price cents": str(variant["catalogue_price_cents"]), "Currency": variant["currency"],
            "On hand": str(stock["on_hand"]), "Reserved": str(stock["reserved"]),
            "IMAGE_SUBJECT_ID": subject["subject_id"], "Intended filename": subject["intended_filename"],
            "Generation status": old[subject["subject_id"]]["Generation status"] if subject["subject_id"] in old else "NOT_GENERATED",
            "Visual review status": old[subject["subject_id"]]["Visual review status"] if subject["subject_id"] in old else "NOT_REVIEWED",
        }
        accepted.same_json({key: row[key] for key in expected}, expected, "Inventory identity/value/progress mismatch")
        accepted.same_json(accepted.decode(row["Variant attributes"]), variant["attributes"], "Variant attributes differ")
        expected_core = {"merchant_id": variant["merchant_id"], "product_id": product["id"], "variant_id": variant["id"],
                         "name": product["name"], "category": product["category"], "sku": variant["sku"],
                         "attributes": variant["attributes"], "catalogue_price_cents": variant["catalogue_price_cents"],
                         "currency": variant["currency"], "on_hand": stock["on_hand"], "reserved": stock["reserved"], "source_kind": "synthetic"}
        accepted.same_json(accepted.decode(row["Source-record facts"]), expected_core, "Verified source facts differ")
        expected_visual = old[subject["subject_id"]]["Approved visual attributes"] if subject["subject_id"] in old else product["description"]
        accepted.require(row["Owner-approved visual attributes"] == expected_visual, "Approved visuals differ")
        if subject["subject_id"] not in old:
            accepted.require(row["Prompt status"] == "DRAFT_PENDING_OWNER_REVIEW" and row["Generation readiness"] == "OWNER_PROMPT_REVIEW_REQUIRED", "New inventory falsely ready")
        accepted.require(bool(row["Unresolved details"]), "Unresolved detail review must remain explicit")
    map_fields, map_rows = parse_csv(raw_outputs[OUTPUTS[5]])
    accepted.same_json(map_fields, list(MAP_FIELDS), "Variant-map CSV schema differs")
    expected_links = [{"Merchant ID": link["merchant_id"], "Product ID": link["product_id"],
                       "Variant ID": link["variant_id"], "SKU": link["sku"], "Image subject ID": link["subject_id"],
                       "Intended filename": subjects[link["subject_id"]]["intended_filename"]} for link in mapping["variant_mappings"]]
    accepted.require(len(map_rows) == 26, "Variant map count differs")
    accepted.same_json(sorted(map_rows, key=lambda row: row["Variant ID"]), sorted(expected_links, key=lambda row: row["Variant ID"]), "Explicit product/merchant/image joins differ")
    manifest_fields, manifest_rows = parse_csv(raw_outputs[OUTPUTS[3]])
    accepted.same_json(manifest_fields, old_fields + list(EXTRA_MANIFEST_FIELDS), "Subject manifest headers changed")
    accepted.require(len(manifest_rows) == 18 and len({row["Image subject ID"] for row in manifest_rows}) == 18, "Subject count/uniqueness differs")
    manifest = {row["Image subject ID"]: row for row in manifest_rows}
    accepted.require(set(manifest) == set(subjects), "Manifest subject identities differ")
    accepted.require(len({row["Intended filename"] for row in manifest_rows}) == 18, "Subject filenames collide")
    prompt_doc = raw_outputs[OUTPUTS[2]].decode("utf-8")
    blocks = re.findall(r"^## ([^\n]+)\n.*?```text\n(.*?)```", prompt_doc, re.MULTILINE | re.DOTALL)
    accepted.require(len(blocks) == 18 and len(dict(blocks)) == 18, "Expected 18 unique prompt sections")
    prompts = dict(blocks)
    accepted.require(set(prompts) == set(subjects), "Prompt identities differ")
    for subject_id, subject in subjects.items():
        row = manifest[subject_id]
        if subject_id in old:
            accepted.same_json({key: row[key] for key in old_fields}, old[subject_id], "Original subject/progress field changed")
            accepted.require(prompts[subject_id] == old[subject_id]["Main image prompt"], "Original prompt bytes changed")
        else:
            expected_prompt = approved_prompt(subject_id)
            accepted.require(row["Main image prompt"] == expected_prompt and prompts[subject_id] == expected_prompt, "Draft prompt differs from approved paragraph")
            accepted.require(row["Merchant ID"] == subject["merchant_id"] and row["Product ID"] == subject["product_id"], "Subject belongs to foreign product/merchant")
            accepted.require(row["Intended filename"] == subject["intended_filename"], "Unapproved intended filename")
            accepted.require(row["Generation status"] == "NOT_GENERATED" and row["Visual review status"] == "NOT_REVIEWED" and row["Usage-rights review"] == "NOT_REVIEWED", "False generation/review/rights state")
            for field in ("Generation date", "File location", "Original SHA256", "Actual MIME/dimensions", "Terms URL/access date", "Attribution requirements"):
                accepted.require(row[field] == "NOT SPECIFIED", "Invented asset provenance: " + field)
            accepted.require(row["Prompt status"] == "DRAFT_PENDING_OWNER_REVIEW" and row["Generation readiness"] == "OWNER_PROMPT_REVIEW_REQUIRED", "False new generation readiness")
            accepted.require(row["Variant SKUs"] == "; ".join(subject["skus"]) and row["Variant count"] == str(len(subject["variant_ids"])), "Subject variant coverage differs")
            accepted.require(row["Variant IDs"] == "; ".join(subject["variant_ids"]), "Subject variant IDs differ")
            accepted.require(row["SKU"] == "; ".join(subject["skus"]), "Subject SKU list differs")
            accepted.require(row["Prompt SHA256"] == accepted.sha(expected_prompt.encode()), "New prompt hash differs")
            accepted.same_json(accepted.decode(row["Verified source attributes"]), {"product_id": subject["product_id"], "category": products[subject["product_id"]]["category"], "variant_ids": subject["variant_ids"]}, "Subject source facts differ")
            accepted.require(row["Approved visual attributes"] == products[subject["product_id"]]["description"] and row["Visual design approval"] == "APPROVED_DESIGN_ONLY", "Subject design facts differ")
            accepted.require(bool(row["Unresolved details"]), "New detail review omitted")
    inventory_doc = raw_outputs[OUTPUTS[1]].decode("utf-8")
    for row in inv_rows:
        accepted.require(all(row[key] in inventory_doc for key in ("SKU", "IMAGE_SUBJECT_ID", "Intended filename")), "Markdown inventory omits a mapping")
    handoff = raw_outputs[OUTPUTS[4]].decode("utf-8")
    accepted.require("CHATGPT_PRODUCT_IMAGE_INVENTORY.csv" in handoff and "CHATGPT_PRODUCT_IMAGE_PROMPTS.md" in handoff, "Handoff omits catalogue inputs")
    accepted.require("retail_catalogue_18.json" in handoff and "not upload" in handoff.lower(), "Handoff must prohibit complete fixture upload")
    for customer in tables["customers"]:
        accepted.require(all(customer["email"].encode() not in raw for raw in raw_outputs.values()), "Private fixture records leaked into catalogue packet")
    export = accepted.decode(raw_outputs[OUTPUTS[6]])
    accepted.require(set(export) == {"schema_version", "scope", "inputs", "code", "outputs", "counts", "progress_baseline_sha256", "generation_authorized"}, "Export manifest schema differs")
    accepted.same_json(export["counts"], {"merchants": 2, "products": 18, "variants": 26, "image_subjects": 18, "new_image_subjects": 10}, "Export count evidence differs")
    accepted.require(type(export["schema_version"]) is int and export["schema_version"] == 1, "Export schema version differs")
    accepted.require(export["scope"] == "CAT-G3 staged exports; owner review pending" and export["generation_authorized"] is False, "Export scope exceeds authorization")
    accepted.require(export["progress_baseline_sha256"] == accepted.sha((ROOT / accepted.IMAGE_MANIFEST).read_bytes()), "Progress baseline hash differs")
    accepted.same_json(export["outputs"], {name: accepted.sha(raw_outputs[name]) for name in OUTPUTS[:-1]}, "Staged output hashes differ")
    accepted.same_json(export["code"], {name: accepted.sha((ROOT / name).read_bytes()) for name in (EXPORTER, "qa/verify_catalogue_18_image_exports.py")}, "Staged code hashes differ")
    expected_inputs = {*accepted.INPUTS, *accepted.OUTPUTS, "docs/engineering/CATALOGUE_G3_EXPORTER_CHANGE_PLAN.md", "data/generate_catalogue_expansion.py", "qa/verify_catalogue_expansion.py"}
    accepted.same_json(export["inputs"], {name: accepted.sha((ROOT / name).read_bytes()) for name in expected_inputs}, "Accepted input hashes differ")
    return {"inventory": inv_rows, "subjects": manifest_rows, "mapping": map_rows, "export": export}


def read_outputs(root):
    return {name: (root / name).read_bytes() for name in OUTPUTS}


def output_state(root):
    return {name: {"sha256": accepted.sha((root / name).read_bytes()), "mtime_ns": (root / name).stat().st_mtime_ns} for name in OUTPUTS}


def legacy_regression(exporter):
    source = (ROOT / accepted.BASELINE).read_bytes()
    built = exporter.build_exports(accepted.decode(source), accepted.sha(source))
    with zipfile.ZipFile(ROOT / "data/exports/archive/2026-11-10-before-visual-approval.zip") as archive:
        accepted.require(set(built) == set(archive.namelist()), "Legacy output filenames changed")
        accepted.require(all(value.encode("utf-8") == archive.read(name) for name, value in built.items()), "Legacy five-file output bytes changed")
    before = ast.parse(ORIGINAL_EXPORTER.read_text(encoding="utf-8"))
    after = ast.parse((ROOT / EXPORTER).read_text(encoding="utf-8"))
    for name in ("build_exports", "csv_text", "markdown_table", "main"):
        original = next(node for node in before.body if isinstance(node, ast.FunctionDef) and node.name == name)
        current = next(node for node in after.body if isinstance(node, ast.FunctionDef) and node.name == name)
        accepted.require(ast.dump(original) == ast.dump(current), "Unrelated legacy function edit: " + name)
    isolated_code = (
        "import importlib.util,json,hashlib,zipfile; from pathlib import Path; r=Path(" + repr(str(ROOT)) + "); "
        "s=importlib.util.spec_from_file_location('isolated_legacy',r/'data/export_product_images.py'); "
        "m=importlib.util.module_from_spec(s); s.loader.exec_module(m); b=(r/'data/synthetic/retail_seed.json').read_bytes(); "
        "o=m.build_exports(json.loads(b),hashlib.sha256(b).hexdigest()); "
        "z=zipfile.ZipFile(r/'data/exports/archive/2026-11-10-before-visual-approval.zip'); "
        "assert set(o)==set(z.namelist()); assert all(v.encode('utf-8')==z.read(k) for k,v in o.items()); "
        "print('Isolated legacy import and five-file regression: PASS')"
    )
    command = [sys.executable, "-B", "-I", "-c", isolated_code]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True)
    accepted.require(result.stdout.strip() == "Isolated legacy import and five-file regression: PASS", "Isolated legacy regression did not complete")
    return {"status": "PASS", "archived_files_byte_identical": 5, "legacy_function_asts_unchanged": 4,
            "isolated_legacy_command": command, "isolated_exit_code": result.returncode, "isolated_stdout": result.stdout.strip()}


def checked_evidence_path(path):
    absolute = path.absolute()
    accepted.require(absolute.is_relative_to(SCRATCH) and ".." not in absolute.parts, "Evidence path outside G3 scratch")
    for part in (absolute, *absolute.parents):
        accepted.require(not part.is_symlink() and not part.is_junction(), "Redirected G3 evidence path")
        if part != absolute and part.exists():
            accepted.require(part.is_dir(), "Evidence parent is not a directory")
    return absolute.resolve()


def ensure_evidence(path, raw):
    path = checked_evidence_path(path)
    if path.exists():
        accepted.require(path.is_file() and path.read_bytes() == raw, "Existing evidence differs: " + str(path))
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        checked_evidence_path(path)
        with path.open("xb") as stream:
            stream.write(raw)


def checked_root(value):
    path = Path(value).absolute().resolve()
    if path in {ROOT, *(SCRATCH / name for name in ("repro-a", "repro-b", "negative-cases", "refusal"))}:
        return path
    registry = SCRATCH / "recovery_roots.json"
    if path.parent == SCRATCH and path.name.startswith("recovery-") and registry.is_file():
        accepted.require(path.relative_to(ROOT).as_posix() in accepted.decode(registry.read_bytes())["output_roots"], "Unregistered G3 recovery root")
        return path
    raise AssertionError("Root outside G3 allowlist")


def repeat_exporter(root):
    before = output_state(root)
    command = [sys.executable, "-B", EXPORTER, "--catalogue-18", "--output-root", str(root)]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True)
    accepted.require("UNCHANGED" in result.stdout, "Identical export did not report UNCHANGED")
    accepted.same_json(output_state(root), before, "Identical export changed bytes or mtimes")
    return {"command": command, "exit_code": result.returncode, "stdout": result.stdout.strip(), "bytes_and_mtimes_unchanged": True}


def csv_bytes(fields, rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def rehash_packet(raw):
    manifest = accepted.decode(raw[OUTPUTS[6]])
    manifest["outputs"] = {name: accepted.sha(raw[name]) for name in OUTPUTS[:-1]}
    raw[OUTPUTS[6]] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    return raw


def exercise_validation(exporter, raw):
    check_packet(raw)
    fixture, mapping, preparation, _, progress = accepted_inputs()
    baseline = accepted.decode((ROOT / accepted.BASELINE).read_bytes())
    passed = []
    fixture_cases = (
        ("product foreign merchant", lambda value: value["tables"]["products"][-1].__setitem__("merchant_id", value["tables"]["merchants"][0]["id"])),
        ("variant foreign product", lambda value: value["tables"]["product_variants"][-1].__setitem__("product_id", value["tables"]["products"][0]["id"])),
        ("variant foreign merchant", lambda value: value["tables"]["product_variants"][-1].__setitem__("merchant_id", value["tables"]["merchants"][0]["id"])),
        ("inventory foreign merchant", lambda value: value["tables"]["inventory"][-1].__setitem__("merchant_id", value["tables"]["merchants"][0]["id"])),
        ("duplicate variant ID", lambda value: value["tables"]["product_variants"][-1].__setitem__("id", value["tables"]["product_variants"][0]["id"])),
        ("missing EU44", lambda value: value["tables"]["product_variants"].pop(13)),
        ("duplicate SKU", lambda value: value["tables"]["product_variants"][-1].__setitem__("sku", "DEMO-0-0")),
        ("unapproved price", lambda value: value["tables"]["product_variants"][-1].__setitem__("catalogue_price_cents", 4601)),
        ("Boolean stock", lambda value: value["tables"]["inventory"][-1].__setitem__("on_hand", True)),
        ("changed original record", lambda value: value["tables"]["products"][0].__setitem__("name", "changed")),
    )
    for label, mutate in fixture_cases:
        bad = copy.deepcopy(fixture)
        mutate(bad)
        passed.append(accepted.expect_rejection(lambda: exporter.validate_catalogue(baseline, bad, mapping, progress, preparation), label))
    mapping_cases = (
        ("missing variant link", lambda value: value["variant_mappings"].pop()),
        ("duplicate variant link", lambda value: value["variant_mappings"].append(copy.deepcopy(value["variant_mappings"][-1]))),
        ("cross-product shared subject", lambda value: value["variant_mappings"][-1].__setitem__("subject_id", "CATIMG-J01")),
        ("link foreign merchant", lambda value: value["variant_mappings"][-1].__setitem__("merchant_id", value["variant_mappings"][0]["merchant_id"])),
        ("subject foreign product", lambda value: value["subjects"][-1].__setitem__("product_id", value["subjects"][0]["product_id"])),
        ("subject foreign merchant", lambda value: value["subjects"][-1].__setitem__("merchant_id", value["subjects"][0]["merchant_id"])),
        ("duplicate subject", lambda value: value["subjects"][-1].__setitem__("subject_id", value["subjects"][0]["subject_id"])),
        ("duplicate intended filename", lambda value: value["subjects"][-1].__setitem__("intended_filename", value["subjects"][0]["intended_filename"])),
        ("old subject status reset", lambda value: value["subjects"][0]["preserved_manifest_row"].__setitem__("Generation status", "READY")),
        ("old subject prompt rewritten", lambda value: value["subjects"][0]["preserved_manifest_row"].__setitem__("Main image prompt", "different")),
        ("false new generated state", lambda value: value["subjects"][-1].__setitem__("generation_status", "GENERATED")),
        ("false new visual approval", lambda value: value["subjects"][-1].__setitem__("visual_review_status", "APPROVED")),
        ("false new rights approval", lambda value: value["subjects"][-1].__setitem__("rights_review_status", "APPROVED")),
        ("invented asset file", lambda value: value["subjects"][-1].__setitem__("actual_file", "imaginary.png")),
        ("missing grouped size", lambda value: value["subjects"][-1]["variant_ids"].pop()),
        ("wrong grouped SKU", lambda value: value["subjects"][-1]["skus"].__setitem__(0, "DEMO-0-0")),
        ("wrong mapping provenance", lambda value: value.__setitem__("baseline_sha256", "0" * 64)),
    )
    for label, mutate in mapping_cases:
        bad = copy.deepcopy(mapping)
        mutate(bad)
        passed.append(accepted.expect_rejection(lambda: exporter.validate_catalogue(baseline, fixture, bad, progress, preparation), label))
    for field, replacement in (("Generation status", "READY"), ("Main image prompt", "changed"), ("Merchant ID", "wrong-merchant")):
        bad = copy.deepcopy(progress)
        bad[0][field] = replacement
        passed.append(accepted.expect_rejection(lambda: exporter.validate_catalogue(baseline, fixture, mapping, bad, preparation), "changed live progress: " + field))
    for field in ("counts", "outputs", "code"):
        bad = copy.deepcopy(preparation)
        first_key = next(iter(bad[field]))
        bad[field][first_key] = False
        passed.append(accepted.expect_rejection(lambda: exporter.validate_catalogue(baseline, fixture, mapping, progress, bad), "accepted preparation: " + field))
    inputs = exporter.load_catalogue_inputs()
    for name in inputs:
        bad = dict(inputs)
        bad[name] += b"\nCHANGED QA INPUT"
        passed.append(accepted.expect_rejection(lambda: exporter.build_catalogue_exports(bad), "pinned input: " + name))
    missing = dict(inputs)
    missing.pop(next(iter(missing)))
    passed.append(accepted.expect_rejection(lambda: exporter.build_catalogue_exports(missing), "missing accepted input"))
    extra = dict(inputs)
    extra["unexpected/source.json"] = b"{}"
    passed.append(accepted.expect_rejection(lambda: exporter.build_catalogue_exports(extra), "unexpected accepted input"))

    csv_cases = (
        ("inventory wrong SKU", OUTPUTS[0], lambda rows: rows[-1].__setitem__("SKU", "DEMO-0-0")),
        ("inventory foreign merchant", OUTPUTS[0], lambda rows: rows[-1].__setitem__("Merchant ID", rows[0]["Merchant ID"])),
        ("inventory wrong stock", OUTPUTS[0], lambda rows: rows[-1].__setitem__("On hand", "999")),
        ("inventory false readiness", OUTPUTS[0], lambda rows: rows[-1].__setitem__("Generation readiness", "READY")),
        ("inventory invented source fact", OUTPUTS[0], lambda rows: rows[-1].__setitem__("Source-record facts", "{}")),
        ("map foreign product", OUTPUTS[5], lambda rows: rows[-1].__setitem__("Product ID", rows[0]["Product ID"])),
        ("map cross-product image", OUTPUTS[5], lambda rows: rows[-1].__setitem__("Image subject ID", "CATIMG-J01")),
        ("map missing variant", OUTPUTS[5], lambda rows: rows.pop()),
        ("old manifest review reset", OUTPUTS[3], lambda rows: rows[0].__setitem__("Visual review status", "APPROVED")),
        ("new manifest false generated", OUTPUTS[3], lambda rows: rows[-1].__setitem__("Generation status", "GENERATED")),
        ("new manifest false rights", OUTPUTS[3], lambda rows: rows[-1].__setitem__("Usage-rights review", "APPROVED")),
        ("new manifest invented actual file", OUTPUTS[3], lambda rows: rows[-1].__setitem__("File location", "invented.png")),
        ("new manifest duplicate filename", OUTPUTS[3], lambda rows: rows[-1].__setitem__("Intended filename", rows[0]["Intended filename"])),
        ("new manifest prompt invention", OUTPUTS[3], lambda rows: rows[-1].__setitem__("Main image prompt", rows[-1]["Main image prompt"] + "Add a real brand logo.\n")),
        ("new manifest missing hoodie size", OUTPUTS[3], lambda rows: rows[-1].__setitem__("Variant IDs", "missing")),
    )
    for label, name, mutate in csv_cases:
        bad = dict(raw)
        fields, rows = parse_csv(bad[name])
        mutate(rows)
        bad[name] = csv_bytes(fields, rows)
        rehash_packet(bad)
        passed.append(accepted.expect_rejection(lambda: check_packet(bad), "independent output: " + label, AssertionError))
    for label, name, suffix in (("unapproved prompt body", OUTPUTS[2], b""), ("private fixture leak", OUTPUTS[4], fixture["tables"]["customers"][0]["email"].encode())):
        bad = dict(raw)
        if suffix:
            bad[name] += suffix
        else:
            bad[name] = bad[name].replace(b"Show one matching pair", b"Show a branded pair", 1)
        rehash_packet(bad)
        passed.append(accepted.expect_rejection(lambda: check_packet(bad), "independent output: " + label, AssertionError))
    for field, replacement in (("generation_authorized", True), ("counts", {}), ("scope", "generation approved")):
        bad = dict(raw)
        data = accepted.decode(bad[OUTPUTS[6]])
        data[field] = replacement
        bad[OUTPUTS[6]] = json.dumps(data).encode()
        passed.append(accepted.expect_rejection(lambda: check_packet(bad), "independent manifest: " + field, AssertionError))
    return passed


def register_refusal_roots(raw):
    suffix = accepted.sha(raw[OUTPUTS[6]])[:12]
    names = ("recovery-late-conflict", "recovery-blocked-parent", "recovery-redirected-root", "recovery-redirected-destination",
             "recovery-partial-" + suffix, "recovery-after-interruption-" + suffix)
    expected = ["qa/runs/catalogue_18/g3/" + name for name in names]
    path = checked_evidence_path(SCRATCH / "recovery_roots.json")
    if path.exists():
        registered = accepted.decode(path.read_bytes())
        accepted.require(set(registered) == {"output_roots"} and type(registered["output_roots"]) is list, "Invalid G3 recovery registry")
        accepted.require(len(registered["output_roots"]) == len(set(registered["output_roots"])), "Duplicate G3 recovery registration")
        for name in registered["output_roots"]:
            child = ROOT / name
            accepted.require(child.parent == SCRATCH and child.name.startswith("recovery-") and ".." not in child.parts, "Invalid G3 recovery scope")
        accepted.require(set(expected).issubset(registered["output_roots"]), "Register exact G3 recovery roots before the refusal suite")
    else:
        ensure_evidence(path, (json.dumps({"output_roots": expected}, indent=2, sort_keys=True) + "\n").encode())
    return {name: SCRATCH / name for name in names}


def verify_junction(link, target):
    checked_evidence_path(link.parent)
    checked_evidence_path(target)
    accepted.require(link.is_junction() and not link.is_symlink() and link.resolve() == target.resolve(), "Prepare the exact registered scratch junction using the recorded native shell setup: " + str(link))


def exercise_refusals(exporter, raw, refusal):
    accepted.require(refusal == SCRATCH / "refusal", "Exact G3 refusal scratch root required")
    roots = register_refusal_roots(raw)
    partial = next(path for name, path in roots.items() if name.startswith("recovery-partial-"))
    recovery = next(path for name, path in roots.items() if name.startswith("recovery-after-interruption-"))
    canary = refusal / OUTPUTS[0]
    ensure_evidence(canary, b"G3 FIRST OUTPUT CONFLICT CANARY; RETAIN\n")
    before = {"sha256": accepted.sha(canary.read_bytes()), "mtime_ns": canary.stat().st_mtime_ns}
    passed = [accepted.expect_rejection(lambda: exporter.write_catalogue_exports(raw, refusal), "first output conflict", FileExistsError, "Conflicting")]
    accepted.same_json({"sha256": accepted.sha(canary.read_bytes()), "mtime_ns": canary.stat().st_mtime_ns}, before, "Conflict canary changed")
    accepted.require(not any((refusal / name).exists() for name in OUTPUTS[1:]), "First conflict wrote another output")
    late = roots["recovery-late-conflict"]
    late_canary = late / OUTPUTS[-1]
    ensure_evidence(late_canary, b"G3 LAST OUTPUT CONFLICT CANARY; RETAIN\n")
    late_before = {"sha256": accepted.sha(late_canary.read_bytes()), "mtime_ns": late_canary.stat().st_mtime_ns}
    passed.append(accepted.expect_rejection(lambda: exporter.write_catalogue_exports(raw, late), "last output conflict before any write", FileExistsError, "Conflicting"))
    accepted.require(not any((late / name).exists() for name in OUTPUTS[:-1]), "Last conflict wrote earlier output")
    accepted.same_json({"sha256": accepted.sha(late_canary.read_bytes()), "mtime_ns": late_canary.stat().st_mtime_ns}, late_before, "Late canary changed")
    blocked = roots["recovery-blocked-parent"]
    parent_canary = blocked / STAGED.rstrip("/")
    ensure_evidence(parent_canary, b"G3 FILE IN PLACE OF EXPORT DIRECTORY; RETAIN\n")
    blocked_before = accepted.sha(parent_canary.read_bytes())
    passed.append(accepted.expect_rejection(lambda: exporter.write_catalogue_exports(raw, blocked), "non-directory parent", ValueError, "not a directory"))
    accepted.require(not any((blocked / name).exists() for name in OUTPUTS), "Blocked parent wrote outputs")
    accepted.require(accepted.sha(parent_canary.read_bytes()) == blocked_before, "Blocked parent canary changed")
    for path in (ROOT / "data", ROOT / "..", SCRATCH / "baseline", SCRATCH / "unapproved"):
        passed.append(accepted.expect_rejection(lambda: exporter.write_catalogue_exports(raw, path), "unapproved output root: " + str(path)))
    recovery_before = {name: {"sha256": accepted.sha((recovery / name).read_bytes()), "mtime_ns": (recovery / name).stat().st_mtime_ns} for name in OUTPUTS if (recovery / name).exists()}
    bad_outputs = dict(raw)
    bad_outputs[accepted.IMAGE_MANIFEST] = b"MUST NOT OVERWRITE"
    passed.append(accepted.expect_rejection(lambda: exporter.write_catalogue_exports(bad_outputs, recovery), "unexpected protected output path"))
    inputs = exporter.load_catalogue_inputs()
    bad_inputs = dict(inputs)
    bad_inputs[accepted.IMAGE_MANIFEST] += b"CHANGED PROGRESS"
    with patch.object(exporter, "load_catalogue_inputs", return_value=bad_inputs):
        passed.append(accepted.expect_rejection(lambda: exporter.write_catalogue_exports(raw, recovery), "changed input at write boundary"))
    accepted.same_json({name: {"sha256": accepted.sha((recovery / name).read_bytes()), "mtime_ns": (recovery / name).stat().st_mtime_ns} for name in OUTPUTS if (recovery / name).exists()}, recovery_before, "Refusal changed existing recovery output")
    root_link = roots["recovery-redirected-root"]
    destination_link = roots["recovery-redirected-destination"] / "data"
    verify_junction(root_link, refusal)
    verify_junction(destination_link, refusal / "data")
    passed.append(accepted.expect_rejection(lambda: exporter.write_catalogue_exports(raw, root_link), "junction root refusal", ValueError, "redirected"))
    passed.append(accepted.expect_rejection(lambda: exporter.write_catalogue_exports(raw, destination_link.parent), "junction destination refusal", ValueError, "redirected"))
    accepted.same_json({"sha256": accepted.sha(canary.read_bytes()), "mtime_ns": canary.stat().st_mtime_ns}, before, "Junction test touched target canary")
    marker = refusal / ("interruption-" + accepted.sha(raw[OUTPUTS[6]])[:12] + ".json")
    retained = partial / OUTPUTS[0]
    if marker.exists():
        accepted.require(accepted.decode(marker.read_bytes())["partial_sha256"] == accepted.sha(raw[OUTPUTS[0]]), "Prior failure evidence belongs to another packet")
        accepted.require(retained.is_file() and retained.read_bytes() == raw[OUTPUTS[0]], "Retained partial file changed")
        accepted.require(not any((partial / name).exists() for name in OUTPUTS[1:]), "Incomplete packet was completed unexpectedly")
        interruption = "RECHECKED RETAINED FAILURE EVIDENCE"
    else:
        accepted.require(not any((partial / name).exists() for name in OUTPUTS), "Unexpected partial evidence; preserve and review")
        original_open = Path.open
        creations = 0

        def fail_second(path, mode="r", *args, **kwargs):
            nonlocal creations
            if mode == "xb" and path.is_relative_to(partial):
                creations += 1
                if creations == 2:
                    raise OSError("G3 controlled second-write interruption")
            return original_open(path, mode, *args, **kwargs)

        with patch.object(Path, "open", fail_second):
            passed.append(accepted.expect_rejection(lambda: exporter.write_catalogue_exports(raw, partial), "controlled second-write interruption", OSError, "G3 controlled"))
        accepted.require(retained.is_file() and retained.read_bytes() == raw[OUTPUTS[0]], "Expected first partial file missing")
        accepted.require(not any((partial / name).exists() for name in OUTPUTS[1:]), "Interruption yielded complete packet")
        ensure_evidence(marker, (json.dumps({"partial_sha256": accepted.sha(retained.read_bytes()), "complete_packet_accepted": False, "cause": "controlled second exclusive creation failure"}, indent=2, sort_keys=True) + "\n").encode())
        interruption = "CONTROLLED FAILURE EXECUTED"
    partial_before = {"sha256": accepted.sha(retained.read_bytes()), "mtime_ns": retained.stat().st_mtime_ns}
    passed.append(accepted.expect_rejection(lambda: exporter.write_catalogue_exports(raw, partial), "incomplete packet retry", FileExistsError, "Incomplete"))
    passed.append(accepted.expect_rejection(lambda: check_packet(read_outputs(partial)), "incomplete packet verification", FileNotFoundError))
    accepted.same_json({"sha256": accepted.sha(retained.read_bytes()), "mtime_ns": retained.stat().st_mtime_ns}, partial_before, "Partial retry altered retained artifact")
    recovery_status = exporter.write_catalogue_exports(raw, recovery)
    check_packet(read_outputs(recovery))
    return {"passed": passed, "interruption": interruption, "recovery_root": recovery.relative_to(ROOT).as_posix(),
            "recovery_status": recovery_status, "canaries_preserved": True, "original_source_restore_needed": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", required=True)
    parser.add_argument("--compare-root")
    parser.add_argument("--exercise-refusals")
    args = parser.parse_args()
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT / "data"))
    exporter = importlib.import_module("export_product_images")
    protected = preserved_files()
    root = checked_root(args.output_root)
    raw = read_outputs(root)
    packet = check_packet(raw)
    result = {"status": "PASS", "protected_files": protected, "counts": packet["export"]["counts"],
              "hashes": {name: accepted.sha(value) for name, value in raw.items()},
              "legacy_regression": legacy_regression(exporter), "validation_rejections": exercise_validation(exporter, raw), "identical_rerun": repeat_exporter(root),
              "limits": "Offline staged exports only; no image generation, asset approval, database or application behavior tested."}
    if args.compare_root:
        other = checked_root(args.compare_root)
        accepted.require(read_outputs(other) == raw, "Staged packets differ byte-for-byte")
        result["reproducibility"] = {"status": "PASS", "files": 7, "other_root": other.relative_to(ROOT).as_posix()}
    if args.exercise_refusals:
        result["refusals"] = exercise_refusals(exporter, raw, checked_root(args.exercise_refusals))
    preserved_files()
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
