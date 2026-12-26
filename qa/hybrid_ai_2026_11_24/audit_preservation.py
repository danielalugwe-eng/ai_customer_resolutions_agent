import argparse
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ALLOWED = {
    "backend/retail/agents.py",
    "backend/retail/app.py",
    "backend/retail/errors.py",
    "backend/retail/settings.py",
    "backend/retail/support.py",
    "frontend/src/pages/Support.tsx",
    "frontend/src/test/support.test.tsx",
    "frontend/src/types.ts",
    "qa/hybrid_ai_2026_11_24/capture_baseline.py",
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=["FINAL", "RELEASE"], default="FINAL")
    args = parser.parse_args()
    baseline = json.loads(
        (
            ROOT / "docs/engineering/hybrid_ai_2026_11_24/evidence/START_BASELINE.json"
        ).read_text(encoding="utf-8")
    )
    changed = []
    missing = []
    for row in baseline["files"]:
        path = ROOT / row["path"]
        if not path.is_file():
            missing.append(row["path"])
        elif hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
            changed.append(row["path"])
    assert not missing and set(changed) == ALLOWED
    for row in baseline["junctions"]:
        path = ROOT / row["path"]
        assert (path.is_junction() or path.is_symlink()) and os.readlink(path) == row[
            "target"
        ]
    books = []
    for row in json.loads(
        (ROOT / "docs/research/evidence/local-books.json").read_text(encoding="utf-8")
    ):
        path = ROOT / row["path"]
        assert path.stat().st_size == row["bytes"]
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        assert actual == row["sha256"]
        books.append({"path": row["path"], "sha256": actual})
    assert len(books) == 4
    before_migrations = {
        row["path"]
        for row in baseline["files"]
        if row["path"].startswith("backend/migrations/")
    }
    after_migrations = {
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "backend/migrations").rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }
    assert before_migrations == after_migrations
    before_eval = {
        row["path"]
        for row in baseline["files"]
        if row["path"].startswith("evaluation/")
    }
    after_eval = {
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "evaluation").rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }
    assert before_eval == after_eval
    overlay = json.loads(
        (ROOT / "data/manifests/STOREFRONT_IMAGE_REVIEW_2026-11-22.json").read_text(
            encoding="utf-8"
        )
    )
    assert len(overlay["subjects"]) == 18
    assert sum(row["eligible_for_serving"] for row in overlay["subjects"]) == 10
    assert sum(len(row["variant_ids"]) for row in overlay["subjects"]) == 26
    protected = [
        row["path"]
        for row in baseline["files"]
        if row["path"].startswith(
            ("data/", "docs/", "learning/", "collaboration/", "evaluation/", "qa/")
        )
        and row["path"] not in ALLOWED
    ]
    code = sorted(ALLOWED - {"qa/hybrid_ai_2026_11_24/capture_baseline.py"}) + [
        "backend/retail/model_providers.py",
        "backend/tests/test_model_providers.py",
    ]
    report = {
        "status": "PASS",
        "baseline_files": len(baseline["files"]),
        "unchanged_files": len(baseline["files"]) - len(changed),
        "modified_baseline_files": sorted(changed),
        "missing_files": missing,
        "preserved_junctions": baseline["junctions"],
        "protected_baseline_files": len(protected),
        "book_comparisons": books,
        "migrations_unchanged_no_new_files": True,
        "evaluation_tree_unchanged_no_runner_or_scenarios": True,
        "historical_images_datasets_courses_decisions_evidence_unchanged": True,
        "image_subjects": 18,
        "eligible_images": 10,
        "blocked_images": 8,
        "tested_application_and_author_test_sha256": {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in code
        },
        "scope": "All baseline reviewable bytes and four separately pinned books; private DB/config/vendor/cache/build excluded and assessed separately",
    }
    target = (
        ROOT / f"qa/hybrid_ai_2026_11_24/evidence/PRESERVATION_STATE_{args.stage}.json"
    )
    with target.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    print(
        json.dumps(
            {
                "status": "PASS",
                "baseline_files": report["baseline_files"],
                "unchanged": report["unchanged_files"],
                "modified": len(changed),
                "books": len(books),
                "junctions": len(baseline["junctions"]),
            }
        )
    )


if __name__ == "__main__":
    main()
