"""backend/API.md lists every address the server answers, and no address that does not exist."""

import re
from pathlib import Path

from qa.session_005.standin import standin_app

DOCUMENT = Path(__file__).resolve().parents[2] / "backend/API.md"
SCOPE = "/api/v1/merchants/{}"


def nameless(path):
    return re.sub(r"\{[^}]*\}", "{}", path)


def test_the_api_document_lists_exactly_the_real_routes(tmp_path):
    app, engine = standin_app(tmp_path / "routes.db", False)
    engine.dispose()
    real = {
        (method.upper(), nameless(path).removeprefix(SCOPE))
        for path, methods in app.openapi()["paths"].items()
        for method in methods
    }
    rows = re.findall(
        r"^\| (GET|POST|PUT|PATCH|DELETE) \| `(/[^`]*)` \|",
        DOCUMENT.read_text("utf-8"),
        re.MULTILINE,
    )
    written = [(method, nameless(path)) for method, path in rows]

    assert len(written) == len(set(written))
    assert set(written) == real
