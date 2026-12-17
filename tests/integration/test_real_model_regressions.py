"""Regression tests built from the first real-model run (qwen2.5:3b, report 0542f5f9).
Each test reproduces one failure seen there with a scripted 'lenient' model and checks that code now catches it."""

from conftest import SAMPLES, by_title

from aiqa import decisions as D
from aiqa.adapters import read_pdf
from aiqa.agents.judge import JudgeAgent
from aiqa.agents.review import ReviewAgent
from aiqa.llm.mock import MockLLM
from aiqa.report.builder import check_summary, metrics
from aiqa.schemas import TestCase, TestStep


class Lenient(MockLLM):
    """Behaves like the small model in that run: mild reviews, generous scores, invented titles and numbers."""

    def _call(self, task, system, user, payload, temperature):
        if task == "review.story":
            crit = payload["story"]["acceptance_criteria"]
            return (
                {
                    "findings": [
                        {"type": "testability", "severity": "minor", "text": c, "evidence": c} for c in crit
                    ]
                },
                1,
                1,
            )
        if task == "judge.batch":
            return (
                {
                    "scores": [
                        {"id": c["id"], "score": 5, "notes": [], "grounded": True} for c in payload["cases"]
                    ]
                },
                1,
                1,
            )
        if task == "extract.stories":
            out, a, b = super()._call(task, system, user, payload, temperature)
            for st in out["stories"]:
                if not st["role"]:
                    st["title"] = "The system shall/must…"
            return out, a, b
        return super()._call(task, system, user, payload, temperature)


def case(cid, rid, title, expected, technique="atdd", inputs=None):
    return TestCase(
        id=cid,
        req_id=rid,
        technique=technique,
        title=title,
        expected_result=expected,
        inputs=inputs or {},
        steps=[TestStep(action="do", expected=expected)],
    )


def test_vague_story_fails_gate1_even_with_a_lenient_model(store, reqs_v1):
    rv = ReviewAgent(Lenient(), store).review(by_title(reqs_v1, "Session timeout"))
    terms = {f.evidence for f in rv.findings if "(rule check)" in f.text}
    assert {"quickly", "reasonable", "user-friendly"} <= terms
    assert rv.score < 70  # the run had 90/100 and passed Gate 1


def test_judge_caps_the_weak_cases_from_the_run(store, reqs_v1):
    lock, pw, sess = (by_title(reqs_v1, t) for t in ("Account lockout", "Password rules", "Session timeout"))
    others = {r.id: r.text() for r in reqs_v1}
    j = JudgeAgent(Lenient(), store)

    wrong = case(
        "TC-REQ-001-15", lock.id, "Password with 7 characters", "Password is rejected with an error message"
    )
    j.judge(lock, [wrong], {k: v for k, v in others.items() if k != lock.id})
    assert wrong.judge_score <= 2 and any(pw.id in n for n in wrong.judge_notes)

    mixed = case(
        "TC-REQ-002-26",
        pw.id,
        "Password with 8 characters and contains no uppercase letter and no special character",
        "The account stays unlocked after the attempt.",
    )
    generic = case(
        "TC-REQ-002-23",
        pw.id,
        "Password length and content check",
        "The system adheres to the password length and content requirements as per the acceptance criteria.",
    )
    j.judge(pw, [mixed, generic], {k: v for k, v in others.items() if k != pw.id})
    business = by_title(reqs_v1, "Business customer login")  # the development sample has two lockout stories
    assert mixed.judge_score <= 2 and any(lock.id in n or business.id in n for n in mixed.judge_notes)
    assert generic.judge_score <= 3 and any("generic expected result" in n for n in generic.judge_notes)

    vague = case(
        "TC-REQ-003-06",
        sess.id,
        "Session ends after 10 minutes without user activity",
        "The session ends after a reasonable time without user interaction",
        "state_transition",
    )
    j.judge(sess, [vague], {k: v for k, v in others.items() if k != sess.id})
    assert vague.judge_score <= 3 and any("vague expected result" in n for n in vague.judge_notes)


def test_duplicates_across_rounds_are_removed_but_other_values_are_not(store, reqs_v1):
    lock = by_title(reqs_v1, "Account lockout")
    first = case(
        "TC-REQ-001-02",
        lock.id,
        "3 failed attempts lock the account",
        "Account is locked for 15 minutes",
        "boundary_value_analysis",
    )
    first.judge_score = 4.0
    again = case(
        "TC-REQ-001-19", lock.id, "3 failed attempts lock the account", "The account is locked for 15 minutes"
    )
    other = case(
        "TC-REQ-001-20",
        lock.id,
        "2 failed attempts do not lock the account",
        "Account stays unlocked",
        inputs={"value": 2},
    )
    JudgeAgent(MockLLM(), store).judge(lock, [again, other], existing=[first])
    assert again.status == "rejected" and "TC-REQ-001-02" in again.judge_notes[-1]
    assert other.status == "proposed"


def test_generic_titles_fall_back_to_the_section_heading():
    reqs = read_pdf(SAMPLES / "banking_requirements_v1.pdf", Lenient())
    assert "Statement export" in [r.title for r in reqs]
    assert not any("shall/must" in r.title for r in reqs)


def test_not_ready_when_gate2_failed(ws):
    s = ws.import_file(SAMPLES / "banking_requirements_v1.pdf", max_stories=2)
    ws.confirm(s)
    assert ws.run(s) == "conditions_review"
    D.conditions_done(s)
    assert ws.run(s) == "gate2_review"
    D.gate2_done(s, 4.0)
    ws.run(s)
    assert s.report["metrics"]["ready"]
    s.gate2.failed_ids = [s.approved_ids[0]]  # as in the run: Gate 2 failed, yet the report said 'Yes'
    m = metrics(s, ws.settings)
    assert m["ready"] is False and m["gate2_failed"]


def test_ai_summary_with_invented_numbers_is_replaced(ws):
    s = ws.import_file(SAMPLES / "banking_requirements_v1.pdf", max_stories=2)
    ws.confirm(s)
    assert ws.run(s) == "conditions_review"
    D.conditions_done(s)
    assert ws.run(s) == "gate2_review"
    D.gate2_done(s, 4.0)
    ws.run(s)
    m = metrics(s, ws.settings)
    text, reason = check_summary("The design resulted in 58 test cases, with 21 kept and 37 rejected.", m)
    assert reason and "58" in reason and text.startswith(f"{m['stories']} stories")
    m["ready"] = False
    text, reason = check_summary("All requirements are covered. The test design was ready for execution.", m)
    assert "claimed readiness" in reason
    ok, reason = check_summary(f"{m['cases_kept']} test cases were kept.", m)
    assert not reason and ok.startswith(str(m["cases_kept"]))


def test_technique_reasons_are_not_repeated_after_retries(ws):
    class Strict(MockLLM):  # every case scores 3, so Gate 2 fails and the designer retries twice
        def _call(self, task, system, user, payload, temperature):
            if task == "judge.batch":
                return (
                    {
                        "scores": [
                            {"id": c["id"], "score": 3, "notes": ["weak"], "grounded": True}
                            for c in payload["cases"]
                        ]
                    },
                    1,
                    1,
                )
            return super()._call(task, system, user, payload, temperature)

    ws._llm = Strict()
    s = ws.import_file(SAMPLES / "banking_requirements_v1.pdf", max_stories=1)
    ws.confirm(s)
    ws.run(s)
    D.conditions_done(s)
    ws.run(s)
    rid = s.approved_ids[0]
    assert s.retries[rid] == 2
    why = [(w["tool"], w["why"]) for w in s.design_rationale[rid]]
    assert len(why) == len(set(why))
