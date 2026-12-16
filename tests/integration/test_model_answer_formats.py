"""Models answer in many shapes. The first qwen2.5:7b run stopped right after the review: test design crashed on a
format the 3B model and the mock never used. Every agent that reads a model answer must cope with these shapes."""

import pytest
from conftest import by_title

from aiqa.agents.judge import JudgeAgent, score_value
from aiqa.agents.test_analysis import TestAnalysisAgent
from aiqa.agents.test_design import TestDesignAgent, normalise_case
from aiqa.llm.mock import MockLLM


def test_a_case_in_odd_shapes_is_stored_correctly():
    c = normalise_case(
        {
            "title": "T",
            "expected_result": ["Rejected", "Error shown"],
            "preconditions": "Customer is registered\nCustomer is logged out",
            "postconditions": "1. Nothing stored",
            "inputs": "password=abc, length: 3",
            "steps": ["Enter password", "Click save"],
            "test_type": "Negative",
            "priority": "P1",
            "condition_ids": "TCO-001",
        }
    )
    assert c["preconditions"] == ["Customer is registered", "Customer is logged out"]
    assert c["postconditions"] == ["Nothing stored"]
    assert c["inputs"] == {"password": "abc", "length": "3"}
    assert c["steps"][-1] == {"action": "Click save", "expected": "Rejected; Error shown"}
    assert (c["test_type"], c["priority"], c["condition_ids"]) == ("negative", "high", ["TCO-001"])


@pytest.mark.parametrize(
    "inputs",
    ["password=abc", [{"name": "length", "value": 7}], [["length", 7]], ["free text"], None, 42],
)
def test_any_input_shape_gives_a_dict(inputs):
    assert isinstance(
        normalise_case({"title": "t", "expected_result": "e", "inputs": inputs})["inputs"], dict
    )


@pytest.mark.parametrize(
    ("raw", "value"), [(4, 4.0), ("4", 4.0), ("4/5", 4.0), ("3,5 of 5", 3.5), (9, 5.0), (None, 1.0)]
)
def test_judge_score_from_any_shape(raw, value):
    assert score_value(raw) == value


def test_design_and_judge_survive_text_inputs(store, reqs_v1):
    class TextInputs(MockLLM):
        def _call(self, task, system, user, payload, temperature):
            out, a, b = super()._call(task, system, user, payload, temperature)
            if task == "design.generate":
                for c in out["cases"]:
                    c["inputs"], c["preconditions"] = "password=abc", "Customer is registered"
            if task == "judge.batch":
                for x in out["scores"]:
                    x["score"], x["notes"] = "4/5", "fine"
            return out, a, b

    pw = by_title(reqs_v1, "Password rules")
    cases, _ = TestDesignAgent(TextInputs(), store).design(pw)
    JudgeAgent(TextInputs(), store).judge(pw, cases)
    model_cases = [c for c in cases if not c.rationale.startswith("created by code")]
    assert model_cases and all(c.inputs == {"password": "abc"} for c in model_cases)
    assert all(c.preconditions == ["Customer is registered"] for c in model_cases)
    assert all(c.judge_score <= 4.0 for c in cases)


def test_analysis_survives_text_instead_of_lists(store, reqs_v1):
    class TextFields(MockLLM):
        def _call(self, task, system, user, payload, temperature):
            out, a, b = super()._call(task, system, user, payload, temperature)
            if task == "analysis.conditions":
                for x in out["conditions"]:
                    x.update(req_ids=x["req_ids"][0], criteria=x["criteria"][0], title=[x["title"]])
            return out, a, b

    pw = by_title(reqs_v1, "Password rules")
    conds = TestAnalysisAgent(TextFields(), store).analyse([pw])
    assert conds and all(c.req_ids == [pw.id] and not c.title.startswith("[") for c in conds)
    assert all(len(k) > 3 for c in conds for k in c.criteria)  # whole criteria, not single letters


def test_an_error_during_test_design_is_reported_with_the_results_so_far(ws):
    from conftest import SAMPLES

    from aiqa.evaluate import evaluate, render

    class Breaks(MockLLM):
        def _call(self, task, system, user, payload, temperature):
            if task == "design.plan":
                raise RuntimeError("model went away")
            return super()._call(task, system, user, payload, temperature)

    ws._llm = Breaks()
    res = evaluate(
        ws, SAMPLES / "banking_requirements_v1.pdf", SAMPLES / "banking_catalog.yaml", "full", design_limit=2
    )
    assert "model went away" in res["error"]["message"]
    text = render(res)
    assert (
        text.startswith("Evaluation of")
        and "ERROR during the full stage" in text
        and "defect detection" in text
    )


# ------------------------------------------------------------------ failed model calls (qwen2.5:7b timed out)
class TimesOut(MockLLM):
    """Like the 7B model on the CPU runner: calls of these tasks time out (only for one technique, if given)."""

    def __init__(self, tasks, technique=None):
        super().__init__()
        self.tasks, self.technique = set(tasks), technique

    def _call(self, task, system, user, payload, temperature):
        if task in self.tasks and (self.technique is None or payload.get("technique") == self.technique):
            from aiqa.llm import LLMError

            raise LLMError("Ollama not reachable at http://localhost:11434: timed out")
        return super()._call(task, system, user, payload, temperature)


def test_a_failed_generation_call_skips_only_that_call(store, reqs_v1):
    log = []
    pw = by_title(reqs_v1, "Password rules")
    cases, _ = TestDesignAgent(
        TimesOut({"design.generate"}, technique="equivalence_partitioning"), store, log=log.append
    ).design(pw)
    assert cases  # the other calls and the code-made boundary cases still produce a test case list
    assert any(x.action == "llm_failed" and "timed out" in x.summary for x in log)


def test_a_failed_plan_falls_back_to_the_rule_based_choice(store, reqs_v1):
    cases, why = TestDesignAgent(TimesOut({"design.plan"}), store).design(by_title(reqs_v1, "Password rules"))
    assert cases and any("fallback rule" in w["why"] for w in why)


def test_a_failed_judge_call_leaves_the_case_unscored_with_a_note(store, reqs_v1):
    pw = by_title(reqs_v1, "Password rules")
    cases, _ = TestDesignAgent(MockLLM(), store).design(pw)
    JudgeAgent(TimesOut({"judge.batch", "judge.score"}), store).judge(pw, cases)
    assert all(c.judge_score is None or c.status == "rejected" or c.judge_notes for c in cases)
    assert any("not scored: the model call failed" in c.judge_notes for c in cases)


def test_a_failed_review_never_lets_a_story_pass_unseen(reqs_v1):
    from aiqa.agents.review import ReviewAgent

    rv = ReviewAgent(TimesOut({"review.story"})).review(by_title(reqs_v1, "Password rules"))
    assert any(str(f.severity) == "critical" and "a person must review" in f.text for f in rv.findings)


def test_evaluation_counts_failed_calls(ws):
    from conftest import SAMPLES

    from aiqa.evaluate import evaluate, render

    ws._llm = TimesOut({"design.generate"}, technique="equivalence_partitioning")
    res = evaluate(
        ws, SAMPLES / "banking_requirements_v1.pdf", SAMPLES / "banking_catalog.yaml", "full", design_limit=2
    )
    assert res["llm_failed"]["count"] > 0 and "design.generate" in res["llm_failed"]["by_task"]
    assert "error" not in res and "Model calls that failed and were skipped" in render(res)


def test_the_call_timeout_can_be_set_by_environment(monkeypatch, tmp_path):
    from aiqa.config import load_settings

    monkeypatch.setenv("AIQA_LLM_TIMEOUT", "900")
    assert load_settings(tmp_path / "none.yaml").llm.timeout_s == 900
