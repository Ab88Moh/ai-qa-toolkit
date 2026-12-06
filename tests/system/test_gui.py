"""System test: every GUI page renders without an exception (Streamlit AppTest)."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[2] / "gui" / "app.py")
PAGES = [
    "Upload",
    "Search",
    "Knowledge base",
    "Run monitor",
    "Change report",
    "Gate 1 review",
    "Gate 2 review",
    "Tool benchmark",
    "Sign off",
]


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("AIQA_EMBEDDER", "hash")
    monkeypatch.setenv("AIQA_DATA", str(tmp_path))
    monkeypatch.setenv("AIQA_PROVIDER", "mock")
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    return at


def test_all_pages_render(app):
    for p in PAGES:
        app.sidebar.radio[0].set_value(p).run()
        assert not app.exception, (p, app.exception)
        assert app.header
