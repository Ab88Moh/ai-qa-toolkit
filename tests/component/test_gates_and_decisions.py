"""Component tests: gates (boundary value analysis on the thresholds) and human decisions."""

import pytest

from aiqa import decisions as D
from aiqa.config import GatesCfg
from aiqa.gates import gate1, gate2, score
from aiqa.schemas import Finding, Requirement, ReviewResult, Source, TestCase
from aiqa.state import RunState


def req(rid="REQ-001", status="complete"):
    return Requirement(
        id=rid, title="t", goal="g", acceptance_criteria=["c"], status=status, source=Source(file="f")
    )


@pytest.mark.parametrize("value,passed", [(69, False), (70, True), (71, True)])
def test_gate1_threshold_boundaries(value, passed):
    g = gate1([req()], {"REQ-001": ReviewResult(req_id="REQ-001", score=value)}, GatesCfg())
    assert g.passed is passed


def test_gate1_critical_finding_fails_regardless_of_score():
    rv = ReviewResult(
        req_id="REQ-001", score=90, findings=[Finding(type="completeness", severity="critical", text="x")]
    )
    assert gate1([req()], {"REQ-001": rv}, GatesCfg()).failed_ids == ["REQ-001"]


def test_score_from_findings():
    f = [Finding(type="a", severity=s, text="x") for s in ("critical", "major", "minor")]
    assert score(f) == 100 - 35 - 15 - 5
    assert score([Finding(type="a", severity="critical", text="x")] * 5) == 0


def case(score_, status="proposed", rid="REQ-001"):
    return TestCase(
        id=f"TC-{score_}",
        req_id=rid,
        technique="atdd",
        title="t",
        expected_result="e",
        judge_score=score_,
        status=status,
    )


@pytest.mark.parametrize("value,passed", [(3.9, False), (4.0, True), (4.1, True)])
def test_gate2_threshold_boundaries(value, passed):
    assert gate2([req()], [case(value)], GatesCfg()).passed is passed


def test_gate2_story_without_cases_fails():
    assert gate2([req()], [case(5.0, status="rejected")], GatesCfg()).failed_ids == ["REQ-001"]


def test_override_needs_reason():
    s = RunState(requirements=[req()])
    with pytest.raises(D.DecisionError):
        D.gate1_action(s, "REQ-001", "override", "  ")
    D.gate1_action(s, "REQ-001", "override", "accepted risk")
    assert s.approved_ids == ["REQ-001"] and s.overrides["REQ-001"] == "accepted risk"
    assert s.decisions[-1].point == "gate1" and s.decisions[-1].action == "override"


def test_edit_triggers_re_review():
    s = RunState(requirements=[req()], reviews={"REQ-001": ReviewResult(req_id="REQ-001", score=10)})
    D.gate1_action(s, "REQ-001", "edit", criteria=["Given x, when y, then z"])
    assert (
        "REQ-001" not in s.reviews
        and s.gate1 is None
        and s.req("REQ-001").acceptance_criteria == ["Given x, when y, then z"]
    )


def test_gate2_done_keeps_good_and_rejects_weak():
    s = RunState(requirements=[req()], cases=[case(5.0), case(2.0)])
    D.gate2_done(s, 4.0)
    assert [c.status for c in s.cases] == ["kept", "rejected"]


def test_sign_off_send_back_requires_target():
    s = RunState(requirements=[req()], report={"summary": {"text": "x"}, "status": "Draft"})
    with pytest.raises(D.DecisionError):
        D.sign_off(s, False)
    D.sign_off(s, True, summary="edited")
    assert s.signed_off and s.report["status"] == "Final" and s.report["summary"]["edited_by_person"]


def _story():
    return Requirement(
        id="REQ-001",
        title="Transfer",
        goal="transfer money quickly",
        benefit="my payments are flexible",
        acceptance_criteria=["Transfers of at most 5000 EUR are executed"],
        source=Source(file="f"),
    )


def test_gate1_major_rule_finding_blocks_despite_high_score():
    """A policy conflict found by a code rule costs only 15 points, but it must stop the story at Gate 1."""
    f = Finding(
        type="consistency",
        severity="major",
        text="contradicts the payment policy (rule check)",
        evidence="5000",
    )
    rv = ReviewResult(req_id="REQ-001", score=85, findings=[f])
    g = gate1([_story()], {"REQ-001": rv}, GatesCfg())
    assert g.failed_ids == ["REQ-001"]
    assert g.details["stories"]["REQ-001"]["blocking_rule_findings"]


def test_gate1_vague_word_only_in_goal_or_benefit_does_not_block():
    """The criteria can still be tested, so a vague word in the goal or benefit only costs points."""
    f = Finding(
        type="ambiguity", severity="major", text="vague word 'flexible' (rule check)", evidence="flexible"
    )
    rv = ReviewResult(req_id="REQ-001", score=85, findings=[f])
    assert gate1([_story()], {"REQ-001": rv}, GatesCfg()).passed_ids == ["REQ-001"]


def test_gate1_model_major_finding_does_not_block_on_its_own():
    f = Finding(
        type="testability", severity="major", text="the error message is not specified", evidence="5000"
    )
    rv = ReviewResult(req_id="REQ-001", score=85, findings=[f])
    assert gate1([_story()], {"REQ-001": rv}, GatesCfg()).passed_ids == ["REQ-001"]
