"""Regression tests from the second evaluation with qwen2.5:3b (review stage, after the fixes of the first one).

It showed: 8 clean stories failed Gate 1 (the model reported findings it could not quote), an invented benefit hid
a missing-benefit defect, known duplicates (similarity 0.75 and 0.80) scored below an unrelated pair (0.81), and an
editorial change was classified 'unchanged' because the model extracted both versions with the same words."""

from conftest import SAMPLES, by_title

from aiqa import decisions as D
from aiqa.adapters import read_pdf
from aiqa.agents.review import ReviewAgent, grounded
from aiqa.llm.mock import MockLLM
from aiqa.rag.ingest import index_requirements

V1, V2 = SAMPLES / "banking_requirements_v1.pdf", SAMPLES / "banking_requirements_v2.pdf"


class Overcritical(MockLLM):
    """Reports a major finding for every checklist item, quoting words that are not in the story."""

    def _call(self, task, system, user, payload, temperature):
        out, a, b = super()._call(task, system, user, payload, temperature)
        if task == "review.story":
            out = {
                "findings": [
                    {
                        "type": "completeness",
                        "severity": "major",
                        "text": "Should be split.",
                        "evidence": "and more",
                    },
                    {
                        "type": "testability",
                        "severity": "major",
                        "text": "Not measurable.",
                        "evidence": "fast response",
                    },
                ]
            }
        return out, a, b


def test_ungrounded_model_findings_cannot_fail_a_clean_story(reqs_v1):
    pw = by_title(reqs_v1, "Password rules")
    rv = ReviewAgent(Overcritical()).review(pw)
    model = [f for f in rv.findings if "lowered to minor" in f.text]
    assert len(model) == 2 and all(str(f.severity) == "minor" for f in model)
    assert rv.score >= 70  # two invented majors (-30) would have failed Gate 1


def test_grounding_accepts_quotes_and_missing_parts():
    story = "As a customer I want to set a password. The password must have at least 8 characters."
    assert grounded("at least 8 characters", story)
    assert grounded("„The password must have at least 8 characters.“", story)
    assert grounded("", story)  # a missing part has nothing to quote
    assert not grounded("response within 2 seconds", story)


class Inventive(MockLLM):
    """Fills in a role and a benefit the document does not have."""

    def _call(self, task, system, user, payload, temperature):
        out, a, b = super()._call(task, system, user, payload, temperature)
        if task == "extract.stories":
            for st in out["stories"]:
                st["benefit"] = st.get("benefit") or "I can manage my money better"
                st["role"] = st.get("role") or "customer"
        return out, a, b


def test_an_invented_benefit_or_role_is_removed():
    reqs = {r.title: r for r in read_pdf(V1, Inventive())}
    cat = reqs["Spending categories"]
    assert cat.benefit == "" and cat.role == ""
    assert any("not in the document: removed" in n for n in cat.adapter_notes)
    assert reqs["Account lockout"].benefit  # a real 'so that' clause stays


def test_duplicates_are_candidates_confirmed_by_the_model(store):
    reqs = read_pdf(V1, MockLLM())
    index_requirements(store, reqs)
    llm = MockLLM()
    agent = ReviewAgent(llm, store, dup_threshold=0.5)  # low: many candidates, the model decides
    dup = next(r for r in reqs if r.title.startswith("see a list of all my accounts"))
    rv = agent.review(dup)
    assert any("Possible duplicate" in f.text and "Account overview" in f.text for f in rv.findings)
    lock = by_title(reqs, "Account lockout")
    rv = agent.review(lock)
    cands = agent.last("find_similar_stories")["candidates"]
    assert cands and not any("Possible duplicate" in f.text for f in rv.findings)  # related, not the same
    asked = len(agent._pairs)
    agent.review(lock)
    assert len(agent._pairs) == asked  # each pair is decided once, not again for every story


class SameWords(MockLLM):
    """Extracts version 1 and version 2 of a story with the same words (as the 3b model did for S10)."""

    def _call(self, task, system, user, payload, temperature):
        out, a, b = super()._call(task, system, user, payload, temperature)
        if task == "extract.stories" and "nickname" in payload.get("heading", "").lower():
            for st in out["stories"]:
                st["goal"] = "give my account a nickname"
        return out, a, b


def test_a_changed_document_text_is_never_unchanged(ws):
    ws._llm = SameWords()
    s = ws.import_file(V1)
    ws.confirm(s)
    D.confirm_upload(s)
    s2 = ws.import_file(V2, previous=s)
    rep = s2.change_report
    nick = next(r.id for r in s.requirements if r.title == "Account nickname")
    assert nick not in rep["unchanged"]
    assert nick in [x["id"] for x in rep["editorial"] + rep["changed"]]
