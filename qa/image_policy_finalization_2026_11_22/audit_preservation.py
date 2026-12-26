"""Compare the frozen start snapshot; never traverse junctions or private files."""

import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = Path(__file__).resolve().parent / "evidence"
POLICIES = {
    "docs/policies/JUNIPER_POLICY_V1_0_PENDING_OWNER_APPROVAL_2026-11-22.md": "4246db4c8ab1b5bce30f0c2a66bba85cad21e532acc52da337aafb2c1ff6bd8d",
    "docs/policies/HARBOR_POLICY_V1_0_PENDING_OWNER_APPROVAL_2026-11-22.md": "cb80a46b45b4e8211dc0e678efd44ab7d688c98e0fb9e205c335733fb87002de",
    "docs/policies/COMMERCIAL_POLICY_APPROVAL_PACKAGE_2026-11-22.md": "3d8112aeb65e8d0b5fad11cef657ebf384a0c80ff81543d938af1441f04bff8a",
}


def main() -> None:
    baseline = json.loads(
        (
            ROOT
            / "docs/engineering/image_policy_finalization_2026_11_22/evidence/START_BASELINE.json"
        ).read_text(encoding="utf-8")
    )
    changed = []
    missing = []
    unchanged = []
    for row in baseline["files"]:
        path = ROOT / row["path"]
        if not path.is_file():
            missing.append(row["path"])
        elif hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
            changed.append(row["path"])
        else:
            unchanged.append(row["path"])
    links = []
    for row in baseline["junctions"]:
        path = ROOT / row["path"]
        assert (path.is_junction() or path.is_symlink()) and os.readlink(path) == row["target"]
        links.append(row["path"])
    assert missing == []
    protected = [
        row["path"]
        for row in baseline["files"]
        if row["path"].startswith(
            ("data/", "qa/", "collaboration/", "docs/product/", "docs/policies/", "docs/research/")
        )
        or row["path"] in {"AGENTS.md", "PROJECT_MASTER.md"}
    ]
    allowed_old_changes = {
        "qa/milestone_1/test_independent_api.py",
        "qa/image_policy_finalization_2026_11_22/capture_baseline.py",
    }
    assert not (set(changed) & set(protected)) - allowed_old_changes
    for name, expected in POLICIES.items():
        path = ROOT / name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected
        content = path.read_text(encoding="utf-8")
        assert "PENDING OWNER APPROVAL" in content
        assert "INACTIVE" in content and "NOT PUBLISHED" in content
        assert all(f"P{number:02d}" in content for number in range(1, 12))
        assert "purchase-time" in content and "current" in content
        if "PACKAGE" not in name:
            assert "NOT SET" in content and "legacy" in content
    receipt_path = (
        ROOT
        / "docs/engineering/image_policy_finalization_2026_11_22/evidence/LIVE_IMAGE_UPDATE.json"
    )
    live = None
    if receipt_path.exists():
        live = json.loads(receipt_path.read_text(encoding="utf-8"))
        assert live["status"] == "PASS" and live["eligible_images"] == 10
        assert len(live["changed_subjects"]) == 10 and live["original_subjects_modified"] == 0
        assert live["protected_tables_before"] == live["protected_tables_after"]
        backup = ROOT / live["image_metadata_backup"]
        assert (
            hashlib.sha256(backup.read_bytes()).hexdigest() == live["image_metadata_backup_sha256"]
        )
        assert len(json.loads(backup.read_text(encoding="utf-8"))) == 18
    report = {
        "status": "PASS",
        "baseline_files": len(baseline["files"]),
        "unchanged_files": len(unchanged),
        "modified_baseline_files": changed,
        "missing_files": missing,
        "preserved_junctions": links,
        "protected_baseline_files_checked": len(protected),
        "allowed_qa_source_maintenance": sorted(allowed_old_changes),
        "policy_sha256": POLICIES,
        "live_metadata_receipt_verified": live is not None,
    }
    (EVIDENCE / "PRESERVATION_AUDIT.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report))


if __name__ == "__main__":
    main()
