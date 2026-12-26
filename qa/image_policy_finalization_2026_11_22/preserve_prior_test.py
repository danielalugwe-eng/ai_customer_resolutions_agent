"""Bind the preserved prior image test to the start baseline's full-file hash."""

import ast
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    source = ROOT / "qa/milestone_1/test_independent_api.py"
    text = source.read_text(encoding="utf-8")
    node = next(
        item
        for item in ast.parse(text).body
        if isinstance(item, ast.FunctionDef)
        and item.name == "test_unapproved_images_and_source_provenance_not_served"
    )
    lines = text.splitlines(keepends=True)
    evidence = Path(__file__).resolve().parent / "evidence"
    previous = (evidence / "M1_IMAGE_ASSERTION_BEFORE.txt").read_text(encoding="utf-8")
    restored = (
        "".join(lines[: node.lineno - 1]) + previous + "".join(lines[node.end_lineno :])
    )
    baseline = json.loads(
        (
            ROOT
            / "docs/engineering/image_policy_finalization_2026_11_22/evidence/START_BASELINE.json"
        ).read_text(encoding="utf-8")
    )
    expected = next(
        item
        for item in baseline["files"]
        if item["path"] == source.relative_to(ROOT).as_posix()
    )
    candidates = [
        restored.encode("utf-8"),
        restored.replace("\n", "\r\n").encode("utf-8"),
    ]
    matching = [
        data
        for data in candidates
        if hashlib.sha256(data).hexdigest() == expected["sha256"]
    ]
    assert len(matching) == 1, (
        "Prior test reconstruction did not match the captured complete source hash"
    )
    output = evidence / "test_independent_api.before.py.txt"
    with output.open("xb") as stream:
        stream.write(matching[0])
    print(
        json.dumps(
            {
                "status": "PASS",
                "preserved_full_source": output.relative_to(ROOT).as_posix(),
                "sha256": expected["sha256"],
                "bytes": len(matching[0]),
                "method": "Prior function from the pre-edit read substituted into current source; entire reconstructed file exactly matches start-baseline SHA. Original application/source outside that test was not altered.",
            }
        )
    )


if __name__ == "__main__":
    main()
