"""Integration tests for the efficiency changes: decide modes, batch judging, progress output, max stories."""

from conftest import SAMPLES, by_title

from aiqa import decisions as D
from aiqa.adapters import read_pdf
from aiqa.agents.judge import JudgeAgent
from aiqa.agents.test_design import TestDesignAgent
from aiqa.llm.mock import MockLLM


def full_run(ws):
    s = ws.import_file(SAMPLES / "banking_requirements_v1.pdf")
    ws.confirm(s)
    ws.run(s)
    D.gate1_done(s)
    assert ws.run(s) == "conditions_review"
    D.conditions_done(s)
    ws.run(s)
    D.gate2_done(s, 4.0)
    assert ws.run(s) == "sign_off"
    return s


def test_efficient_mode_needs_far_fewer_llm_calls(ws, settings):
    efficient = full_run(ws)
    calls_efficient = ws.llm.usage.calls
    settings.agents.decide_mode = "full"
    ws._llm = MockLLM()
    full = full_run(ws)
    assert ws.llm.usage.calls > 2 * calls_efficient
    assert len(efficient.cases) == len(full.cases)  # same result, fewer calls


def test_design_plan_is_one_llm_call(store, reqs_v1):
    llm = MockLLM()
    TestDesignAgent(llm, store).design(by_title(reqs_v1, "Password rules"))
    assert llm.usage.by_task.get("design.decide") is None and "design.plan" in llm.usage.by_task


def test_judge_scores_a_story_in_one_call(store, reqs_v1):
    llm = MockLLM()
    r = by_title(reqs_v1, "Statement export")
    cases, _ = TestDesignAgent(llm, store).design(r)
    before = llm.usage.calls
    JudgeAgent(llm, store).judge(r, cases)
    assert llm.usage.calls - before == 1 and all(c.judge_score for c in cases)


def test_judge_falls_back_for_cases_missing_in_batch(store, reqs_v1):
    class Partial(MockLLM):
        def _call(self, task, system, user, payload, temperature):
            out, a, b = super()._call(task, system, user, payload, temperature)
            if task == "judge.batch":
                out = {"scores": out["scores"][:1]}  # the model forgot all but one case
            return out, a, b

    llm = Partial()
    r = by_title(reqs_v1, "Statement export")
    cases, _ = TestDesignAgent(llm, store).design(r)
    JudgeAgent(llm, store).judge(r, cases)
    assert all(c.judge_score is not None for c in cases) and "judge.score" in llm.usage.by_task


def test_progress_lines_and_skipped_sections():
    lines = []
    reqs = read_pdf(SAMPLES / "banking_requirements_v1.pdf", MockLLM(), progress=lines.append)
    assert len(reqs) == 32
    assert any(line.startswith("skip section '8 Abbreviations'") for line in lines)


def test_max_stories_and_readiness(ws):
    s = ws.import_file(SAMPLES / "banking_requirements_v1.pdf", max_stories=3)
    assert len(s.active_reqs()) == 3 and s.requirements[5].status == "excluded"
    ws.confirm(s)
    steps = []
    ws.run(s, steps.append)
    assert any(x.agent == "review" and x.action == "score" for x in steps)
    D.gate1_done(s)  # 'Session timeout' stays unapproved
    ws.run(s, steps.append)
    D.conditions_done(s)
    ws.run(s, steps.append)
    assert any(x.agent == "test_analysis" and x.action == "conditions" for x in steps)
    D.gate2_done(s, 4.0)
    ws.run(s, steps.append)
    m = s.report["metrics"]
    assert m["not_approved"] == ["REQ-003"] and m["ready"] is False
    assert any("not approved at Gate 1" in d for d in s.report["deviations"])
