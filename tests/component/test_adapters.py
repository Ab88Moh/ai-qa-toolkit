"""Component tests: PDF and Excel adapters."""

from conftest import SAMPLES, by_title

from aiqa.adapters import read_excel
from aiqa.adapters.excel import map_columns
from aiqa.adapters.pdf import split_sections
from aiqa.lang import detect


def test_pdf_extracts_all_32_stories(reqs_v1):
    titles = [r.title for r in reqs_v1]
    assert len(reqs_v1) == 32 and titles[:3] == ["Account lockout", "Password rules", "Session timeout"]
    assert {"Überweisungslimit", "Überweisungsstatus", "Statement export", "Change postal address"} <= set(
        titles
    )
    assert next(r for r in reqs_v1 if r.title == "Change postal address").id == "US-130"


def test_pdf_story_fields_and_source(reqs_v1):
    r = by_title(reqs_v1, "Account lockout")
    assert r.role == "registered customer"
    assert len(r.acceptance_criteria) == 2 and r.business_rules
    assert r.source.pages == [1] and "As a registered customer" in r.source.text
    assert r.generated_id and r.id == "REQ-001" and r.priority == "High"


def test_pdf_languages(reqs_v1):
    assert {r.title: r.lang for r in reqs_v1}["Überweisungslimit"] == "de"
    assert by_title(reqs_v1, "Statement export").lang == "en"


def test_shall_statement_without_role(reqs_v1):
    r = by_title(reqs_v1, "Statement export")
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
    reqs, mapping = read_excel(SAMPLES / "banking_requirements_v1.xlsx", llm)
    assert mapping["Acceptance criteria"] == "acceptance_criteria"
    assert reqs[0].id == "BNK-01" and not reqs[0].generated_id
    lockout = next(r for r in reqs if r.title == "Account lockout")
    assert len(lockout.acceptance_criteria) == 2 and lockout.business_rules
    assert next(r for r in reqs if r.title == "Überweisungslimit").lang == "de"


def test_excel_unknown_column_uses_llm(llm):
    mapping, notes = map_columns(["Titel", "Akzeptanzkriterien", "Prio-Stufe"], llm)
    assert mapping["Titel"] == "title" and mapping["Akzeptanzkriterien"] == "acceptance_criteria"
    assert any("by LLM" in n for n in notes) or "Prio-Stufe" not in mapping


def test_excel_with_only_a_header_is_empty(llm, tmp_path):
    from openpyxl import Workbook

    wb = Workbook()
    wb.active.append(
        ["Story ID", "Title", "As a (role)", "I want (goal)", "So that (benefit)", "Acceptance criteria"]
    )
    wb.save(tmp_path / "empty.xlsx")
    reqs, _ = read_excel(tmp_path / "empty.xlsx", llm)
    assert reqs == []


def test_language_detection():
    assert detect("Als Kunde möchte ich Geld überweisen") == "de"
    assert detect("As a customer I want to transfer money") == "en"
