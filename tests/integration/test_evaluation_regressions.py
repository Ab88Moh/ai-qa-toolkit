"""Regression tests from the first evaluation with qwen2.5:3b against the answer key.

That run showed: criteria rewritten (7 stories with wrong counts), English criteria translated (mixed-language rule
missed), version 1 and 2 worded differently (impact analysis 17/32), structural defects missed, and the conflict
with the security policy missed. A scripted model that paraphrases like that one checks the fixes."""

from conftest import SAMPLES

from aiqa import checks
from aiqa.evaluate import evaluate
from aiqa.llm.mock import MockLLM

CATALOG = SAMPLES / "banking_catalog.yaml"
V1, V2 = SAMPLES / "banking_requirements_v1.pdf", SAMPLES / "banking_requirements_v2.pdf"


class Paraphrasing(MockLLM):
    """Rewords every extraction differently, merges criteria, translates English criteria of German stories,
    and reports nothing in its reviews."""

    n = 0

    def _call(self, task, system, user, payload, temperature):
        out, a, b = super()._call(task, system, user, payload, temperature)
        if task == "extract.stories":
            Paraphrasing.n += 1
            for st in out["stories"]:
                st["goal"] = f"{st['goal']} (wording {Paraphrasing.n})"
                if len(st["acceptance_criteria"]) > 1:
                    st["acceptance_criteria"] = [" and ".join(st["acceptance_criteria"])]
                if (
                    payload.get("lang") == "de"
                    and st["acceptance_criteria"][:1]
                    and st["acceptance_criteria"][0].startswith("The")
                ):
                    st["acceptance_criteria"] = ["Die Gebühr beträgt 2 pro Überweisung"]
        if task in ("review.story", "review.consistency"):
            out = {"findings": []}
        return out, a, b


def test_a_paraphrasing_model_cannot_change_criteria_or_versions(ws):
    ws._llm = Paraphrasing()
    res = evaluate(ws, V1, CATALOG, "review", V2)
    assert res["extraction"]["criteria_count_wrong"] == []  # criteria are copied word for word
    rows = {(r["story"], r["defect"]): r for r in res["defects"]["rows"]}
    assert rows[("S18", "mixed_language")]["found"]  # the translation cannot hide the language mix
    assert (
        res["defects"]["by_expected_layer"]["rules"] == "14/14"
    )  # structure and number conflicts need no model
    assert res["impact"]["correct"] == "32/32"  # unchanged sections are taken over, not re-extracted


def test_version_2_only_sends_changed_sections_to_the_model(ws):
    class Counting(MockLLM):
        extract = 0

        def _call(self, task, system, user, payload, temperature):
            Counting.extract += task == "extract.stories"
            return super()._call(task, system, user, payload, temperature)

    ws._llm = Counting()
    s1 = ws.import_file(V1)
    first = Counting.extract
    s2 = ws.import_file(V2, previous=s1)
    assert first >= 31 and Counting.extract - first <= 12  # 11 changed or new sections (+ the introduction)
    assert len(s2.change_report["unchanged"]) >= 20


def test_number_conflicts_on_the_whole_sample():
    from pathlib import Path

    from aiqa.adapters import read_pdf
    from aiqa.rag.chunk import chunk_document

    root = Path(__file__).resolve().parents[2] / "knowledge" / "samples" / "domain"
    passages = [
        {"source": p.name, "text": c.text}
        for p in root.glob("*.md")
        for c in chunk_document(p.read_text(), p.name, "domain")
    ]
    alarms = {r.title for r in read_pdf(V1, MockLLM()) if checks.number_conflicts(r.text(), passages)}
    # S06 and S14 are real conflicts; S30 is the documented false alarm (postal code vs one-time code)
    assert alarms == {"Business customer login", "Überweisungslimit", "Change postal address"}


def test_wording_only():
    assert checks.wording_only(
        "I want to set a password, so that only I can access it.",
        "I want to set my password, so that only I can access it.",
    )
    assert not checks.wording_only("locked after 3 attempts", "locked after 5 attempts")
    assert not checks.wording_only("the code is accepted", "the code is not accepted")


def test_structural_rules_without_a_model():
    f = checks.requirement_findings(
        "t", "sort payments", ["one category per payment"], [], benefit="", role=""
    )
    texts = " ".join(x["text"] for x in f)
    assert "No role" in texts and "No benefit" in texts
    f = checks.requirement_findings("t", "g", ["confirmed by one holder and/or both holders"], [], "b", "r")
    assert any("and/or" in x["text"] for x in f)


def test_number_topic_comes_from_the_same_sentence():
    story = (
        "Given a customer is inactive, when 10 minutes have passed, then the session ends\n"
        "Given 9 minutes of inactivity, then a warning dialog is shown"
    )
    policy = {
        "source": "security_policy.md",
        "text": "## 3 Sessions A session ends after 10 minutes without user "
        "activity. One minute before the end, a warning dialog is shown.",
    }
    assert (
        checks.number_conflicts(story, [policy]) == []
    )  # 9 min (warning) is not the 10 min of 'session ends'


def test_accepted_placeholder_proposal_is_counted_once(store, reqs_v1):
    from conftest import by_title

    from aiqa.agents.review import ReviewAgent

    r = by_title(reqs_v1, "Session timeout").model_copy(deep=True)
    r.acceptance_criteria = ["Given a customer, then the session ends after a [measurable value] time"]
    rv = ReviewAgent(MockLLM(), store).review(r)
    assert sum(1 for f in rv.findings if str(f.severity) == "critical") == 1


def test_number_stated_in_another_passage_of_the_same_document_is_no_conflict():
    """A conflict needs a document that never states the story's number: one passage with a different term of
    another product (deposits) does not count when another passage of the same document states the number."""
    story = "Given a rental period between 6 and 36 months, when I book a safe deposit box, then the price is shown"
    boxes = {
        "source": "policy.md",
        "text": "## 1 Boxes Safe deposit boxes: rental period 6 to 36 months.",
    }
    deposits = {
        "source": "policy.md",
        "text": "## 2 Coins Coin boxes: rental period 1 to 12 months.",
    }
    assert checks.number_conflicts(story, [deposits, boxes]) == []
    assert checks.number_conflicts(
        story, [deposits]
    )  # without the boxes passage the conflict is still reported


def test_conflict_with_the_same_topic_is_still_reported():
    story = "Given a rental period of up to 48 months, when I book a safe deposit box, then the booking is accepted"
    boxes = {
        "source": "policy.md",
        "text": "## 1 Boxes Safe deposit boxes: rental period at most 36 months.",
    }
    assert checks.number_conflicts(story, [boxes])
