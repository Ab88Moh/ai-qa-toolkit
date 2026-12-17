"""The test case list: positive and negative cases, preconditions and postconditions, and the agreed columns
(TC_ID, TC_Type, TC_Status, Title, Description, Precondition, Action, Expected result, Postcondition, then
traceability: Story ID, Test condition IDs, Technique, Priority, Judge score)."""

import openpyxl
import pytest
from conftest import SAMPLES, by_title

from aiqa import checks
from aiqa import decisions as D
from aiqa.agents.judge import JudgeAgent
from aiqa.agents.test_analysis import TestAnalysisAgent
from aiqa.agents.test_design import TestDesignAgent
from aiqa.llm.mock import MockLLM
from aiqa.report.builder import TC_COLUMNS, tc_row
from aiqa.schemas import TestCase


def test_positive_and_negative_cases_with_pre_and_postconditions(store, reqs_v1):
    pw = by_title(reqs_v1, "Password rules")
    conds = TestAnalysisAgent(MockLLM(), store).analyse([pw])
    cases, _ = TestDesignAgent(MockLLM(), store).design(pw, conditions=conds)
    assert {c.test_type for c in cases} == {"positive", "negative"}
    assert all(c.preconditions and c.postconditions and c.objective for c in cases)
    for k in conds:  # every condition that can be violated has a negative case
        if checks.has_invalid_side(" ".join([k.title, *k.criteria])):
            assert any(c.test_type == "negative" for c in cases if k.id in c.condition_ids), k.title


def test_a_model_without_negative_cases_is_asked_for_them(store, reqs_v1):
    asked = []

    class OnlyPositive(MockLLM):
        def _call(self, task, system, user, payload, temperature):
            if task == "design.generate" and any(str(o).startswith("negative case") for o in payload["only"]):
                asked.extend(payload["only"])
            out, a, b = super()._call(task, system, user, payload, temperature)
            if task == "design.generate" and not asked:
                out["cases"] = [c for c in out["cases"] if c.get("test_type") == "positive"]
            return out, a, b

    st = by_title(reqs_v1, "Überweisungsstatus")  # no numeric limits: no boundary case can be negative
    conds = TestAnalysisAgent(MockLLM(), store).analyse([st])
    cases, _ = TestDesignAgent(OnlyPositive(), store).design(st, conditions=conds)
    assert asked and any(c.test_type == "negative" for c in cases)


@pytest.mark.parametrize(
    ("title", "expected", "kind"),
    [
        ("Password with 7 characters", "Password is rejected with an error message", "negative"),
        ("Valid password", "Password is accepted", "positive"),
        ("Überweisung über dem Limit", "Die Überweisung wird abgelehnt", "negative"),
        ("Trusted device", "No one-time code is requested", "positive"),
    ],
)
def test_test_type_rule(title, expected, kind):
    assert checks.test_type(title, expected) == kind


def test_judge_caps_a_case_without_postcondition(reqs_v1):
    r = by_title(reqs_v1, "Password rules")
    c = TestCase(
        id="TC-1",
        req_id=r.id,
        technique="atdd",
        title="Password with 8 characters",
        preconditions=["Customer is registered"],
        expected_result="Password is accepted",
    )
    JudgeAgent(MockLLM()).judge(r, [c])
    assert c.judge_score <= 4.0 and any("no postcondition" in n for n in c.judge_notes)


def test_row_has_the_agreed_columns_and_status():
    c = TestCase(
        id="TC-1",
        req_id="REQ-002",
        technique="boundary_value_analysis",
        title="Password with 65 characters",
        objective="Checks the upper length limit",
        test_type="negative",
        preconditions=["Customer is on the registration page"],
        inputs={"value": 65},
        steps=[{"action": "Enter a password of 65 characters", "expected": "An error message is shown"}],
        expected_result="Password is rejected with an error message",
        postconditions=["No password is stored"],
        condition_ids=["TCO-004"],
        status="kept",
    )
    row = tc_row(c)
    assert list(row) == list(TC_COLUMNS)
    assert row["TC_Status"] == "specified" and row["TC_Type"] == "negative"
    assert row["Action"].startswith("1. Enter a password") and "value = 65" in row["Action"]
    c.status = "rejected"
    assert tc_row(c)["TC_Status"] == "invalid"


def test_tc_status_can_be_set_at_gate2_and_is_validated(ws):
    s = ws.import_file(SAMPLES / "banking_requirements_v1.pdf", max_stories=1)
    ws.confirm(s)
    ws.run(s)
    D.conditions_done(s)
    ws.run(s)
    cid = s.cases[0].id
    D.gate2_action(
        s, cid, "edit", {"tc_status": "not yet implemented", "postconditions": "Account locked\nCounter 0"}
    )
    c = s.cases[0]
    assert c.tc_status == "not yet implemented" and c.postconditions == ["Account locked", "Counter 0"]
    with pytest.raises(D.DecisionError):
        D.gate2_action(s, cid, "edit", {"tc_status": "done"})


def test_excel_export_has_the_test_case_list(ws):
    s = ws.import_file(SAMPLES / "banking_requirements_v1.pdf", max_stories=2)
    ws.confirm(s)
    ws.run(s)
    D.conditions_done(s)
    ws.run(s)
    D.gate2_done(s, 4.0)
    ws.run(s)
    files = ws.export(s)
    sheet = openpyxl.load_workbook(files["xlsx"])["Test cases"]
    head = [c.value for c in sheet[1]]
    assert head == list(TC_COLUMNS)
    rows = list(sheet.iter_rows(min_row=2, values_only=True))
    assert rows and {r[1] for r in rows} == {"positive", "negative"}
    assert all(r[5] and r[8] for r in rows if r[2] != "invalid")  # pre- and postcondition filled
    assert "TC_Status" in files["html"].read_text() and "Postcondition" in files["html"].read_text()
