"""Read-only validation of CAT-G4 identity, image integrity and preserved evidence."""
import argparse
import csv
from datetime import datetime
import hashlib
import json
from pathlib import Path

from import_chatgpt_images import inspect_image

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "data/exports/catalogue_18_cat_g4/CAT_G4_EXECUTABLE_PROMPTS.json"
MANIFEST = ROOT / "data/manifests/CAT_G4_ASSET_MANIFEST_2026-11-15.json"
BASELINE = ROOT / "qa/evidence/CAT_G4_BASELINE_2026-11-15.json"
OUTPUT = ROOT / "data/product_images/catalogue_18"
DIRECTIVE = ROOT / "collaboration/handoffs/incoming/OWNER_CAT_G4_EXECUTION_DIRECTIVE_2026-11-15.md"
DIRECTIVE_SHA256 = "10ac5329cc62decf41b96adea5dde4d4115f58cb457ba32c1b07bdc7b9b5e9be"


def validate_preserved_files():
    baseline = json.loads(BASELINE.read_bytes())
    if len(baseline["files"]) != 285 or len(baseline["junctions"]) != 4:
        raise ValueError("Protected baseline must contain 285 files and four junctions")
    for name, expected in baseline["files"].items():
        path = ROOT / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError("Protected file changed or missing: " + name)
    for name, target in baseline["junctions"].items():
        path = ROOT / name
        if not path.is_junction() or path.resolve() != Path(target):
            raise ValueError("Protected junction changed: " + name)
    return {"protected_files": 285, "protected_junctions": 4}


def _validate_assets(plan, manifest):
    if (type(plan["schema_version"]) is not int or plan["schema_version"] != 1
            or type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1):
        raise ValueError("Unsupported CAT-G4 schema version")
    if (plan["owner_directive_path"] != DIRECTIVE.relative_to(ROOT).as_posix()
            or manifest["owner_authorization"] != plan["owner_directive_path"]
            or plan["owner_authorization_date"] != "2026-11-15"
            or plan["owner_directive_sha256"] != DIRECTIVE_SHA256
            or manifest["owner_authorization_sha256"] != DIRECTIVE_SHA256
            or hashlib.sha256(DIRECTIVE.read_bytes()).hexdigest() != DIRECTIVE_SHA256):
        raise ValueError("Owner authorization path/date/hash differs from the received directive")
    if (manifest["prompt_plan"] != PLAN.relative_to(ROOT).as_posix()
            or manifest["protected_baseline"] != BASELINE.relative_to(ROOT).as_posix()):
        raise ValueError("Manifest prompt-plan/protected-baseline reference differs")
    if plan["output_directory"] != OUTPUT.relative_to(ROOT).as_posix():
        raise ValueError("Prompt plan output directory differs")
    if manifest["output_directory"] != plan["output_directory"]:
        raise ValueError("Asset manifest output directory differs")
    if plan["max_attempts_per_product"] != 3:
        raise ValueError("Approved attempt limit must remain three")
    with (ROOT / "data/exports/catalogue_18/PRODUCT_VARIANT_IMAGE_MAP.csv").open(
        encoding="utf-8", newline=""
    ) as stream:
        accepted = [row for row in csv.DictReader(stream)
                    if row["Image subject ID"].startswith("CATIMG-")]
    expected_subjects = {row["Image subject ID"] for row in accepted}
    if len(accepted) != 18 or len(expected_subjects) != 10:
        raise ValueError("Accepted mapping must contain ten subjects and eighteen variants")
    if len({row["Intended filename"] for row in accepted}) != 10:
        raise ValueError("Accepted subject filenames are not unique")
    subjects = plan["subjects"]
    assets = manifest["assets"]
    if not isinstance(subjects, list) or not isinstance(assets, list):
        raise ValueError("Subjects and assets must be JSON arrays")
    if (len(subjects) != 10 or len(assets) != 10
            or {s["subject_id"] for s in subjects} != expected_subjects
            or {a["subject_id"] for a in assets} != expected_subjects):
        raise ValueError("Plan and manifest must each contain exactly the ten accepted subjects")
    previous = json.loads((ROOT / "data/manifests/chatgpt_image_import.json").read_bytes())
    old_raw = {a["sha256"] for a in previous["assets"]}
    old_pixels = {a["decoded_rgba_sha256"] for a in previous["assets"]}
    by_subject = {s["subject_id"]: s for s in subjects}
    raw_hashes = set()
    pixel_hashes = set()
    filenames = set()
    outcomes = {"PENDING": 0, "GENERATED": 0, "FAILED": 0}
    image_fields = (
        "actual_saved_filename", "relative_path", "absolute_path", "format", "mime_type",
        "width", "height", "sha256", "decoded_rgba_sha256", "byte_size",
    )
    for asset in assets:
        sid = asset["subject_id"]
        subject = by_subject[sid]
        rows = [row for row in accepted if row["Image subject ID"] == sid]
        identity = {(row["Merchant ID"], row["Product ID"], row["Intended filename"])
                    for row in rows}
        if len(identity) != 1:
            raise ValueError("Accepted subject has conflicting ownership: " + sid)
        for record in (subject, asset):
            if (record["merchant_id"], record["product_id"], record["intended_filename"]) not in identity:
                raise ValueError("Accepted merchant/product/filename differs: " + sid)
        for field in ("merchant_name", "product_name", "category"):
            if asset[field] != subject[field]:
                raise ValueError("Descriptive identity differs for " + sid + ": " + field)
        expected_variants = {(row["Variant ID"], row["SKU"]) for row in rows}
        mappings = subject["variant_mappings"]
        if not isinstance(mappings, list) or len(mappings) != len(rows):
            raise ValueError("Plan variant mapping count differs: " + sid)
        actual_plan = set()
        for variant in mappings:
            if (variant["subject_id"] != sid or variant["product_id"] != subject["product_id"]
                    or variant["merchant_id"] != subject["merchant_id"]):
                raise ValueError("Plan variant ownership differs: " + sid)
            actual_plan.add((variant["variant_id"], variant["sku"]))
        if actual_plan != expected_variants:
            raise ValueError("Plan variant identities differ: " + sid)
        if not isinstance(asset["variant_ids"], list) or not isinstance(asset["variant_skus"], list):
            raise ValueError("Asset variant IDs and SKUs must be arrays: " + sid)
        if (len(asset["variant_ids"]) != len(rows) or len(asset["variant_skus"]) != len(rows)
                or set(zip(asset["variant_ids"], asset["variant_skus"])) != expected_variants):
            raise ValueError("Asset variant/SKU pairings differ: " + sid)
        if (not isinstance(asset["prompt"], str) or not asset["prompt"]
                or not isinstance(asset["prompt_version"], str) or not asset["prompt_version"]
                or asset["prompt"] != subject["prompt"]
                or asset["prompt_version"] != subject["prompt_version"]
                or asset["prompt_sha256"] != hashlib.sha256(subject["prompt"].encode("utf-8")).hexdigest()):
            raise ValueError("Executable prompt/version/hash differs: " + sid)
        if (asset["human_visual_approval"] != "NOT_REVIEWED"
                or asset["usage_rights_review"] != "NOT_REVIEWED"):
            raise ValueError("Human visual and rights approval must remain NOT_REVIEWED: " + sid)
        count = asset["attempt_count"]
        attempts = asset["attempts"]
        if (type(count) is not int or not 0 <= count <= 3
                or not isinstance(attempts, list) or len(attempts) != count):
            raise ValueError("Attempt count/history differs: " + sid)
        for number, attempt in enumerate(attempts, 1):
            if (attempt["subject_id"] != sid or type(attempt["attempt"]) is not int
                    or attempt["attempt"] != number):
                raise ValueError("Attempt sequence/subject differs: " + sid)
        outcome = asset["generation_outcome"]
        if outcome not in outcomes:
            raise ValueError("Unknown generation outcome: " + sid)
        outcomes[outcome] += 1
        if outcome != "GENERATED":
            if any(asset[field] is not None for field in image_fields):
                raise ValueError("Ungenerated subject asserts actual image metadata: " + sid)
            continue
        if count == 0 or not any(a["prompt"] == asset["prompt"] for a in attempts):
            raise ValueError("Generated image lacks its executed prompt attempt: " + sid)
        if not isinstance(asset["backend"], str) or not asset["backend"] or not isinstance(asset["model"], str) or not asset["model"]:
            raise ValueError("Generated image lacks backend/model provenance: " + sid)
        started = datetime.strptime(asset["generation_started_utc"], "%Y-%m-%d %H:%M:%S UTC")
        finished = datetime.strptime(asset["generation_completed_utc"], "%Y-%m-%d %H:%M:%S UTC")
        if finished < started:
            raise ValueError("Generation timestamps are reversed: " + sid)
        filename = asset["actual_saved_filename"]
        if (not isinstance(filename, str) or Path(filename).name != filename
                or Path(filename).suffix.lower() != ".png" or filename.casefold() in filenames):
            raise ValueError("Actual filename must be a unique PNG basename: " + sid)
        intended = Path(subject["intended_filename"])
        if filename != intended.name and not Path(filename).stem.startswith(intended.stem + "-"):
            raise ValueError("Actual filename belongs to another subject: " + sid)
        filenames.add(filename.casefold())
        relative = OUTPUT.relative_to(ROOT) / filename
        path = ROOT / relative
        if (asset["relative_path"] != relative.as_posix()
                or not Path(asset["absolute_path"]).is_absolute()
                or Path(asset["absolute_path"]) != path
                or path.resolve().parent != OUTPUT
                or OUTPUT.resolve() != OUTPUT
                or path.is_symlink() or path.is_junction()):
            raise ValueError("Actual path is noncanonical or outside the output folder: " + sid)
        actual = inspect_image(path)
        if (not actual["valid"] or actual["format"] != "PNG"
                or actual["width"] != actual["height"] or actual["width"] < 1024):
            raise ValueError("Image is not a fully readable square PNG of at least 1024 pixels: " + sid)
        for field in ("format", "width", "height", "sha256", "decoded_rgba_sha256"):
            if asset[field] != actual[field]:
                raise ValueError("Actual image metadata differs for " + sid + ": " + field)
        if asset["mime_type"] != "image/png" or asset["byte_size"] != actual["bytes"]:
            raise ValueError("Actual image MIME/byte count differs: " + sid)
        if (actual["sha256"] in raw_hashes or actual["decoded_rgba_sha256"] in pixel_hashes
                or actual["sha256"] in old_raw or actual["decoded_rgba_sha256"] in old_pixels):
            raise ValueError("Image content is reused by another product subject: " + sid)
        raw_hashes.add(actual["sha256"])
        pixel_hashes.add(actual["decoded_rgba_sha256"])
    return {
        "status": "PASS", "subjects": 10, "variant_mappings": 18,
        "generated": outcomes["GENERATED"], "pending": outcomes["PENDING"],
        "failed": outcomes["FAILED"], "complete": outcomes["GENERATED"] == 10,
        "human_visual_approval": "NOT_REVIEWED", "usage_rights_review": "NOT_REVIEWED",
    }


def validate_assets(plan, manifest):
    """Check parsed records against accepted relationships and actual image bytes."""
    try:
        return _validate_assets(plan, manifest)
    except (OSError, KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Invalid CAT-G4 records or referenced files: " + str(exc)) from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args()
    try:
        protected = validate_preserved_files()
        result = validate_assets(json.loads(PLAN.read_bytes()), json.loads(MANIFEST.read_bytes()))
        if args.require_complete and not result["complete"]:
            raise ValueError("CAT-G4 generation is incomplete")
        print(json.dumps({**result, **protected}, indent=2))
        return 0
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc)}, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

