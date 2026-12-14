"""Regression tests from the first full-stage evaluation with qwen2.5:3b: it was stopped after 5 hours.

The log showed: Gate 2 failed for 24 of 27 stories (judge averages 2-3.5), so every story was designed and judged
again (up to 2 retries) and nothing was printed before the time limit. The model also chose techniques while saying
in the same answer that they do not apply ("no numeric inputs, so equivalence partitioning is not applicable")."""

from conftest import SAMPLES, by_title

from aiqa.agents.test_design import TestDesignAgent
from aiqa.evaluate import evaluate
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
