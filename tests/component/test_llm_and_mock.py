"""Component tests: LLM gateway and the rule-based mock."""

import pytest

from aiqa.config import Settings
from aiqa.llm import LLMError, make_llm
from aiqa.llm.base import LLM, load_prompt, parse_json
from aiqa.llm.mock import _bounds, analyse_story, design_generate, impact_classify, judge_score, review_story


def test_parse_json_variants():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('Sure! {"a": 2} done') == {"a": 2}
    with pytest.raises(LLMError):
        parse_json("no json here")


def test_factory_and_prompts():
    assert make_llm(Settings()).name == "mock"
    assert "ISTQB" in load_prompt("review.story")
    with pytest.raises(ValueError):
        s = Settings()
        s.llm.provider = "unknown"
        make_llm(s)


class Flaky(LLM):
    name = "flaky"

    def __init__(self):
        super().__init__("x")
        self.n = 0

    def _call(self, task, system, user, payload, temperature):
        self.n += 1
        if self.n == 1:
            raise LLMError("broken json")
        return {"ok": True}, 10, 5


def test_one_retry_on_broken_json_and_usage():
    f = Flaky()
    assert f.complete_json("x", {}) == {"ok": True}
    assert f.usage.calls == 1 and f.usage.tokens == 15


def test_review_flags_vague_words_and_missing_criteria():
    out = review_story({"story": {"title": "t", "goal": "load fast", "acceptance_criteria": []}})
    kinds = {(f["type"], f["severity"]) for f in out["findings"]}
    assert ("ambiguity", "major") in kinds and ("completeness", "critical") in kinds


def test_bounds_detection():
    assert ("min", 8) in _bounds("at least 8 and at most 64 characters")
    assert ("max", 64) in _bounds("at least 8 and at most 64 characters")
    assert ("lock", 3) in _bounds("Given 3 failed login attempts")
    assert ("min", 1) in _bounds("Der Betrag muss mindestens 1 EUR betragen")


def test_two_value_bva_for_password_length():
    s = {
        "goal": "set a password",
        "acceptance_criteria": ["The password must have at least 8 and at most 64 characters"],
    }
    vals = sorted(
        c["inputs"]["value"]
        for c in design_generate({"story": s, "technique": "boundary_value_analysis"})["cases"]
    )
    assert vals == [7, 8, 64, 65]


def test_decision_table_has_full_combinations():
    s = {"goal": "g", "acceptance_criteria": ["If A, then x", "If B, then y", "If C and D, then z"]}
    assert len(design_generate({"story": s, "technique": "decision_table"})["cases"]) == 8


def test_states_in_order_of_mention():
    a = analyse_story(
        {"goal": "", "acceptance_criteria": ["Status offen", "von offen zu genehmigt", "zu bezahlt"]}
    )
    assert a["states"] == ["offen", "genehmigt", "bezahlt"]


def test_impact_classify():
    assert (
        impact_classify({"old": "Given 3 failed attempts", "new": "Given 5 failed attempts"})["kind"]
        == "changed"
    )
    assert (
        impact_classify({"old": "I want to set a password now", "new": "I want to set my password now"})[
            "kind"
        ]
        == "editorial"
    )
    assert (
        impact_classify({"old": "the user can log in", "new": "the user can not log in"})["kind"] == "changed"
    )


def test_judge_grounding():
    story = {"goal": "transfer money", "acceptance_criteria": ["limit 5000 EUR"]}
    good = judge_score({"case": {"expected_result": "limit 5000 EUR", "steps": [1]}, "story": story})
    bad = judge_score(
        {"case": {"expected_result": "a confetti animation appears", "steps": [1]}, "story": story}
    )
    assert good["grounded"] and not bad["grounded"] and bad["score"] < good["score"]
