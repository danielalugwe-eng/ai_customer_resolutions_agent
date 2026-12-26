"""No file that DB01 runs can reach a file on hold, directly or through imports. Static, nothing is run."""

import ast
from pathlib import Path

from qa.engineering import run_disposable_engineering_tests as db01
from qa.engineering.run_isolated_policy_tests import ROOT


def held() -> set[str]:
    rules = (ROOT / ".gitignore").read_text(encoding="utf-8")
    block = rules.split("Explicit HOLD exclusions", 1)[1].split("\n\n", 1)[0]
    return {line.strip().lstrip("/") for line in block.splitlines() if line.startswith("/")}


def local_imports(path: Path) -> set[Path]:
    found: set[Path] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        names = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names = [node.module] + [f"{node.module}.{alias.name}" for alias in node.names]
        for name in names:
            parts = name.split(".")
            for root in (ROOT, ROOT / "backend"):
                for end in range(len(parts), 0, -1):
                    base = root.joinpath(*parts[:end])
                    for candidate in (base.with_suffix(".py"), base / "__init__.py"):
                        if candidate.is_file():
                            found.add(candidate)
    return found


def closure() -> set[str]:
    todo = [ROOT / name for name in db01.TEST_FILES] + [ROOT / "qa/engineering/conftest.py"]
    seen: set[Path] = set()
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        todo.extend(local_imports(path))
    return {p.relative_to(ROOT).as_posix() for p in seen}


def test_nothing_that_db01_imports_is_on_hold():
    reached = closure()
    assert len(reached) > 10  # The walk really followed the imports.
    assert not reached & held(), sorted(reached & held())
