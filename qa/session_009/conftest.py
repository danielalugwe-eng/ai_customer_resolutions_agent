import time
from types import SimpleNamespace

import pytest


@pytest.fixture(autouse=True)
def one_counting_window(monkeypatch):
    """Sign-in tries are counted per five minutes. A test that crosses the edge would start again."""
    started = time.time()
    monkeypatch.setattr("retail.app.time", SimpleNamespace(time=lambda: started))
