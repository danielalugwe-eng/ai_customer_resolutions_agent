"""Safety of the one-time DB01 script, checked without starting PostgreSQL.

Run:  backend/.venv/Scripts/python.exe -B -X utf8 -m pytest -p no:cacheprovider -q qa/session_010
"""

import re

from qa.engineering import run_disposable_engineering_tests as db01
from qa.engineering.run_isolated_policy_tests import ROOT


def test_the_script_only_ever_uses_its_own_new_cluster():
    source = (ROOT / "qa/engineering/run_disposable_engineering_tests.py").read_text("utf-8")
    assert db01.DATA.is_relative_to(ROOT / "qa/engineering/temporary_runs")
    # Never the port or a database name of the development server.
    assert db01.PORT == 55433
    assert all(name.startswith("retail_pg012_" + db01.RUN_ID) for name in db01.DATABASES)
    assert all(len(name) <= 63 for name in db01.DATABASES)
    assert "55432" not in source.replace("development server uses 55432", "")
    assert set(re.findall(r'host(?:addr)?="([^"]+)"', source)) == {"127.0.0.1"}
    assert not re.search(r"\b(?:DROP|TRUNCATE|DELETE FROM|rmtree|unlink)\b", source)


def test_pinned_migrations_match_the_files():
    hashes = db01.source_hashes()  # Raises RunBlocked when a pinned file differs.
    assert set(hashes) == set(db01.SOURCE_FILES)


def test_the_revision_is_the_newest_migration_and_fits_postgresql():
    folder = ROOT / "backend/migrations/versions"
    revisions, parents = {}, set()
    for path in folder.glob("0*.py"):
        text = path.read_text(encoding="utf-8")
        revision = re.search(r'^revision(?:: str)? = "([^"]+)"', text, re.M)[1]
        revisions[revision] = path.name
        parents.update(re.findall(r'^down_revision(?:: [^=]+)? = "([^"]+)"', text, re.M))
    assert set(revisions) - parents == {db01.REVISION}
    assert all(len(name) <= 32 for name in revisions)
