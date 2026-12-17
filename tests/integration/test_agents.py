"""Integration tests: agents with the mock LLM and the knowledge store."""

from conftest import by_title

from aiqa.agents.judge import JudgeAgent
from aiqa.agents.review import ReviewAgent
from aiqa.agents.rewrite import RewriteAgent
from aiqa.agents.test_design import TestDesignAgent
from aiqa.llm.mock import MockLLM


def test_review_agent_scores_vague_story_low(llm, store, reqs_v1):
    log = []
    rv = ReviewAgent(llm, store, log.append).review(by_title(reqs_v1, "Session timeout"))
    assert rv.score < 70 and {f.type for f in rv.findings} >= {"ambiguity", "testability"}
    assert [s.action for s in log] == [
        "rule_check",
        "find_similar_stories",
        "checklist_review",
        "retrieve_context",
        "check_numbers",
        "check_consistency",
    ]


def test_review_finds_conflict_with_domain_document(llm, store, reqs_v1):
    r = by_title(reqs_v1, "Account lockout").model_copy(deep=True)
    r.acceptance_criteria[0] = r.acceptance_criteria[0].replace("Given 3", "Given 5")
    rv = ReviewAgent(llm, store).review(r)
    assert any(f.type == "consistency" for f in rv.findings)


def test_rewrite_agent_proposes_gwt_and_questions(llm, store, reqs_v1):
    r = by_title(reqs_v1, "Session timeout")
    rw = RewriteAgent(llm, store).rewrite(r, ReviewAgent(llm, store).review(r))
    assert all(c.startswith("Given") for c in rw.proposed_criteria)
    assert any("quickly" in q for q in rw.questions)


def test_design_agent_chooses_techniques_by_story(llm, store, reqs_v1):
    agent = TestDesignAgent(llm, store)
    cases, why = agent.design(by_title(reqs_v1, "Überweisungsstatus"))
    assert {c.technique for c in cases} == {"state_transition", "atdd"}
    assert all(w["why"] for w in why)
    cases, _ = agent.design(by_title(reqs_v1, "Password rules"))
    assert {"equivalence_partitioning", "boundary_value_analysis", "decision_table", "atdd"} <= {
        c.technique for c in cases
    }
    assert all(c.sources for c in cases)  # RAG passages attached


def test_design_respects_generation_limit(llm, reqs_v1):
    cases, why = TestDesignAgent(llm, None, max_gen_calls=1).design(by_title(reqs_v1, "Password rules"))
    by_model = [c for c in cases if not c.rationale.startswith("created by code")]
    assert (
        len(why) >= 1 and len({c.technique for c in by_model}) == 1
    )  # code-made boundary cases cost no call


def test_judge_scores_and_flags_duplicates(llm, store, reqs_v1):
    r = by_title(reqs_v1, "Statement export")
    cases, _ = TestDesignAgent(llm, store).design(r)
    cases.append(cases[0].model_copy(update={"id": "TC-DUP"}))
    out = JudgeAgent(llm, store).judge(r, cases)
    assert "TC-DUP" in out["duplicates"] and all(c.judge_score is not None for c in cases)
    assert next(c for c in cases if c.id == "TC-DUP").judge_score <= 2


def test_unknown_tool_is_reported_not_executed(reqs_v1):
    class Wrong(MockLLM):
        def _call(self, task, system, user, payload, temperature):
            if task == "agent.decide" and not payload["history"]:
                return {"action": "delete_everything"}, 1, 1
            return super()._call(task, system, user, payload, temperature)

    agent = ReviewAgent(Wrong(), mode="full")  # in full mode the LLM decides every step
    agent.review(reqs_v1[0])
    assert "error" in agent.history[0]["result"]
