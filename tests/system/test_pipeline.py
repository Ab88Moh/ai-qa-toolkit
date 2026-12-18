"""System tests: the whole pipeline with human decisions, report export, and a new requirements version."""

import json

from conftest import SAMPLES

from aiqa import decisions as D


def run_v1(ws):
    s = ws.import_file(SAMPLES / "banking_requirements_v1.pdf")
    ws.confirm(s)
    assert ws.run(s) == "gate1_review"
    # the planted defects of the development sample: 9 stories fail Gate 1 with the rule-based mock;
    # REQ-006 and REQ-014 have a high score but a policy conflict found by a code rule, which blocks on its own
    assert s.gate1.failed_ids == [
        "REQ-003",
        "REQ-005",
        "REQ-006",
        "REQ-007",
        "REQ-013",
        "REQ-014",
        "REQ-016",
        "REQ-027",
        "REQ-029",
    ]
    D.gate1_action(
        s,
        "REQ-003",
        "edit",
        criteria=[
            "Given a customer is inactive, when 10 minutes have passed, then the session ends",
            "Given 9 minutes of inactivity, then a warning dialog is shown",
        ],
    )
    assert ws.run(s) == "gate1_review"  # REQ-003 now passes; the other six stay open
    assert "REQ-003" in s.approved_ids
    D.gate1_done(s)
    assert ws.run(s) == "conditions_review"
    assert {r for c in s.live_conditions() for r in c.req_ids} == set(s.approved_ids)
    D.conditions_done(s)
    assert ws.run(s) == "gate2_review"
    D.gate2_done(s, ws.settings.gates.gate2_min_judge)
    assert ws.run(s) == "sign_off"
    D.sign_off(s, True, "ok")
    s.save(ws.data)
    return s


def test_v1_end_to_end_with_report(ws):
    s = run_v1(ws)
    m = s.report["metrics"]
    assert m["approved"] == 24 and m["coverage"] == 1.0
    assert m["not_approved"] == [
        "REQ-005",
        "REQ-006",
        "REQ-007",
        "REQ-013",
        "REQ-014",
        "REQ-016",
        "REQ-027",
        "REQ-029",
    ]
    assert m["ready"] is False  # not ready while stories with defects are not approved
    files = ws.export(s)
    assert set(files) == {"xlsx", "csv", "json", "report_json", "html"}
    html = files["html"].read_text()
    assert "Test design completion report" in html and "Final" in html and "REQ-003" in html
    assert [d.point for d in s.decisions][:1] == ["upload"] and s.decisions[-1].point == "sign_off"
    assert json.loads(files["json"].read_text())[0]["id"].startswith("TC-")


def test_v2_impact_analysis(ws):
    v1 = run_v1(ws)
    s = ws.import_file(SAMPLES / "banking_requirements_v2.pdf", previous=v1)
    r = s.change_report
    assert sorted(x["id"] for x in r["changed"]) == ["REQ-001", "REQ-005", "REQ-007", "REQ-014"]
    assert sorted(x["id"] for x in r["editorial"]) == ["REQ-002", "REQ-010"]
    assert sorted(r["deleted"]) == ["REQ-013", "REQ-020", "REQ-028"] and len(r["added"]) == 4
    assert len(r["unchanged"]) == 23
    assert r["suspect_cases"] and r["obsolete_cases"]
    ws.confirm(s)
    assert ws.run(s) == "approve_changes"
    D.approve_changes(s)
    point = ws.run(s)
    assert set(s.reviews) >= {"REQ-001", *r["added"]}
    assert any(f.type == "consistency" for f in s.reviews["REQ-001"].findings)  # 5 attempts vs policy: 3
    assert point in ("gate1_review", "conditions_review")
    # conditions follow their stories: changed story -> suspect, deleted story -> obsolete
    by_status = {c.id: c.status for c in s.conditions}
    assert r["suspect_conditions"] and all(by_status[c] == "suspect" for c in r["suspect_conditions"])
    assert r["obsolete_conditions"] and all(by_status[c] == "obsolete" for c in r["obsolete_conditions"])
    assert all(c.status == "approved" for c in s.conditions if c.req_ids == ["REQ-004"])
    # unchanged stories keep their approved tests; only changed/added stories get new ones
    assert all(c.status in ("kept", "edited") for c in s.cases if c.req_id == "REQ-004")
    assert ws.search("Order a new card online", k=1)[0]["story_id"] in r["added"]


def test_send_back_from_sign_off(ws):
    s = ws.import_file(SAMPLES / "banking_requirements_v1.pdf")
    ws.confirm(s)
    ws.run(s)
    D.gate1_action(s, "REQ-003", "override", "accepted for the demo")
    D.gate1_done(s)
    ws.run(s)
    D.conditions_done(s)
    ws.run(s)
    D.gate2_done(s, 4.0)
    assert ws.run(s) == "sign_off"
    D.sign_off(s, False, "check boundaries again", send_back="gate2")
    assert ws.run(s) == "gate2_review"
