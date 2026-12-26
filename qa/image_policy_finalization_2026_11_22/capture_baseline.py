"""Capture the read-only review baseline without traversing private or vendor trees."""

import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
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
    links = []
    for directory, folders, names in os.walk(ROOT, topdown=True, followlinks=False):
        kept = []
        for name in folders:
            path = Path(directory) / name
            if name in excluded:
                continue
            if path.is_junction() or path.is_symlink():
                links.append(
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
                data = path.read_bytes()
                files.append(
                    {
                        "path": path.relative_to(ROOT).as_posix(),
                        "bytes": len(data),
                        "sha256": hashlib.sha256(data).hexdigest(),
                    }
                )
    output = (
        ROOT
        / "docs/engineering/image_policy_finalization_2026_11_22/evidence/START_BASELINE.json"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "date": "2026-11-22",
        "scope": "Static reviewable files; private DB/config/vendor/cache/build/books excluded",
        "files": sorted(files, key=lambda item: item["path"]),
        "junctions": sorted(links, key=lambda item: item["path"]),
    }
    with output.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, indent=2)
        stream.write("\n")
    source = Path(
        r"C:\Users\user\.codex\attachments\0043629e-667a-45e1-9ed0-b85bfdc700d0\Pasted text.txt"
    )
    target = (
        ROOT / "collaboration/handoffs/incoming/IMAGE_POLICY_DIRECTIVE_2026-11-22.md"
    )
    with target.open("xb") as stream:
        stream.write(source.read_bytes())
    print(
        json.dumps(
            {
                "files": len(files),
                "junctions": len(links),
                "baseline_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
                "directive_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
            }
        )
    )


if __name__ == "__main__":
    main()
