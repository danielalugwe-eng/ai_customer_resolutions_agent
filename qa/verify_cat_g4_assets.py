"""Independent read-only checks for the November 15 CAT-G4 asset run."""
import copy
import csv
from datetime import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "data"))

from import_chatgpt_images import inspect_image
import validate_cat_g4_assets as engineer
import verify_catalogue_18_image_exports as accepted


class CatG4AssetTests(unittest.TestCase):
    rejected_cases = []

    @classmethod
    def setUpClass(cls):
        cls.plan = json.loads((ROOT / "data/exports/catalogue_18_cat_g4/CAT_G4_EXECUTABLE_PROMPTS.json").read_bytes())
        cls.manifest = json.loads((ROOT / "data/manifests/CAT_G4_ASSET_MANIFEST_2026-11-15.json").read_bytes())
        cls.baseline = json.loads((ROOT / "qa/evidence/CAT_G4_BASELINE_2026-11-15.json").read_bytes())
        fixture, mapping, _, _, _ = accepted.accepted_inputs()
        cls.products = {p["id"]: p for p in fixture["tables"]["products"]}
        cls.subjects = {s["subject_id"]: s for s in mapping["subjects"]
                        if s["subject_id"].startswith("CATIMG-")}
        cls.links = [v for v in mapping["variant_mappings"]
                     if v["subject_id"].startswith("CATIMG-")]

    def test_accepted_relationships(self):
        assets = self.manifest["assets"]
        self.assertEqual(len(assets), 10)
        self.assertEqual(len({a["subject_id"] for a in assets}), 10)
        self.assertEqual({a["subject_id"] for a in assets}, set(self.subjects))
        self.assertEqual(len({a["product_id"] for a in assets}), 10)
        self.assertEqual(len({a["intended_filename"].casefold() for a in assets}), 10)
        actual_links = set()
        for asset in assets:
            source = self.subjects[asset["subject_id"]]
            product = self.products[source["product_id"]]
            for field, value in (("product_id", product["id"]), ("merchant_id", product["merchant_id"]),
                                 ("product_name", product["name"]), ("category", product["category"]),
                                 ("intended_filename", source["intended_filename"])):
                self.assertEqual(asset[field], value)
            self.assertEqual(len(asset["variant_ids"]), len(source["variant_ids"]))
            for variant_id, sku in zip(asset["variant_ids"], asset["variant_skus"], strict=True):
                actual_links.add((asset["merchant_id"], asset["product_id"], variant_id, sku, asset["subject_id"]))
        expected_links = {(v["merchant_id"], v["product_id"], v["variant_id"], v["sku"], v["subject_id"])
                          for v in self.links}
        self.assertEqual(len(actual_links), 18)
        self.assertEqual(actual_links, expected_links)
        self.assertEqual(len(self.subjects["CATIMG-J01"]["variant_ids"]), 6)
        self.assertEqual(len(self.subjects["CATIMG-H05"]["variant_ids"]), 4)

    def test_actual_images_and_attempt_provenance(self):
        raw_hashes = set()
        pixel_hashes = set()
        expected_files = set()
        attempt_count = 0
        for asset in self.manifest["assets"]:
            self.assertEqual(asset["generation_outcome"], "GENERATED")
            path = ROOT / asset["relative_path"]
            self.assertEqual(path, Path(asset["absolute_path"]))
            self.assertEqual(path.name, asset["intended_filename"])
            self.assertEqual(path.parent, ROOT / "data/product_images/catalogue_18")
            image = inspect_image(path)
            self.assertTrue(image["valid"], image)
            self.assertEqual(image["format"], "PNG")
            self.assertEqual(asset["mime_type"], "image/png")
            self.assertEqual(image["width"], image["height"])
            self.assertGreaterEqual(image["width"], 1024)
            for key in ("sha256", "decoded_rgba_sha256", "width", "height", "format"):
                self.assertEqual(asset[key], image[key])
            self.assertEqual(asset["byte_size"], image["bytes"])
            self.assertNotIn(image["sha256"], raw_hashes)
            self.assertNotIn(image["decoded_rgba_sha256"], pixel_hashes)
            raw_hashes.add(image["sha256"])
            pixel_hashes.add(image["decoded_rgba_sha256"])
            expected_files.add(path.name)
            self.assertEqual(asset["human_visual_approval"], "NOT_REVIEWED")
            self.assertEqual(asset["usage_rights_review"], "NOT_REVIEWED")
            self.assertEqual(asset["attempt_count"], len(asset["attempts"]))
            self.assertEqual(asset["attempt_count"], 2 if asset["subject_id"] in {"CATIMG-J04", "CATIMG-H02"} else 1)
            selected_source_matches = 0
            for number, attempt in enumerate(asset["attempts"], 1):
                self.assertEqual(attempt["attempt"], number)
                self.assertEqual(attempt["subject_id"], asset["subject_id"])
                started = datetime.strptime(attempt["started_utc"], "%Y-%m-%d %H:%M:%S UTC")
                finished = datetime.strptime(attempt["finished_utc"], "%Y-%m-%d %H:%M:%S UTC")
                self.assertGreaterEqual(finished, started)
                source = Path(attempt["source_path"])
                self.assertTrue(source.is_file(), source)
                source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
                if source_hash == asset["sha256"]:
                    selected_source_matches += 1
                    self.assertEqual(attempt["prompt"], asset["prompt"])
            self.assertEqual(selected_source_matches, 1)
            attempt_count += asset["attempt_count"]
        self.assertEqual(attempt_count, 12)
        self.assertEqual({p.name for p in (ROOT / "data/product_images/catalogue_18").glob("*.png")}, expected_files)
        archived = list((ROOT / "data/product_images/catalogue_18/attempts").glob("*.png"))
        self.assertEqual(len(archived), 2)
        for path in archived:
            image = inspect_image(path)
            self.assertTrue(image["valid"], image)
            self.assertNotIn(image["sha256"], raw_hashes)
            self.assertNotIn(image["decoded_rgba_sha256"], pixel_hashes)

    def test_preserved_files_and_junctions(self):
        self.assertEqual(len(self.baseline["files"]), 285)
        self.assertEqual(len(self.baseline["junctions"]), 4)
        for name, digest in self.baseline["files"].items():
            with self.subTest(path=name):
                self.assertEqual(hashlib.sha256((ROOT / name).read_bytes()).hexdigest(), digest)
        for name, target in self.baseline["junctions"].items():
            with self.subTest(junction=name):
                self.assertTrue((ROOT / name).is_junction())
                self.assertEqual((ROOT / name).resolve(), Path(target))

    def test_actual_owner_and_prompt_bindings(self):
        directive = ROOT / "collaboration/handoffs/incoming/OWNER_CAT_G4_EXECUTION_DIRECTIVE_2026-11-15.md"
        expected_hash = "10ac5329cc62decf41b96adea5dde4d4115f58cb457ba32c1b07bdc7b9b5e9be"
        self.assertEqual(hashlib.sha256(directive.read_bytes()).hexdigest(), expected_hash)
        self.assertEqual(self.plan["owner_directive_sha256"], expected_hash)
        self.assertEqual(self.manifest["owner_authorization_sha256"], expected_hash)
        self.assertEqual(self.manifest["generation_status"], "COMPLETE")
        subjects = {s["subject_id"]: s for s in self.plan["subjects"]}
        for asset in self.manifest["assets"]:
            subject = subjects[asset["subject_id"]]
            self.assertEqual(asset["prompt"], subject["prompt"])
            self.assertEqual(asset["prompt_version"], subject["prompt_version"])
            self.assertEqual(asset["prompt_sha256"], hashlib.sha256(asset["prompt"].encode()).hexdigest())
            self.assertEqual(subject["previously_approved_visual_attributes"], self.products[subject["product_id"]]["description"])

    def test_csv_manifest_projection(self):
        with (ROOT / "data/exports/catalogue_18_cat_g4/CAT_G4_ASSET_MANIFEST.csv").open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            rows = list(reader)
            fields = reader.fieldnames
        self.assertEqual(len(fields), len(set(fields)))
        self.assertEqual(set(fields), set(self.manifest["assets"][0]) - {"attempts", "generation_settings"})
        self.assertEqual(len(rows), 10)
        self.assertEqual(len({row["subject_id"] for row in rows}), 10)
        assets = {a["subject_id"]: a for a in self.manifest["assets"]}
        self.assertEqual({row["subject_id"] for row in rows}, set(assets))
        for row in rows:
            for field, actual in row.items():
                value = assets[row["subject_id"]][field]
                if field in ("variant_ids", "variant_skus", "rights_terms_urls"):
                    expected = "; ".join(value)
                else:
                    expected = "" if value is None else str(value)
                self.assertEqual(actual, expected, (row["subject_id"], field))

    def test_engineer_complete_command(self):
        result = subprocess.run([sys.executable, "-B", str(ROOT / "data/validate_cat_g4_assets.py"), "--require-complete"],
                                cwd=ROOT, text=True, capture_output=True, check=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        result = json.loads(result.stdout)
        self.assertEqual((result["generated"], result["variant_mappings"], result["protected_files"], result["protected_junctions"]),
                         (10, 18, 285, 4))
        self.assertTrue(result["complete"])

    def test_corruptions_are_refused(self):
        other_merchant = self.manifest["assets"][-1]["merchant_id"]
        other_product = self.manifest["assets"][1]["product_id"]
        other_variant = self.manifest["assets"][1]["variant_ids"][0]
        missing_name = Path(self.manifest["assets"][0]["intended_filename"]).stem + "-QA-MISSING.png"
        missing = ROOT / "data/product_images/catalogue_18" / missing_name
        self.assertFalse(missing.exists())
        cases = [
            ("cross-merchant asset", lambda p, m: m["assets"][0].update(merchant_id=other_merchant)),
            ("cross-product asset", lambda p, m: m["assets"][0].update(product_id=other_product)),
            ("cross-merchant plan", lambda p, m: p["subjects"][0].update(merchant_id=other_merchant)),
            ("foreign asset variant", lambda p, m: m["assets"][0]["variant_ids"].__setitem__(0, other_variant)),
            ("foreign plan variant", lambda p, m: p["subjects"][0]["variant_mappings"][0].update(variant_id=other_variant)),
            ("swapped SKU pairings", lambda p, m: m["assets"][0].update(variant_skus=list(reversed(m["assets"][0]["variant_skus"])))),
            ("missing asset subject", lambda p, m: m["assets"].pop()),
            ("duplicate asset subject", lambda p, m: m["assets"][1].update(subject_id=m["assets"][0]["subject_id"])),
            ("missing plan subject", lambda p, m: p["subjects"].pop()),
            ("duplicate plan subject", lambda p, m: p["subjects"][1].update(subject_id=p["subjects"][0]["subject_id"])),
            ("foreign intended filename", lambda p, m: m["assets"][0].update(intended_filename=m["assets"][1]["intended_filename"])),
            ("filename collision and product image reuse", lambda p, m: m["assets"][1].update(actual_saved_filename=m["assets"][0]["actual_saved_filename"])),
            ("relative path escape", lambda p, m: m["assets"][0].update(relative_path="../outside.png")),
            ("absolute path escape", lambda p, m: m["assets"][0].update(absolute_path=str(ROOT.parent / "outside.png"))),
            ("nonabsolute path", lambda p, m: m["assets"][0].update(absolute_path=m["assets"][0]["relative_path"])),
            ("missing image", lambda p, m: m["assets"][0].update(actual_saved_filename=missing.name, relative_path=missing.relative_to(ROOT).as_posix(), absolute_path=missing.as_posix())),
            ("forged dimensions", lambda p, m: m["assets"][0].update(width=1024)),
            ("forged raw hash", lambda p, m: m["assets"][0].update(sha256="0" * 64)),
            ("forged decoded pixel hash", lambda p, m: m["assets"][0].update(decoded_rgba_sha256="0" * 64)),
            ("wrong MIME", lambda p, m: m["assets"][0].update(mime_type="image/jpeg")),
            ("wrong format", lambda p, m: m["assets"][0].update(format="JPEG")),
            ("wrong byte size", lambda p, m: m["assets"][0].update(byte_size=1)),
            ("wrong executed prompt", lambda p, m: m["assets"][0].update(prompt="Unapproved changed prompt")),
            ("wrong prompt version", lambda p, m: m["assets"][0].update(prompt_version="unapproved")),
            ("wrong prompt hash", lambda p, m: m["assets"][0].update(prompt_sha256="0" * 64)),
            ("attempt limit exceeded", lambda p, m: m["assets"][0].update(attempt_count=4)),
            ("boolean attempt count", lambda p, m: m["assets"][0].update(attempt_count=True)),
            ("missing attempt history", lambda p, m: m["assets"][0]["attempts"].pop()),
            ("foreign attempt subject", lambda p, m: m["assets"][0]["attempts"][0].update(subject_id="CATIMG-H05")),
            ("wrong attempt sequence", lambda p, m: m["assets"][0]["attempts"][0].update(attempt=0)),
            ("false human approval", lambda p, m: m["assets"][0].update(human_visual_approval="APPROVED")),
            ("false rights approval", lambda p, m: m["assets"][0].update(usage_rights_review="APPROVED")),
            ("owner manifest reference", lambda p, m: m.update(owner_authorization="wrong-owner.md")),
            ("owner manifest hash", lambda p, m: m.update(owner_authorization_sha256="0" * 64)),
            ("owner plan reference", lambda p, m: p.update(owner_directive_path="wrong-owner.md")),
            ("owner plan hash", lambda p, m: p.update(owner_directive_sha256="0" * 64)),
            ("owner authorization date", lambda p, m: p.update(owner_authorization_date="2026-11-14")),
            ("prompt-plan reference", lambda p, m: m.update(prompt_plan="wrong-plan.json")),
            ("baseline reference", lambda p, m: m.update(protected_baseline="wrong-baseline.json")),
            ("wrong output directory", lambda p, m: m.update(output_directory="data/outside")),
            ("unknown generation outcome", lambda p, m: m["assets"][0].update(generation_outcome="APPROVED")),
            ("ungenerated row with image fields", lambda p, m: m["assets"][0].update(generation_outcome="PENDING")),
            ("reversed timestamps", lambda p, m: m["assets"][0].update(generation_completed_utc="2000-01-01 00:00:00 UTC")),
            ("boolean schema version", lambda p, m: m.update(schema_version=True)),
        ]
        for label, mutate in cases:
            with self.subTest(corruption=label):
                plan, manifest = copy.deepcopy(self.plan), copy.deepcopy(self.manifest)
                mutate(plan, manifest)
                with self.assertRaises(ValueError) as rejected:
                    engineer.validate_assets(plan, manifest)
                if label == "missing image":
                    self.assertIsInstance(rejected.exception.__cause__, FileNotFoundError)
                self.rejected_cases.append(label)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(CatG4AssetTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(json.dumps({"status": "PASS" if result.wasSuccessful() else "FAIL",
                      "tests_run": result.testsRun,
                      "corruption_cases_rejected": len(CatG4AssetTests.rejected_cases),
                      "corruption_cases": CatG4AssetTests.rejected_cases,
                      "writes_performed": 0}, indent=2))
    raise SystemExit(0 if result.wasSuccessful() else 1)
