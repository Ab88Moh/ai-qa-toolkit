"""Regression tests from the first full-stage evaluation with qwen2.5:3b: it was stopped after 5 hours.

The log showed: Gate 2 failed for 24 of 27 stories (judge averages 2-3.5), so every story was designed and judged
again (up to 2 retries) and nothing was printed before the time limit. The model also chose techniques while saying
in the same answer that they do not apply ("no numeric inputs, so equivalence partitioning is not applicable")."""

from conftest import SAMPLES, by_title

from aiqa.agents.test_design import TestDesignAgent
from aiqa.evaluate import evaluate, render
from aiqa.llm.mock import MockLLM

CATALOG = SAMPLES / "banking_catalog.yaml"
V1 = SAMPLES / "banking_requirements_v1.pdf"


class SelfContradicting(MockLLM):
    def _call(self, task, system, user, payload, temperature):
        out, a, b = super()._call(task, system, user, payload, temperature)
        if task == "design.plan":
            out["techniques"].append(
                {
                    "technique": "equivalence_partitioning",
                    "why": "The story does not provide any numeric inputs, so it is not applicable.",
                }
            )
        return out, a, b


def test_a_technique_the_model_calls_not_applicable_is_skipped(store, reqs_v1):
    log = []
    llm = SelfContradicting()
    cases, why = TestDesignAgent(llm, store, log=log.append).design(by_title(reqs_v1, "Überweisungsstatus"))
    assert not any(c.technique == "equivalence_partitioning" for c in cases)
    assert any(x.action == "skip_technique" for x in log)


def test_full_evaluation_reports_review_first_and_can_limit_design(ws):
    lines = []
    res = evaluate(ws, V1, CATALOG, "full", progress=lines.append, design_limit=3, max_retries=0)
    first = next(k for k, m in enumerate(lines) if "review results (printed now" in m)
    design = next(k for k, m in enumerate(lines) if "test_design" in m)
    assert first < design  # the review part is in the log before any test design starts
    assert "first 3 of" in res["design_limit"]
    assert res["design"]["judge"]["gate2_passed"].endswith("/3")
    assert ws.settings.gates.max_retries == 0


def test_after_the_time_budget_the_run_still_finishes(ws):
    import time

    from aiqa import decisions as D

    s = ws.import_file(V1, max_stories=6)
    ws.confirm(s)
    orch = ws.orchestrator()
    point = orch.run(s)
    while point != "conditions_review":
        D.gate1_done(s)
        point = orch.run(s)
    D.conditions_done(s)
    orch.deadline = time.monotonic() - 1  # the budget is used up before test design starts
    point = orch.run(s)
    while point not in ("sign_off", "finish"):
        D.gate2_done(s, 4.0)
        point = orch.run(s)
    assert point == "sign_off" and s.report is not None
    assert any(x.action == "time_budget" for x in s.log)
    assert not s.cases


def test_ollama_answers_are_limited_and_slow_calls_reported(monkeypatch):
    import httpx

    from aiqa.llm.ollama import OllamaLLM

    sent = {}

    class Reply:
        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"content": '{"ok": true}'}, "prompt_eval_count": 1, "eval_count": 2}

    def post(url, json, timeout):
        sent.update(json)
        return Reply()

    monkeypatch.setattr(httpx, "post", post)
    llm = OllamaLLM("qwen2.5:3b", max_tokens=1234)
    msgs = []
    llm.slow_s, llm.on_slow = 0.0, msgs.append
    assert llm.complete_json("review.story", {"story": {}}) == {"ok": True}
    assert sent["options"]["num_predict"] == 1234
    assert msgs and msgs[0].startswith("slow call: review.story")


# ------------------------------------------------------------------ first complete full-stage run (10 stories)
def test_findings_that_repeat_the_checklist_are_dropped(reqs_v1):
    from aiqa.agents.review import ReviewAgent

    class Echo(MockLLM):
        def _call(self, task, system, user, payload, temperature):
            out, a, b = super()._call(task, system, user, payload, temperature)
            if task == "review.story":
                crit = payload["story"]["acceptance_criteria"][0]
                out = {
                    "findings": [
                        {
                            "type": "testability",
                            "severity": "major",
                            "evidence": crit,
                            "text": 'testability: every criterion has an observable, measurable result. "accessible"',
                        },
                        {
                            "type": "scope",
                            "severity": "major",
                            "evidence": crit,
                            "text": "the story describes ONE need. Several features in one story",
                        },
                    ]
                }
            return out, a, b

    rv = ReviewAgent(Echo()).review(by_title(reqs_v1, "Statement export"))
    assert not any("every criterion has an observable" in f.text or "ONE need" in f.text for f in rv.findings)


def test_numeric_limits_always_get_boundary_values(store, reqs_v1):
    class NoBva(MockLLM):
        def _call(self, task, system, user, payload, temperature):
            out, a, b = super()._call(task, system, user, payload, temperature)
            if task == "design.plan":
                out = {"techniques": [{"technique": "atdd", "why": "criteria given"}]}
            return out, a, b

    pw = by_title(reqs_v1, "Password rules")  # at least 8 and at most 64 characters
    cases, why = TestDesignAgent(NoBva(), store).design(pw)
    assert any(c.technique == "boundary_value_analysis" for c in cases)
    assert any("code rule: numeric limit" in w["why"] for w in why)


def test_a_removed_duplicate_hands_its_conditions_to_the_kept_case(reqs_v1):
    from aiqa.agents.judge import JudgeAgent
    from aiqa.schemas import TestCase

    r = by_title(reqs_v1, "Password rules")
    a = TestCase(
        id="TC-1",
        req_id=r.id,
        technique="equivalence_partitioning",
        title="Password with 7 characters",
        inputs={"value": 7},
        expected_result="Password is rejected",
        condition_ids=["TCO-001"],
    )
    b = TestCase(
        id="TC-2",
        req_id=r.id,
        technique="boundary_value_analysis",
        title="Password with 7 characters",
        inputs={"value": 7},
        expected_result="Password is rejected",
        condition_ids=["TCO-002"],
    )
    JudgeAgent(MockLLM()).judge(r, [a, b])
    assert b.status == "rejected" and set(a.condition_ids) == {"TCO-001", "TCO-002"}


def test_evaluation_shows_gate2_per_story(ws):
    res = evaluate(ws, V1, CATALOG, "full", design_limit=3, max_retries=0)
    rows = res["gate2_rows"]
    assert len(rows) == 3 and {"cases", "judge_avg", "removed_duplicates", "other_story"} <= set(rows[0])
    from aiqa.evaluate import render

    assert "Gate 2 per story" in render(res)


def test_evaluation_separates_generated_from_kept_and_counts_all_calls(ws):
    class StrictJudge(MockLLM):  # scores every case 3, so the stand-in person rejects all of them at Gate 2
        def _call(self, task, system, user, payload, temperature):
            if task == "judge.batch":
                scores = [{"id": c["id"], "score": 3, "notes": ["too generic"]} for c in payload["cases"]]
                return {"scores": scores}, 1, 1
            return super()._call(task, system, user, payload, temperature)

    ws._llm = StrictJudge()
    res = evaluate(ws, V1, CATALOG, "full", design_limit=2, max_retries=0)
    g = res["generated"]
    assert g["cases"] > 0 and g["judge_average"] == 3.0
    assert g["boundary_coverage"] != "0/0" and not g["boundary_coverage"].startswith("0/")
    assert res["design"]["boundary_coverage"].startswith("0/")  # nothing kept: all scored below 4
    assert g["lowest_scored"][0]["notes"] == ["too generic"]
    assert res["llm_calls"] > res["llm_calls_review"]


# ------------------------------------------------------------------ generator fixes after the measured run A
def test_past_tests_of_other_stories_are_not_used_as_examples(store, reqs_v1):
    agent = TestDesignAgent(MockLLM(), store)
    agent.design(by_title(reqs_v1, "Password rules"))
    texts = " ".join(x["text"] for x in agent.last("retrieve_similar_tests"))
    assert "failed attempts" not in texts and "DEF-17" not in texts  # lockout material stays out
    assert "Password with" in texts  # its own past tests stay in


def test_each_generation_call_knows_what_is_already_written(store, reqs_v1):
    seen = []

    class Spy(MockLLM):
        def _call(self, task, system, user, payload, temperature):
            if task == "design.generate":
                seen.append(list(payload["already_written"]))
            return super()._call(task, system, user, payload, temperature)

    TestDesignAgent(Spy(), store).design(by_title(reqs_v1, "Password rules"))
    assert seen[0] == [] and len(seen[-1]) > 0


def test_missing_boundary_values_are_requested():
    from aiqa.agents.test_design import boundary_values

    assert boundary_values("The password must have at least 8 and at most 64 characters") == [7, 8, 64, 65]
    assert boundary_values("Der Betrag muss mindestens 0,01 EUR betragen") == [0, 0.01]
    assert boundary_values("The interval can be set from 2 s to 20 s") == [1, 2, 20, 21]


def test_a_generator_that_forgets_boundaries_is_asked_for_them(store, reqs_v1):
    asked = []

    class Forgetful(MockLLM):  # boundary cases only for the lower limit, never for 64/65
        def _call(self, task, system, user, payload, temperature):
            out, a, b = super()._call(task, system, user, payload, temperature)
            if task == "design.generate":
                if payload["only"] and payload["technique"] == "boundary_value_analysis":
                    asked.extend(payload["only"])
                    return out, a, b
                out["cases"] = [c for c in out["cases"] if not ({64, 65} & set(c.get("inputs", {}).values()))]
            return out, a, b

    cases, _ = TestDesignAgent(Forgetful(), store).design(by_title(reqs_v1, "Password rules"))
    assert any("64" in q for q in asked) and any("65" in q for q in asked)


# ------------------------------------------------------------------ diagnostics (measurement only)
def test_a_repair_request_over_the_call_limit_is_logged(store, reqs_v1):
    class NoBoundaries(MockLLM):  # never writes boundary cases, so the boundary check asks for them
        def _call(self, task, system, user, payload, temperature):
            out, a, b = super()._call(task, system, user, payload, temperature)
            if task == "design.generate" and payload["technique"] == "boundary_value_analysis":
                out = {"cases": []}
            return out, a, b

    log = []
    TestDesignAgent(NoBoundaries(), store, max_gen_calls=2, log=log.append).design(
        by_title(reqs_v1, "Password rules")
    )
    actions = {x.action: x.summary for x in log}
    assert "boundaries_missing" in actions and "64" in actions["boundaries_missing"]
    assert "generation_blocked" in actions and "limit of 2" in actions["generation_blocked"]


def test_evaluation_reports_judge_scores_that_contradict_the_notes(ws):
    class Contradicting(MockLLM):
        def _call(self, task, system, user, payload, temperature):
            if task == "judge.batch":
                scores = [
                    {"id": c["id"], "score": 2, "notes": ["The expected result is correct."]}
                    for c in payload["cases"]
                ]
                return {"scores": scores}, 1, 1
            return super()._call(task, system, user, payload, temperature)

    ws._llm = Contradicting()
    res = evaluate(ws, V1, CATALOG, "full", design_limit=2, max_retries=0)
    d = res["diagnostics"]
    assert d["judge_low_score_without_criticism"] > 0 and d["judge_examples"]
    assert "Diagnostics: missing boundary values" in render(res)


# ------------------------------------------------------------------ B1 / B2: boundary values guaranteed
class GenericBva(MockLLM):
    """Like qwen2.5:3b in the measured run: answers a boundary request with one general case without any value."""

    def _call(self, task, system, user, payload, temperature):
        out, a, b = super()._call(task, system, user, payload, temperature)
        if task == "design.generate" and payload["technique"] == "boundary_value_analysis":
            out = {
                "cases": [
                    {
                        "title": "Password length boundary value test",
                        "inputs": {},
                        "expected_result": "The length is checked",
                        "steps": [],
                    }
                ]
            }
        return out, a, b


def test_boundary_values_the_model_does_not_write_are_created_by_code(store, reqs_v1):
    log = []
    cases, _ = TestDesignAgent(GenericBva(), store, log=log.append).design(
        by_title(reqs_v1, "Password rules")
    )
    code = [c for c in cases if c.rationale.startswith("created by code")]
    assert 65 in {c.inputs["value"] for c in code}  # the values no other case uses (7, 8, 64 already exist)
    values = set()
    for c in cases:
        values |= {float(n) for n in __import__("re").findall(r"\d+", f"{c.title} {c.inputs}")}
    assert {7, 8, 64, 65} <= values  # afterwards every boundary value is tested
    out = next(c for c in code if c.inputs["value"] == 65)
    assert "not accepted" in out.expected_result and out.technique == "boundary_value_analysis"
    assert any(x.action == "boundaries_by_code" for x in log)


def test_counting_thresholds_get_boundary_values():
    from aiqa.agents.test_design import boundary_values

    assert boundary_values("Given 5 failed login attempts within 10 minutes, then the account is locked") == [
        4,
        5,
    ]
    assert boundary_values("Nach 3 Fehlversuchen wird die Karte gesperrt") == [2, 3]


def test_a_boundary_request_names_each_value_and_its_side(store, reqs_v1):
    asked = []

    class Spy(GenericBva):
        def _call(self, task, system, user, payload, temperature):
            if (
                task == "design.generate"
                and payload["only"]
                and payload["technique"] == "boundary_value_analysis"
            ):
                asked.extend(payload["only"])
            return super()._call(task, system, user, payload, temperature)

    TestDesignAgent(Spy(), store).design(by_title(reqs_v1, "Password rules"))
    assert any(q.startswith("boundary value 65 (outside, above 'at most 64')") for q in asked)


def test_stories_out_of_judging_time_stay_in_the_run_and_fail_gate2(ws):
    import time

    from aiqa import decisions as D

    s = ws.import_file(V1, max_stories=6)
    ws.confirm(s)
    orch = ws.orchestrator()
    point = orch.run(s)
    while point != "conditions_review":
        D.gate1_done(s)
        point = orch.run(s)
    D.conditions_done(s)
    approved = list(s.approved_ids)
    orch.design_deadline = time.monotonic() + 3600  # design has time ...
    orch._do_design(s)
    orch.deadline = time.monotonic() - 1  # ... judging has none
    orch._do_judge(s)
    orch._do_gate2(s)
    assert s.approved_ids == approved  # nothing disappears from the measurement
    assert set(s.gate2.failed_ids) == set(approved)
    assert any("not judged (time budget)" in c.judge_notes for c in s.cases)
    assert any("not judged, Gate 2 fails" in x.summary for x in s.log if x.action == "time_budget")


def test_evaluation_keeps_a_quarter_of_the_budget_for_judging(ws):
    lines = []
    evaluate(ws, V1, CATALOG, "review", progress=lines.append, time_budget_min=200)
    assert any("test design stops after 150 min, judging after the full budget" in m for m in lines)
