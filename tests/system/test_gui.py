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
    "Test conditions",
    "Gate 2 review",
    "Tool benchmark",
    "Sign off",
]


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("AIQA_EMBEDDER", "hash")
    monkeypatch.setenv("AIQA_DATA", str(tmp_path))
    monkeypatch.setenv("AIQA_PROVIDER", "mock")
    import streamlit as st

    st.cache_resource.clear()  # the cached workspace of an earlier test points to another data folder
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    return at


def test_all_pages_render(app):
    for p in PAGES:
        app.sidebar.radio[0].set_value(p).run()
        assert not app.exception, (p, app.exception)
        assert app.header


@pytest.fixture
def demo(monkeypatch):
    monkeypatch.setenv("AIQA_DEMO", "1")
    monkeypatch.setenv("AIQA_PROVIDER", "ollama")  # demo mode must override this: no model needed
    at = AppTest.from_file(APP, default_timeout=120)
    at.run()
    return at


def test_demo_mode_banner_samples_and_isolation(demo):
    assert not demo.exception
    assert any("Demo mode" in w.value for w in demo.warning)
    assert "rule-based mock" in demo.sidebar.caption[0].value
    demo.selectbox(key="sample_choice").set_value(
        "Banking development sample, version 1 (32 stories, English and German)"
    ).run()
    demo.button(key="load_sample").click().run()
    assert not demo.exception
    ws = demo.session_state["demo_ws"]
    assert "aiqa-demo-" in ws.settings.paths.data and ws.settings.qdrant.path == ":memory:"
    run = ws.load(demo.session_state["run_id"])
    assert len(run.requirements) == 32


def test_demo_mode_hides_secrets_and_server_writes(demo):
    demo.sidebar.radio[0].set_value("Tool benchmark").run()
    assert not any("token" in t.label.lower() for t in demo.text_input)
    demo.sidebar.radio[0].set_value("Knowledge base").run()
    assert not demo.get("file_uploader") and any("read-only" in i.value for i in demo.info)


def test_conditions_page_approves_and_starts_design(app):
    from aiqa import decisions as D
    from aiqa.config import load_settings
    from aiqa.workspace import Workspace

    cfg = load_settings()  # the same data folder as the app (AIQA_DATA)
    cfg.qdrant.path = ":memory:"  # the app holds the local Qdrant folder
    w = Workspace(cfg)
    w.ingest()
    s = w.import_file(Path(APP).parents[1] / "samples" / "banking_requirements_v1.pdf", max_stories=3)
    w.confirm(s)
    w.run(s)
    D.gate1_done(s)
    assert w.run(s) == "conditions_review"
    s.save(w.data)
    app.session_state["run_id"] = s.run_id
    app.sidebar.radio[0].set_value("Test conditions").run()
    assert not app.exception
    assert any(m.label == "Conditions" for m in app.metric)
    app.button(key="approve_conditions").click().run()
    assert not app.exception
    s = w.load(s.run_id)
    assert s.conditions_approved and s.cases and all(c.condition_ids for c in s.cases)
    app.sidebar.radio[0].set_value("Gate 2 review").run()
    assert not app.exception
    total = next(m for m in app.metric if m.label == "Test cases")
    assert int(total.value) == sum(c.status in ("proposed", "kept", "edited") for c in s.cases)
    assert all(c.status == "approved" for c in s.conditions)


def test_gate1_page_says_why_a_story_did_not_pass(app):
    """A story with 85 points that a rule finding blocks must not look like a bug: the page names the reason."""
    app.selectbox(key="sample_choice").set_value(
        "Banking development sample, version 1 (32 stories, English and German)"
    ).run()
    app.button(key="load_sample").click().run()
    next(b for b in app.button if b.label == "Confirm stories and start").click().run()
    app.sidebar.radio[0].set_value("Gate 1 review").run()
    assert not app.exception
    assert any("major finding of a code rule" in m.value for m in app.markdown)
    reasons = [m.value for m in app.markdown if m.value.startswith("**Not passed:**")]
    assert any("blocked by a rule finding" in r for r in reasons)  # Business customer login, 85 points
    assert any("critical finding" in r for r in reasons)  # Password reset: no criteria


def test_add_condition_form_keeps_entries_after_an_error_and_clears_after_success(app):
    app.selectbox(key="sample_choice").set_value(
        "Banking development sample, version 1 (32 stories, English and German)"
    ).run()
    app.button(key="load_sample").click().run()
    next(b for b in app.button if b.label == "Confirm stories and start").click().run()
    app.sidebar.radio[0].set_value("Gate 1 review").run()
    next(b for b in app.button if b.label == "Finish Gate 1 and analyse").click().run()
    app.sidebar.radio[0].set_value("Test conditions").run()
    before = int(app.metric[0].value)
    title = "A locked account shows the remaining lock time"
    next(t for t in app.text_input if t.label == "Title (what to test)").input(title)
    next(b for b in app.button if b.label == "Add test condition").click().run()  # no story chosen
    assert any("at least one approved story" in e.value for e in app.error)
    assert next(t for t in app.text_input if t.label == "Title (what to test)").value == title  # not lost
    next(m for m in app.multiselect if m.label == "Stories").select("REQ-001")
    next(b for b in app.button if b.label == "Add test condition").click().run()
    assert not app.exception
    assert int(app.metric[0].value) == before + 1
    assert any("added; test design will create test cases" in s.value for s in app.success)
    assert next(t for t in app.text_input if t.label == "Title (what to test)").value == ""  # cleared


def test_search_page_lists_only_matches_and_sorts_by_id(app):
    app.selectbox(key="sample_choice").set_value(
        "Banking development sample, version 1 (32 stories, English and German)"
    ).run()
    app.button(key="load_sample").click().run()
    next(b for b in app.button if b.label == "Confirm stories and start").click().run()
    app.sidebar.radio[0].set_value("Search").run()
    assert any("compares spelling, not meaning" in c.value for c in app.caption)  # hash embedder in tests
    app.text_input[0].input("Kontosperre").run()
    assert any("No matching results" in i.value for i in app.info)
    app.text_input[0].input("Überweisung").run()
    next(s for s in app.selectbox if s.label == "Sort by").set_value("ID").run()
    assert not app.exception
    ids = [m.value.split(" · ")[0].strip("*") for m in app.markdown if m.value.startswith("**REQ-")]
    assert ids and ids == sorted(ids)
    assert all("keyword" in m.value for m in app.markdown if m.value.startswith("**REQ-"))
