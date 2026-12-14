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
