"""Regression tests from the full-stage runs with qwen2.5:7b on the banking sample.

The 7B model reported one finding per checklist item, also when the item was fine ("no contradiction", "single
need") or without any evidence, so clean stories (S26, S27) failed Gate 1 by many small findings. In test design it
wrote the same test as boundary value, partition and ATDD case; the judge named them "Duplicate of TC-…", but they
stayed in the Gate 2 average, so Gate 2 failed although the cases kept afterwards scored 4.84."""

from conftest import by_title

from aiqa.agents.judge import JudgeAgent
from aiqa.agents.review import ReviewAgent
from aiqa.llm.mock import MockLLM
from aiqa.schemas import TestCase


class Checklist7B(MockLLM):
    def _call(self, task, system, user, payload, temperature):
        out, a, b = super()._call(task, system, user, payload, temperature)
        if task == "review.story":
            crit = payload["story"]["acceptance_criteria"][0]
            out = {
                "findings": [
                    {"type": "consistency", "severity": "minor", "text": "no contradiction", "evidence": ""},
                    {"type": "scope", "severity": "minor", "text": "single need", "evidence": ""},
                    {
                        "type": "need, not solution",
                        "severity": "minor",
                        "text": "implementation detail",
                        "evidence": "",
                    },
                    {
                        "type": "consistency",
                        "severity": "minor",
                        "text": "inconsistent time frame",
                        "evidence": "",
                    },
                    {
                        "type": "testability",
                        "severity": "minor",
                        "text": "criterion without observable result",
                        "evidence": crit,
                    },
                ]
            }
        return out, a, b


def test_fine_items_are_dropped_and_findings_without_evidence_do_not_count(reqs_v1):
    rv = ReviewAgent(Checklist7B()).review(by_title(reqs_v1, "Statement export"))
    texts = [f.text for f in rv.findings]
    assert not any(t in ("no contradiction", "single need") for t in texts)
    uncounted = [f for f in rv.findings if f.text.endswith("(no evidence: not counted in the score)")]
    assert len(uncounted) == 2 and all(f.penalty == 0 for f in uncounted)  # still visible to the reviewer
    counted = [f for f in rv.findings if "criterion without observable result" in f.text]
    assert counted and counted[0].penalty == 5
    assert rv.score >= 70


def test_a_repeat_named_by_the_judge_is_removed_like_a_code_duplicate(reqs_v1):
    r = by_title(reqs_v1, "Account lockout")

    def case(i, technique, title, cond):
        return TestCase(
            id=f"TC-{r.id}-0{i}",
            req_id=r.id,
            technique=technique,
            title=title,
            expected_result="Account is locked for 15 minutes",
            preconditions=["p"],
            postconditions=["q"],
            condition_ids=[cond],
        )

    original = case(1, "boundary_value_analysis", "3 failed attempts lock the account", "TCO-001")
    repeat = case(
        2, "atdd", "Given 3 failed login attempts within 10 minutes, when I try to log in again", "TCO-002"
    )

    class Judge(MockLLM):
        def _call(self, task, system, user, payload, temperature):
            if task == "judge.batch":
                return (
                    {
                        "scores": [
                            {"id": original.id, "score": 5, "notes": ["Correct."]},
                            {"id": repeat.id, "score": 2, "notes": [f"Duplicate of {original.id}."]},
                        ]
                    },
                    1,
                    1,
                )
            return super()._call(task, system, user, payload, temperature)

    out = JudgeAgent(Judge()).judge(r, [original, repeat])
    assert repeat.status == "rejected" and any("found by the judge" in n for n in repeat.judge_notes)
    assert original.status == "proposed" and set(original.condition_ids) == {"TCO-001", "TCO-002"}
    assert out["avg"] == 5.0  # the repeat no longer lowers the story's average


def test_a_duplicate_note_about_a_missing_case_changes_nothing(reqs_v1):
    r = by_title(reqs_v1, "Account lockout")
    c = TestCase(
        id="TC-X-01",
        req_id=r.id,
        technique="atdd",
        title="t",
        expected_result="Account is locked",
        preconditions=["p"],
        postconditions=["q"],
    )

    class Judge(MockLLM):
        def _call(self, task, system, user, payload, temperature):
            if task == "judge.batch":
                return {"scores": [{"id": c.id, "score": 3, "notes": ["Duplicate of TC-UNKNOWN-99."]}]}, 1, 1
            return super()._call(task, system, user, payload, temperature)

    JudgeAgent(Judge()).judge(r, [c])
    assert c.status == "proposed"


def test_evaluation_shows_which_story_the_other_story_check_named(ws):
    from conftest import SAMPLES

    from aiqa.evaluate import evaluate, render

    class Mixed(MockLLM):  # every generated case talks about the lockout story
        def _call(self, task, system, user, payload, temperature):
            out, a, b = super()._call(task, system, user, payload, temperature)
            if task == "design.generate":
                for c in out["cases"]:
                    c["title"] = "3 failed login attempts lock the account for 15 minutes"
                    c["expected_result"] = (
                        "The account is locked for 15 minutes after 3 failed login attempts"
                    )
            return out, a, b

    ws._llm = Mixed()
    res = evaluate(
        ws,
        SAMPLES / "banking_requirements_v1.pdf",
        SAMPLES / "banking_catalog.yaml",
        "full",
        design_limit=3,
        max_retries=0,
    )
    ex = res["diagnostics"]["other_story_examples"]
    assert ex and "named:" in ex[0]
    assert "'belongs to another story' examples" in render(res)


def test_the_judge_scores_in_portions_of_eight(store, reqs_v1):
    from aiqa.agents.judge import JUDGE_PORTION
    from aiqa.agents.test_design import TestDesignAgent

    sizes = []

    class Spy(MockLLM):
        def _call(self, task, system, user, payload, temperature):
            if task == "judge.batch":
                sizes.append(len(payload["cases"]))
            return super()._call(task, system, user, payload, temperature)

    pw = by_title(reqs_v1, "Password rules")
    cases, _ = TestDesignAgent(MockLLM(), store).design(pw)
    assert len(cases) > JUDGE_PORTION
    JudgeAgent(Spy(), store).judge(pw, cases)
    assert max(sizes) <= JUDGE_PORTION and sum(sizes) == len(cases)
    assert all(c.judge_score is not None for c in cases)


def test_a_broken_portion_affects_only_its_own_cases(store, reqs_v1):
    from aiqa.agents.test_design import TestDesignAgent
    from aiqa.llm import LLMError

    singles = []

    class BreaksFirst(MockLLM):
        n = 0

        def _call(self, task, system, user, payload, temperature):
            if task == "judge.batch":
                BreaksFirst.n += 1
                if BreaksFirst.n <= 2:  # the first portion fails (and its one retry)
                    raise LLMError("Expecting ',' delimiter")
            if task == "judge.score":
                singles.append(payload["case"]["id"])
            return super()._call(task, system, user, payload, temperature)

    pw = by_title(reqs_v1, "Password rules")
    cases, _ = TestDesignAgent(MockLLM(), store).design(pw)
    JudgeAgent(BreaksFirst(), store).judge(pw, cases)
    assert 0 < len(singles) <= 8 and all(c.judge_score is not None for c in cases)
