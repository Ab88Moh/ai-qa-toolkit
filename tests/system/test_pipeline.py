"""System tests: the whole pipeline with human decisions, report export, and a new requirements version."""

import json

from conftest import SAMPLES

from aiqa import decisions as D


def run_v1(ws):
    s = ws.import_file(SAMPLES / "requirements_v1.pdf")
    ws.confirm(s)
    assert ws.run(s) == "gate1_review"
    assert s.gate1.failed_ids == ["REQ-003"]
    D.gate1_action(
        s,
        "REQ-003",
        "edit",
        criteria=[
            "Given a customer is inactive, when 10 minutes have passed, then the session ends",
            "Given 9 minutes of inactivity, then a warning dialog is shown",
        ],
    )
    assert ws.run(s) == "conditions_review"  # re-review passed, Gate 1 has no open failures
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
    assert m["approved"] == 6 and m["coverage"] == 1.0 and m["ready"]
    files = ws.export(s)
    assert set(files) == {"xlsx", "csv", "json", "report_json", "html"}
    html = files["html"].read_text()
    assert "Test design completion report" in html and "Final" in html and "REQ-003" in html
    assert [d.point for d in s.decisions][:1] == ["upload"] and s.decisions[-1].point == "sign_off"
    assert json.loads(files["json"].read_text())[0]["id"].startswith("TC-")


def test_v2_impact_analysis(ws):
    v1 = run_v1(ws)
    s = ws.import_file(SAMPLES / "requirements_v2.pdf", previous=v1)
    r = s.change_report
    assert [x["id"] for x in r["changed"]] == ["REQ-001"]
    assert [x["id"] for x in r["editorial"]] == ["REQ-002"]
    assert r["deleted"] == ["REQ-003"] and r["added"] == ["REQ-007"]
    assert sorted(r["unchanged"]) == ["REQ-004", "REQ-005", "REQ-006"]
    assert r["suspect_cases"] and r["obsolete_cases"]
    ws.confirm(s)
    assert ws.run(s) == "approve_changes"
    D.approve_changes(s)
    point = ws.run(s)
    assert set(s.reviews) >= {"REQ-001", "REQ-007"}
    assert any(f.type == "consistency" for f in s.reviews["REQ-001"].findings)  # 5 attempts vs policy: 3
    assert point in ("gate1_review", "conditions_review")
    # conditions follow their stories: changed story -> suspect, deleted story -> obsolete
    by_status = {c.id: c.status for c in s.conditions}
    assert r["suspect_conditions"] and all(by_status[c] == "suspect" for c in r["suspect_conditions"])
    assert r["obsolete_conditions"] and all(by_status[c] == "obsolete" for c in r["obsolete_conditions"])
    assert all(c.status == "approved" for c in s.conditions if c.req_ids == ["REQ-004"])
    # unchanged stories keep their approved tests; only changed/added stories get new ones
    assert all(c.status in ("kept", "edited") for c in s.cases if c.req_id == "REQ-004")
    assert ws.search("Two-factor one-time code", k=1)[0]["story_id"] == "REQ-007"


def test_send_back_from_sign_off(ws):
    s = ws.import_file(SAMPLES / "requirements_v1.pdf")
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
