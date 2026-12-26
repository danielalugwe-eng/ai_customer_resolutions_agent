"""Verify protected files and list this milestone's reviewable additions."""

import csv
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs/engineering/m1/evidence"
BASELINE = EVIDENCE / "PROTECTED_BASELINE_2026-11-19.json"


def main():
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    failures = []
    protected = {row["path"]: row for row in baseline["files"]}
    for relative, record in protected.items():
        path = ROOT / relative
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != record["sha256"]:
            failures.append(relative)
    for record in baseline["junctions"]:
        path = ROOT / record["path"]
        if not path.is_junction() or os.readlink(path) != record["target"]:
            failures.append(record["path"])
    if failures:
        raise SystemExit("Protected evidence changed: " + ", ".join(failures))
    excluded = {
        ".git",
        ".venv",
        "node_modules",
        ".local",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "dist",
        "test-results",
        "playwright-report",
    }
    inventory_path = EVIDENCE / "FILES_CREATED.csv"
    report_path = EVIDENCE / "FILE_PRESERVATION.json"
    rows = []
    for base, dirs, files in os.walk(ROOT, followlinks=False):
        dirs[:] = [
            name for name in dirs if name not in excluded and not (Path(base) / name).is_junction()
        ]
        for name in files:
            path = Path(base) / name
            relative = path.relative_to(ROOT).as_posix()
            if (
                relative in protected
                or path in (inventory_path, report_path)
                or path.suffix == ".pyc"
            ):
                continue
            rows.append(
                {
                    "path": relative,
                    "bytes": path.stat().st_size,
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "change": "created",
                }
            )
    for evidence_path in (inventory_path, report_path):
        rows.append(
            {
                "path": evidence_path.relative_to(ROOT).as_posix(),
                "bytes": "",
                "sha256": "SELF_REFERENCING_METADATA_HASH_OMITTED",
                "change": "created",
            }
        )
    rows.sort(key=lambda row: row["path"])
    with inventory_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["path", "bytes", "sha256", "change"])
        writer.writeheader()
        writer.writerows(rows)
    report = {
        "protected_files_unchanged": len(protected),
        "protected_junctions_unchanged": len(baseline["junctions"]),
        "preexisting_files_modified": [],
        "new_reviewable_files": len(rows),
        "inventory": inventory_path.relative_to(ROOT).as_posix(),
        "self_excluded_evidence_files": [
            inventory_path.relative_to(ROOT).as_posix(),
            report_path.relative_to(ROOT).as_posix(),
        ],
        "excluded_runtime_or_generated_directories": sorted(excluded),
        "note": "CSV and receipt paths are included; their self-referencing hashes/byte counts are explicitly omitted. Private credentials, installed dependencies, build/test caches are not reviewable source additions.",
    }
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
