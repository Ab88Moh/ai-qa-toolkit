"""Agent 1 · Review: ISTQB checklist-based static review of one story (FL v4.0, chapter 3)."""

from __future__ import annotations

import re
from typing import Any

from .. import checks
from ..gates import NOT_COUNTED, SEV_PENALTY, score
from ..schemas import Finding, Requirement, ReviewResult
from .base import ToolAgent

STORY_FIELDS = {
    "id",
    "title",
    "role",
    "goal",
    "benefit",
    "acceptance_criteria",
    "business_rules",
    "priority",
    "lang",
    "status",
}


class ReviewAgent(ToolAgent):
    name = "review"
    plan = [
        "rule_check",
        "find_similar_stories",
        "checklist_review",
        "retrieve_context",
        "check_numbers",
        "check_consistency",
    ]
    max_steps = 8

    def __init__(self, llm, store=None, log=None, mode: str = "efficient", dup_threshold: float = 0.65):
        super().__init__(llm, log, mode)
        self.store = store
        self.dup_threshold = dup_threshold
        self._pairs: dict[tuple[str, str], dict[str, Any]] = {}  # duplicate decisions, asked once per pair
        self.order: dict[str, int] = {}  # position of each story in the document (set by the orchestrator)
        self.req: Requirement | None = None

    def tools(self):
        r = self.req
        assert r is not None
        story = r.model_dump(include=STORY_FIELDS)

        def rule_check() -> dict[str, Any]:
            return {
                "findings": checks.requirement_findings(
                    r.title, r.goal, r.acceptance_criteria, r.business_rules, r.benefit, r.role
                )
            }

        def find_similar_stories() -> dict[str, Any]:
            """Duplicates across stories (also across languages): dense search in the requirements index."""
            if self.store is None:
                return {"findings": []}
            hits = self.store.search("requirements", r.text(), k=4, filters={"current": True}, mode="dense")
            out, checked = [], []
            for h in hits:
                if h.get("story_id") in (r.id, None) or h["score"] < self.dup_threshold:
                    continue
                pair = tuple(sorted((r.id, str(h["story_id"]))))
                if (
                    pair not in self._pairs
                ):  # similar topic is not yet the same requirement: the model decides
                    self._pairs[pair] = self.ask(
                        "review.duplicate",
                        {"story": r.text(), "other": h["text"]},
                        {"duplicate": False, "reason": "not checked: the model call failed"},
                        temperature=0.0,
                    )
                d = self._pairs[pair]
                checked.append({"story": h["story_id"], "similarity": round(h["score"], 3), **d})
                if not d.get("duplicate"):
                    continue
                other = str(h["story_id"])
                later = (
                    self.order[r.id] > self.order[other]
                    if r.id in self.order and other in self.order
                    else r.id > other
                )
                out.append(  # the later story is the duplicate; the earlier one only gets a note
                    {
                        "type": "consistency",
                        "severity": "major" if later else "minor",
                        "text": (
                            f"Possible duplicate of {other} '{h.get('title', '')}' "
                            if later
                            else f"Has a possible duplicate later in the document: {other} '{h.get('title', '')}' "
                        )
                        + f"(similarity {h['score']:.2f}; {d.get('reason', 'same requirement')}).",
                        "evidence": h.get("title", ""),
                    }
                )
            return {"findings": out[:2], "candidates": checked}

        def checklist_review() -> dict[str, Any]:
            failed = {  # without the AI review the story must not pass Gate 1 unseen
                "findings": [
                    {
                        "type": "completeness",
                        "severity": "critical",
                        "text": "The AI review could not be done (model call failed): a person must review this story.",
                        "evidence": "",
                    }
                ]
            }
            return self.ask("review.story", {"story": story}, failed)

        def retrieve_context() -> list[dict[str, Any]]:
            if self.store is None:
                return []
            hits = self.store.search("domain_docs", f"{r.title} {r.goal}", k=3)
            return [{"id": h["id"], "source": h["source"], "text": h["text"]} for h in hits]

        def check_numbers() -> dict[str, Any]:
            return {"findings": checks.number_conflicts(r.text(), self.last("retrieve_context", []) or [])}

        def check_consistency() -> dict[str, Any]:
            ctx = self.last("retrieve_context", [])
            if not ctx:
                return {"findings": []}
            return self.ask("review.consistency", {"story": story, "context": ctx}, {"findings": []})

        return {
            "rule_check": rule_check,
            "find_similar_stories": find_similar_stories,
            "checklist_review": checklist_review,
            "retrieve_context": retrieve_context,
            "check_numbers": check_numbers,
            "check_consistency": check_consistency,
        }

    def review(self, req: Requirement) -> ReviewResult:
        self.req = req
        self.loop({"story_id": req.id, "task": "checklist-based review"})
        if self.last("rule_check") is None:  # guardrail: the rule check runs even if a model skipped it
            self.call(self.tools(), "rule_check", why="Rule check always runs.")
        rules = self.last("rule_check")["findings"] + (self.last("check_numbers") or {}).get("findings", [])
        terms = [f["evidence"].lower() for f in rules if f["type"] == "ambiguity"]
        rule_text = " ".join(f["text"].lower() for f in rules)
        llm = (
            (self.last("checklist_review") or {}).get("findings", [])
            + (self.last("check_consistency") or {}).get("findings", [])
            + (self.last("find_similar_stories") or {}).get("findings", [])
        )

        def same_as_rule(f: dict[str, Any]) -> bool:  # the model reported what a rule already found
            text = f"{f.get('evidence', '')} {f.get('text', '')}".lower()
            if f.get("type") == "ambiguity" and any(t and t in text for t in terms):
                return True
            if f.get("type") == "consistency" and "possible conflict with" in rule_text:
                sources = re.findall(r"possible conflict with (\S+?):", rule_text)
                if any(src in text for src in sources) or re.search(r"\d", text):
                    return True  # the same number conflict, already reported by the rule
            if f.get("type") == "completeness":
                for topic, words in (
                    (
                        "placeholder",
                        ("placeholder", "measurable value", "messbarer wert", "tbd", "open point"),
                    ),
                    ("no acceptance criteria", ("criteria", "kriterien")),
                    ("no role", ("role", "as a", "rolle")),
                    ("no benefit", ("benefit", "so that", "nutzen", "damit")),
                ):
                    if topic in rule_text and any(w in text for w in words):
                        return True
            return False

        story_text = " ".join(
            [req.title, req.role, req.goal, req.benefit, *req.acceptance_criteria, *req.business_rules]
        )
        checklist = [
            f for f in (self.last("checklist_review") or {}).get("findings", []) if isinstance(f, dict)
        ]
        consistency = [
            f for f in (self.last("check_consistency") or {}).get("findings", []) if isinstance(f, dict)
        ]
        for f in checklist + consistency:  # grounding: a model finding must quote the story
            if not grounded(str(f.get("evidence", "")), story_text):
                f["severity"] = "minor"
                f["text"] = f"{f.get('text', '')} (evidence not found in the story: lowered to minor by code)"
        for f in consistency:  # a contradiction must be about this story's topic and state a conflict
            text = str(f.get("text", ""))
            if ABSENCE.search(text):
                f["drop"] = "the story not mentioning a rule is no contradiction"
            elif checks.overlap(text, story_text) < 0.3 and str(f.get("severity")) != "minor":
                f["severity"] = "minor"
                f["text"] = f"{text} (not about this story's topic: lowered to minor by code)"
        for f in checklist:  # rules own missing parts; the model often claims a present part is missing
            if MISSING_PART.search(str(f.get("text", ""))):
                f["drop"] = "missing parts are checked by rules"
            elif echoes_checklist(str(f.get("text", ""))):
                f["drop"] = "the model repeated a checklist instruction instead of a finding"
            elif NO_PROBLEM.search(str(f.get("text", ""))):
                f["drop"] = "the model reported that a checklist item is fine"
        for f in (
            checklist + consistency
        ):  # a small finding the model cannot point to in the story stays visible,
            # but does not lower the score (a 7B model reported one such finding per checklist item)
            if str(f.get("severity")) == "minor" and not str(f.get("evidence", "")).strip():
                f["no_evidence"] = True
        raw = rules + [f for f in llm if isinstance(f, dict) and not f.get("drop") and not same_as_rule(f)]
        findings: list[Finding] = []
        for f in raw:
            try:
                findings.append(
                    Finding(
                        type=f["type"],
                        severity=f["severity"],
                        text=f["text"] + (f" {NOT_COUNTED}" if f.get("no_evidence") else ""),
                        evidence=f.get("evidence", ""),
                    )
                )
            except (KeyError, ValueError):
                continue  # ignore malformed findings from a model
        if req.status == "incomplete" and not any(str(f.severity) == "critical" for f in findings):
            findings.append(
                Finding(
                    type="completeness",
                    severity="critical",
                    text="Story is incomplete after import (rule check).",
                )
            )
        for f in findings:
            f.penalty = 0 if f.text.endswith(NOT_COUNTED) else SEV_PENALTY[str(f.severity)]
        return ReviewResult(req_id=req.id, score=score(findings), findings=findings)


def grounded(evidence: str, story: str) -> bool:
    """True if the quoted evidence is in the story (exactly, or most of its words). Empty evidence is accepted:
    a missing part (no benefit, no unit) has nothing to quote."""
    e = re.sub(r"\s+", " ", evidence.strip(" \"'“”„.").lower())
    if not e:
        return True
    if e in re.sub(r"\s+", " ", story.lower()):
        return True
    return checks.overlap(e, story) >= 0.6 or not re.search(r"[a-zäöüß]{3,}", e)


ABSENCE = re.compile(
    r"does not (mention|specify|include|refer|address)|not mentioned|no information|do(es)? not provide"
    r"|nicht erwähnt|keine angabe|enthält keine",
    re.I,
)
MISSING_PART = re.compile(
    r"\b(no|lacks?( an?)?|missing|without( an?)?|kein(e|en)?|fehlt|fehlende?)\s+(the\s+)?"
    r"(goal|benefit|role|acceptance criteria|ziel|nutzen|rolle|akzeptanzkriterien)\b"
    r"|\b(goal|benefit|role|acceptance criteria) (is|are) (missing|not (provided|given|specified))",
    re.I,
)


def _checklist_phrases() -> list[str]:
    """Opening words of each checklist item in the review prompt, without number and label."""
    from ..llm.base import load_prompt

    out = []
    for line in load_prompt("review.story").splitlines():
        m = re.match(r"\s*\d+\.\s+\w[\w ,]*:\s*(.+)", line)
        if m and len(m.group(1)) >= 30:
            out.append(re.sub(r"\s+", " ", m.group(1).lower())[:35])
    return out


def echoes_checklist(text: str) -> bool:
    """A 'finding' that copies a checklist instruction ("every criterion has an observable, measurable result")."""
    t = re.sub(r"\s+", " ", text.lower())
    return any(p in t for p in _checklist_phrases())


NO_PROBLEM = re.compile(  # the model states that an item is fine: not a finding
    r"^\W*(no (contradictions?|conflicts?|issues?|problems?|implementation details?|ambiguit(y|ies)|vague \w+|findings?"
    r"|scope issues?)|(a )?single need|one need|(is|are) (testable|measurable|unambiguous|consistent)|none|n/?a"
    r"|not applicable|fine|ok|kein(e|en)? (widerspruch|befund|problem\w*))\b\W*$"
    r"|^\W*(no (contradictions?|conflicts?|issues?|problems?))\b",
    re.I,
)
