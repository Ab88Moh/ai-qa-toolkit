"""System tests: a person adds what the AI missed (a test condition, a test case) and corrects a test case's
action; the additions are traced, covered and marked in the report."""

import pytest
from conftest import SAMPLES

from aiqa import decisions as D
from aiqa import gates
from aiqa.report.builder import export_cases, tc_row


def _to_conditions(ws):
    s = ws.import_file(SAMPLES / "banking_requirements_v1.pdf")
    ws.confirm(s)
    assert ws.run(s) == "gate1_review"
    D.gate1_done(s)
    assert ws.run(s) == "conditions_review"
    return s


def test_added_condition_gets_test_cases_and_counts_for_coverage(ws):
    s = _to_conditions(ws)
    with pytest.raises(D.DecisionError):
        D.add_condition(s, "", ["REQ-001"])
    with pytest.raises(D.DecisionError):
        D.add_condition(s, "Lockout message", ["REQ-005"])  # REQ-005 did not pass Gate 1
    last = max(int(c.id[4:]) for c in s.conditions)
    cid = D.add_condition(
        s, "A locked account shows the remaining lock time", ["REQ-001"], "high", reason="missed by the AI"
    )
    c = next(c for c in s.conditions if c.id == cid)
    assert cid == f"TCO-{last + 1:03d}" and c.origin == "person" and c.status == "approved"
    assert c.criteria == ["A locked account shows the remaining lock time"]
    assert s.decisions[-1].action == "add" and s.decisions[-1].reason == "missed by the AI"
    D.conditions_done(s)
    assert ws.run(s) == "gate2_review"
    # never lost: either test design covered it, or Gate 2 lists it as uncovered and the story fails
    covered = any(cid in x.condition_ids for x in s.cases if x.status != "rejected")
    uncovered = s.gate2.details["stories"]["REQ-001"].get("uncovered_conditions", [])
    assert covered or (cid in uncovered and "REQ-001" in s.gate2.failed_ids)
    if not covered:  # the mock does not write a case for it: a person adds one, and Gate 2 passes
        D.add_case(
            s,
            "REQ-001",
            [cid],
            "Remaining lock time is shown",
            "The message shows the remaining lock time in minutes",
            steps="1. Lock the account with 3 wrong passwords\n2. Try to log in again",
        )
        s.gate2 = gates.gate2(
            [s.req(r) for r in s.approved_ids], s.cases, ws.settings.gates, s.live_conditions()
        )
        assert "REQ-001" in s.gate2.passed_ids


def test_added_case_is_kept_traced_and_marked_in_the_report(ws):
    s = _to_conditions(ws)
    D.conditions_done(s)
    assert ws.run(s) == "gate2_review"
    cond = s.conditions_for("REQ-001")[0].id
    with pytest.raises(D.DecisionError):
        D.add_case(s, "REQ-001", [cond], "Title only", "")  # no expected result, no action
    with pytest.raises(D.DecisionError):
        D.add_case(s, "REQ-001", [], "t", "e", steps="s")  # the story has conditions: link one
    cid = D.add_case(
        s,
        "REQ-001",
        [cond],
        "Lock after failed attempts across two browsers",
        "The account is locked after the 3rd failed attempt",
        "negative",
        preconditions="Account exists\nTwo browsers are open",
        steps="1. Enter a wrong password in browser A twice\n2. Enter a wrong password in browser B once",
        postconditions="The account is locked",
        reason="error guessing",
    )
    c = next(x for x in s.cases if x.id == cid)
    assert cid.startswith("TC-REQ-001-") and c.status == "kept" and c.origin == "person"
    assert c.technique == "experience_based" and c.condition_ids == [cond] and c.test_type == "negative"
    assert [x.action for x in c.steps] == [
        "Enter a wrong password in browser A twice",
        "Enter a wrong password in browser B once",
    ]
    D.gate2_done(s, ws.settings.gates.gate2_min_judge)
    assert next(x for x in s.cases if x.id == cid).status == "kept"  # not rejected for lack of a judge score
    assert ws.run(s) == "sign_off"
    assert s.report["metrics"]["cases_added"] == 1
    assert any("A person added 0 test conditions and 1 test cases" in x for x in s.report["lessons"])
    row = next(tc_row(x) for x in export_cases(s) if x.id == cid)
    assert row["Technique"] == "experience_based" and row["TC_Status"] == "specified"
    assert (
        row["Expected result"] == "The account is locked after the 3rd failed attempt"
    )  # no empty step lines


def test_editing_the_action_keeps_the_expected_result_of_each_step(ws):
    s = _to_conditions(ws)
    D.conditions_done(s)
    ws.run(s)
    c = next(x for x in s.cases if len(x.steps) >= 1)
    before = c.steps[0].expected
    D.gate2_action(s, c.id, "edit", {"steps": "1. Log in with test data user_17\n2. Open the account list"})
    assert [x.action for x in c.steps] == ["Log in with test data user_17", "Open the account list"]
    assert c.steps[0].expected == before and c.status == "edited"


def test_story_id_numbers_do_not_link_past_defects(ws):
    """DEF-71 (story LN-12, 'loan term of exactly 84 months') must not raise 'Statement export' ('at most 12
    months'): the 12 is part of the defect's story ID, not an amount."""
    s = _to_conditions(ws)
    export = [c for c in s.conditions if s.req(c.req_ids[0]).title == "Statement export"]
    assert export and not any("DEF-71" in c.reason for c in export)
    lockout = [c for c in s.conditions if s.req(c.req_ids[0]).title == "Account lockout"]
    assert any("DEF-17" in c.reason for c in lockout)  # real links stay
