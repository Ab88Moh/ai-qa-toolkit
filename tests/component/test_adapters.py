"""Component tests: PDF and Excel adapters."""

from conftest import SAMPLES, by_title

from aiqa.adapters import read_excel
from aiqa.adapters.excel import map_columns
from aiqa.adapters.pdf import split_sections
from aiqa.lang import detect


def test_pdf_extracts_all_six_stories(reqs_v1):
    assert [r.title for r in reqs_v1] == [
        "Account lockout",
        "Password rules",
        "Session timeout",
        "Überweisungslimit",
        "Überweisungsstatus",
        "Reporting",
    ]


def test_pdf_story_fields_and_source(reqs_v1):
    r = by_title(reqs_v1, "Account lockout")
    assert r.role == "registered customer"
    assert len(r.acceptance_criteria) == 2 and r.business_rules
    assert r.source.pages == [1] and "As a registered customer" in r.source.text
    assert r.generated_id and r.id == "REQ-001" and r.priority == "High"


def test_pdf_languages(reqs_v1):
    assert {r.title: r.lang for r in reqs_v1}["Überweisungslimit"] == "de"
    assert by_title(reqs_v1, "Reporting").lang == "en"


def test_shall_statement_without_role(reqs_v1):
    r = by_title(reqs_v1, "Reporting")
    assert r.role == "" and r.goal.startswith("export account statements")


def test_line_wrapping_is_undone():
    secs = split_sections(
        ["2.1 Title\nAs a user, I want a very long\nsentence, so that it wraps.\n- item one\ncontinues"]
    )
    assert secs[0].lines == [
        "As a user, I want a very long sentence, so that it wraps.",
        "- item one continues",
    ]


def test_excel_known_columns(llm):
    reqs, mapping = read_excel(SAMPLES / "stories.xlsx", llm)
    assert mapping["Acceptance criteria"] == "acceptance_criteria"
    assert [r.id for r in reqs] == ["US-101", "US-102"] and not reqs[0].generated_id
    assert len(reqs[0].acceptance_criteria) == 2 and reqs[1].lang == "de"


def test_excel_unknown_column_uses_llm(llm):
    mapping, notes = map_columns(["Titel", "Akzeptanzkriterien", "Prio-Stufe"], llm)
    assert mapping["Titel"] == "title" and mapping["Akzeptanzkriterien"] == "acceptance_criteria"
    assert any("by LLM" in n for n in notes) or "Prio-Stufe" not in mapping


def test_excel_template_is_empty(llm):
    reqs, _ = read_excel(SAMPLES / "template.xlsx", llm)
    assert reqs == []


def test_language_detection():
    assert detect("Als Kunde möchte ich Geld überweisen") == "de"
    assert detect("As a customer I want to transfer money") == "en"
