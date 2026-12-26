"""Freeze this workstream's starting bytes without following private/vendor trees."""

import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs/engineering/hybrid_ai_2026_11_24/evidence"
ARCHIVE = ROOT / "collaboration/handoffs/incoming/HYBRID_AI_DIRECTIVE_2026-11-24.md"
SOURCE = Path(
    r"C:\Users\user\.codex\attachments\2db2d6fd-0eca-4117-887b-078685cd082a\Pasted text.txt"
)


def main() -> None:
    output = EVIDENCE / "START_BASELINE.json"
    if output.exists() or ARCHIVE.exists():
        raise SystemExit(
            "A baseline or authority archive already exists; refusing overwrite"
        )
    authority = SOURCE.read_bytes()
    excluded = {
        ".git",
        ".local",
        "node_modules",
        ".venv",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        ".vite",
        "dist",
        "build",
        "books",
    }
    files = []
    junctions = []
    for directory, folders, names in os.walk(ROOT, topdown=True, followlinks=False):
        kept = []
        for name in folders:
            path = Path(directory) / name
            if name in excluded:
                continue
            if path.is_junction() or path.is_symlink():
                junctions.append(
                    {
                        "path": path.relative_to(ROOT).as_posix(),
                        "target": os.readlink(path),
                    }
                )
            else:
                kept.append(name)
        folders[:] = kept
        for name in names:
            path = Path(directory) / name
            if path.is_file() and not path.is_symlink():
                content = path.read_bytes()
                files.append(
                    {
                        "path": path.relative_to(ROOT).as_posix(),
                        "bytes": len(content),
                        "sha256": hashlib.sha256(content).hexdigest(),
                    }
                )
    payload = {
        "date": "2026-11-24",
        "scope": "Reviewable files; private DB/config/vendor/cache/build/books excluded; junctions recorded, not traversed",
        "chronology": "This new capture script existed before the snapshot; no application or policy edit preceded capture",
        "files": sorted(files, key=lambda row: row["path"]),
        "junctions": sorted(junctions, key=lambda row: row["path"]),
    }
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, indent=2)
        stream.write("\n")
    ARCHIVE.parent.mkdir(parents=True, exist_ok=True)
    with ARCHIVE.open("xb") as stream:
        stream.write(authority)
    print(
        json.dumps(
            {
                "status": "PASS",
                "files": len(files),
                "junctions": len(junctions),
                "baseline": output.relative_to(ROOT).as_posix(),
                "baseline_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
                "directive_sha256": hashlib.sha256(authority).hexdigest(),
            }
        )
    )


if __name__ == "__main__":
    main()
