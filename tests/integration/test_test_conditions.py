"""Test analysis (ISTQB FL v4.0, 1.4): test conditions from stories, risk-based priority, the human
conditions review, test cases linked to conditions, Gate 2 condition coverage, and three-level traceability."""

import openpyxl
import pytest
from conftest import SAMPLES, by_title

from aiqa import decisions as D
from aiqa.agents.test_analysis import TestAnalysisAgent
from aiqa.agents.test_design import TestDesignAgent
from aiqa.config import GatesCfg
from aiqa.gates import gate2
from aiqa.llm.mock import MockLLM
from aiqa.schemas import TestCondition


def to_conditions_review(ws, max_stories=None):
    s = ws.import_file(SAMPLES / "banking_requirements_v1.pdf", max_stories=max_stories)
    ws.confirm(s)
    point = ws.run(s)
    if point == "gate1_review":
        D.gate1_done(s)
        point = ws.run(s)
    assert point == "conditions_review"
    return s


def test_every_criterion_and_rule_has_a_condition(store, reqs_v1):
    llm = MockLLM()
    approved = [
        r
        for r in reqs_v1
        if r.title
        in (
            "Account lockout",
            "Password rules",
            "Überweisungslimit",
            "Überweisungsstatus",
            "Statement export",
        )
    ]
    conds = TestAnalysisAgent(llm, store, batch_size=4).analyse(approved)
    assert llm.usage.calls == 2  # 5 stories in batches of 4, no other LLM call in efficient mode
    assert [c.id for c in conds][:2] == ["TCO-001", "TCO-002"]
    for r in approved:
        for k in r.acceptance_criteria + r.business_rules:
            assert any(k in c.criteria for c in conds if r.id in c.req_ids), (r.id, k)
    order = {"high": 0, "medium": 1, "low": 2}
    assert [order[c.priority] for c in conds] == sorted(order[c.priority] for c in conds)


def test_past_defects_raise_the_priority(store, reqs_v1):
    lock = by_title(reqs_v1, "Account lockout")
    conds = TestAnalysisAgent(MockLLM(), store).analyse([lock])
    assert all(c.priority == "high" for c in conds)
    assert any("DEF-17" in c.reason for c in conds)


def test_coverage_check_adds_conditions_the_model_forgot(store, reqs_v1):
    class Forgetful(MockLLM):
        def _call(self, task, system, user, payload, temperature):
            out, a, b = super()._call(task, system, user, payload, temperature)
            if task == "analysis.conditions":
                out = {"conditions": out["conditions"][:1]}
            return out, a, b

    pw = by_title(reqs_v1, "Password rules")
    conds = TestAnalysisAgent(Forgetful(), store).analyse([pw])
    added = [c for c in conds if any("coverage check" in n for n in c.notes)]
    assert added and len(conds) == len(pw.acceptance_criteria) + len(pw.business_rules)


def test_same_condition_for_two_stories_is_merged(store, reqs_v1):
    a = by_title(reqs_v1, "Password rules")
    b = a.model_copy(update={"id": "REQ-099", "title": "Password rules for business customers"})
    conds = TestAnalysisAgent(MockLLM(), store).analyse([a, b])
    shared = [c for c in conds if c.req_ids == [a.id, "REQ-099"]]
    assert shared and len(conds) == len(a.acceptance_criteria) + len(a.business_rules)


def test_cases_link_to_conditions_and_close_condition_gaps(store, reqs_v1):
    pw = by_title(reqs_v1, "Password rules")
    conds = TestAnalysisAgent(MockLLM(), store).analyse([pw])
    cases, _ = TestDesignAgent(MockLLM(), store).design(pw, conditions=conds)
    ids = {c.id for c in conds}
    assert cases and all(c.condition_ids and set(c.condition_ids) <= ids for c in cases)
    assert ids == {cid for c in cases for cid in c.condition_ids}  # every condition has a case


def test_invalid_condition_ids_from_the_model_are_replaced(store, reqs_v1):
    class Wrong(MockLLM):
        def _call(self, task, system, user, payload, temperature):
            out, a, b = super()._call(task, system, user, payload, temperature)
            if task == "design.generate":
                for c in out.get("cases", []):
                    c["condition_ids"] = ["TCO-999"]
            return out, a, b

    pw = by_title(reqs_v1, "Password rules")
    conds = TestAnalysisAgent(MockLLM(), store).analyse([pw])
    cases, _ = TestDesignAgent(Wrong(), store).design(pw, conditions=conds)
    assert all(c.condition_ids and c.condition_ids[0] in {k.id for k in conds} for c in cases)


def test_gate2_fails_when_a_condition_has_no_case(reqs_v1):
    from aiqa.schemas import TestCase

    r = reqs_v1[0]
    c1 = TestCondition(id="TCO-001", title="a", req_ids=[r.id])
    c2 = TestCondition(id="TCO-002", title="b", req_ids=[r.id])
    case = TestCase(
        id="TC-1",
        req_id=r.id,
        technique="atdd",
        title="t",
        expected_result="x",
        judge_score=5.0,
        condition_ids=["TCO-001"],
    )
    g = gate2([r], [case], GatesCfg(), [c1, c2])
    assert g.failed_ids == [r.id] and g.details["stories"][r.id]["uncovered_conditions"] == ["TCO-002"]
    assert gate2([r], [case], GatesCfg(), [c1]).passed


def test_condition_decisions_are_recorded(ws):
    s = to_conditions_review(ws, max_stories=2)
    a, b, c = s.conditions[:3]
    D.conditions_action(s, a.id, "edit", {"title": "Lock after 3 failed attempts", "priority": "low"})
    assert a.status == "edited" and a.priority == "low"
    with pytest.raises(D.DecisionError):
        D.conditions_action(s, b.id, "remove")  # a removal needs a reason
    with pytest.raises(D.DecisionError):
        D.conditions_action(s, b.id, "edit", {"req_ids": ["REQ-999"]})  # only approved stories
    D.conditions_action(s, b.id, "remove", reason="covered elsewhere")
    keep = D.merge_conditions(s, [a.id, c.id], "same behaviour")
    assert keep == a.id and c.status == "removed" and set(c.req_ids) <= set(a.req_ids)
    D.conditions_done(s)
    assert s.conditions_approved and not [x for x in s.conditions if x.status == "proposed"]
    assert [d.point for d in s.decisions].count("conditions") == 4  # edit, remove, merge, done


def test_removed_conditions_get_no_cases_and_report_has_three_levels(ws):
    s = to_conditions_review(ws, max_stories=2)
    gone = s.conditions[-1]
    D.conditions_action(s, gone.id, "remove", reason="out of scope")
    D.conditions_done(s)
    assert ws.run(s) == "gate2_review"
    assert not any(gone.id in c.condition_ids for c in s.cases)
    D.gate2_done(s, 4.0)
    assert ws.run(s) == "sign_off"
    m = s.report["metrics"]
    assert m["conditions_total"] == len(s.live_conditions()) and m["condition_coverage"] == 1.0
    assert m["conditions_removed"] == 1 and m["ready"]
    assert s.report["traceability"][0]["conditions"][0]["cases"]
    files = ws.export(s)
    wb = openpyxl.load_workbook(files["xlsx"])
    assert wb.sheetnames == ["Test cases", "Test conditions", "Traceability"]
    head = [c.value for c in wb["Test cases"][1]]
    assert head[:9] == [
        "TC_ID",
        "TC_Type",
        "TC_Status",
        "Title",
        "Description",
        "Precondition",
        "Action",
        "Expected result",
        "Postcondition",
    ]
    assert "Test condition IDs" in head and "Story ID" in head
    html = files["html"].read_text()
    assert "Test analysis (test conditions)" in html and "Story → test condition → test case" in html


def test_report_not_ready_with_an_open_condition(ws):
    from aiqa.report.builder import metrics

    s = to_conditions_review(ws, max_stories=2)
    D.conditions_done(s)
    ws.run(s)
    target = s.live_conditions()[0].id
    for c in s.cases:
        c.condition_ids = [x for x in c.condition_ids if x != target]
    m = metrics(s, ws.settings)
    assert m["open_conditions"] == [target] and m["ready"] is False


def test_later_approvals_continue_the_numbering(ws):
    s = ws.import_file(SAMPLES / "banking_requirements_v1.pdf")
    ws.confirm(s)
    assert ws.run(s) == "gate1_review"
    D.gate1_done(s)  # REQ-003 stays out
    ws.run(s)
    D.conditions_done(s)
    n = len(s.conditions)
    s.approved_ids = sorted({*s.approved_ids, "REQ-003"})  # e.g. an override after sign-off was sent back
    assert ws.run(s) == "conditions_review"
    new = [c for c in s.conditions if c.req_ids == ["REQ-003"]]
    assert new and new[0].id == f"TCO-{n + 1:03d}"
