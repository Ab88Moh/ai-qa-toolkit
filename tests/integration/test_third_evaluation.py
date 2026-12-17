"""Regression tests from the third evaluation with qwen2.5:3b (review stage, after the fixes of run 2).

Run 3 found 18/21 defects (rag 2/2) but 6 clean stories still failed Gate 1: both stories of a duplicate pair got
the major finding, the domain check reported "the story does not mention the lockout policy" as a contradiction,
and the checklist claimed present parts were missing ("No goal is provided"). The model also split the compound
story S13 into three, and called "TBD days" → "30 days" editorial."""

from conftest import SAMPLES, by_title

from aiqa.adapters import read_pdf
from aiqa.agents.review import ReviewAgent
from aiqa.llm.mock import MockLLM
from aiqa.rag.ingest import index_requirements

V1, V2 = SAMPLES / "banking_requirements_v1.pdf", SAMPLES / "banking_requirements_v2.pdf"


class Run3(MockLLM):
    """Reproduces the run-3 answers of qwen2.5:3b."""

    def _call(self, task, system, user, payload, temperature):
        out, a, b = super()._call(task, system, user, payload, temperature)
        if task == "review.consistency":
            out = {
                "findings": [
                    {
                        "type": "consistency",
                        "severity": "major",
                        "text": "The user story does not mention any limits or rules related to account lockout.",
                        "evidence": "The context documents do not provide information",
                    },
                    {
                        "type": "consistency",
                        "severity": "major",
                        "text": "The account lockout policy states that an account is locked after 3 failed login "
                        "attempts within 10 minutes.",
                        "evidence": payload["story"]["acceptance_criteria"][0],
                    },
                ]
            }
        if task == "review.story":
            out = {
                "findings": [
                    {
                        "type": "completeness",
                        "severity": "major",
                        "text": "No goal is provided.",
                        "evidence": f"goal: '{payload['story']['goal']}'",
                    },
                    {
                        "type": "completeness",
                        "severity": "minor",
                        "text": "The story lacks a benefit description.",
                        "evidence": "",
                    },
                ]
            }
        return out, a, b


def test_clean_story_passes_despite_run3_style_findings(reqs_v1):
    pw = by_title(reqs_v1, "Statement export")  # no lockout topic, no defect
    rv = ReviewAgent(Run3(), store=None).review(pw)
    texts = " ".join(f.text for f in rv.findings)
    assert (
        "does not mention" not in texts
        and "No goal is provided" not in texts
        and "lacks a benefit" not in texts
    )
    assert rv.score >= 70


def test_unrelated_domain_finding_is_lowered_but_a_real_conflict_stays(store, reqs_v1):
    class Conflict(MockLLM):
        def _call(self, task, system, user, payload, temperature):
            out, a, b = super()._call(task, system, user, payload, temperature)
            if task == "review.consistency":
                crit = payload["story"]["acceptance_criteria"][0]
                out = {
                    "findings": [
                        {
                            "type": "consistency",
                            "severity": "major",
                            "evidence": crit,
                            "text": f"security_policy.md locks after 3 failed login attempts; the story: {crit}",
                        }
                    ]
                }
            return out, a, b

    lock = by_title(reqs_v1, "Account lockout")
    rv = ReviewAgent(Conflict(), store).review(lock)
    assert any("security_policy" in f.text and str(f.severity) == "major" for f in rv.findings)
    rv = ReviewAgent(Run3(), store).review(by_title(reqs_v1, "Statement export"))
    off = [f for f in rv.findings if "lockout policy" in f.text]
    assert off and all(str(f.severity) == "minor" and "not about this story" in f.text for f in off)


def test_only_the_later_story_of_a_duplicate_pair_gets_the_major_finding(store):
    reqs = read_pdf(V1, MockLLM())
    index_requirements(store, reqs)
    agent = ReviewAgent(MockLLM(), store, dup_threshold=0.5)
    agent.order = {r.id: k for k, r in enumerate(reqs)}
    first, later = (
        by_title(reqs, "Account overview"),
        next(r for r in reqs if r.title.startswith("see a list of all my accounts")),
    )
    a, b = agent.review(first), agent.review(later)
    assert any("Has a possible duplicate later" in f.text and str(f.severity) == "minor" for f in a.findings)
    assert any("Possible duplicate of" in f.text and str(f.severity) == "major" for f in b.findings)


class Splitter(MockLLM):
    """Splits the compound story 'Account services' into three stories, as qwen2.5:3b did."""

    def _call(self, task, system, user, payload, temperature):
        out, a, b = super()._call(task, system, user, payload, temperature)
        if task == "extract.stories" and "Account services" in payload.get("heading", ""):
            st = out["stories"][0]
            out = {
                "stories": [
                    {**st, "title": t, "goal": t, "acceptance_criteria": [c]}
                    for t, c in zip(
                        ["Download statements", "Change address", "Order a card"],
                        st["acceptance_criteria"],
                        strict=False,
                    )
                ]
            }
        return out, a, b


def test_a_story_the_model_split_stays_one_story():
    reqs = read_pdf(V1, Splitter())
    assert len(reqs) == 32
    svc = by_title(reqs, "Account services")
    assert len(svc.acceptance_criteria) == 3
    assert any("kept as one story" in n for n in svc.adapter_notes)


class CallsEverythingEditorial(MockLLM):
    def _call(self, task, system, user, payload, temperature):
        if task == "impact.classify":
            return {"kind": "editorial", "reason": "only wording"}, 1, 1
        return super()._call(task, system, user, payload, temperature)


def test_a_filled_placeholder_is_a_change_whatever_the_model_says(ws):
    s = ws.import_file(V1)
    ws._llm = CallsEverythingEditorial()
    s2 = ws.import_file(V2, previous=s)
    rid = next(r.id for r in s.requirements if r.title == "Remember this device")
    changed = {x["id"]: x["reason"] for x in s2.change_report["changed"]}
    assert rid in changed and "TBD" in changed[rid]
