"""Agent 3 · Test analysis: derives test conditions (WHAT to test) from the approved stories (ISTQB FL v4.0, 1.4).

Steps: retrieve business rules and past defects (RAG) · propose conditions (one LLM call per batch of stories) ·
merge conditions that test the same thing across stories · prioritise by risk (story priority, past defects) ·
check that every acceptance criterion and business rule is covered. The last three steps are plain code.
"""

from __future__ import annotations

import re
from typing import Any

from .. import checks
from ..schemas import Requirement, TestCondition
from .base import ToolAgent
from .test_design import _lines, _text

TECHNIQUES = [
    "equivalence_partitioning",
    "boundary_value_analysis",
    "decision_table",
    "state_transition",
    "atdd",
]
LEVEL = {"low": 0, "medium": 1, "high": 2}
NAME = {v: k for k, v in LEVEL.items()}


def story_level(priority: str) -> int:
    p = priority.strip().lower()
    if p in ("high", "hoch", "must", "critical"):
        return 2
    if p in ("low", "niedrig", "could", "won't"):
        return 0
    return 1


class TestAnalysisAgent(ToolAgent):
    __test__ = False
    name = "test_analysis"
    plan = [
        "retrieve_domain_rules",
        "retrieve_defect_history",
        "propose_conditions",
        "merge_similar",
        "prioritise",
        "check_analysis",
    ]
    plan_why = {
        "retrieve_domain_rules": "Business rules from the domain documents can add test conditions.",
        "retrieve_defect_history": "Past defects show where the risk is highest.",
        "propose_conditions": "Derive what to test from each criterion and rule (one call per batch of stories).",
        "merge_similar": "One condition for the same behaviour in several stories.",
        "prioritise": "Risk-based priority: story priority and past defects.",
        "check_analysis": "Every acceptance criterion and business rule needs a condition.",
    }
    max_steps = 10

    def __init__(self, llm, store=None, log=None, mode: str = "efficient", batch_size: int = 4):
        super().__init__(llm, log, mode)
        self.store = store
        self.batch_size = batch_size

    # ------------------------------------------------------------------ tools
    def tools(self):
        stories = self.stories

        def retrieve_domain_rules() -> dict[str, list[dict[str, Any]]]:
            if self.store is None:
                return {}
            return {
                r.id: [
                    {"source": h["source"], "text": h["text"]}
                    for h in self.store.search("domain_docs", f"{r.title} {r.goal}", k=2)
                ]
                for r in stories
            }

        def retrieve_defect_history() -> dict[str, list[str]]:
            """Past defects about the same topic as a story (risk: where defects were, defects will be)."""
            if self.store is None:
                return {}
            out: dict[str, list[str]] = {}
            for r in stories:
                hits = self.store.search("test_history", r.text(), k=4, filters={"doc_type": "defect"})
                amounts = _amounts(r.text())  # a shared amount links languages: 5000 EUR in story and defect
                # numbers only from the defect's summary: an ID such as LN-12 is no amount ("at most 12 months")
                rel = [
                    h["text"]
                    for h in hits
                    if _topic_match(_summary(h["text"]), r.text()) or amounts & _amounts(_summary(h["text"]))
                ]
                if rel:
                    out[r.id] = rel
            return out

        def propose_conditions() -> dict[str, Any]:
            rules = self.last("retrieve_domain_rules", {}) or {}
            raw: list[dict[str, Any]] = []
            for k in range(0, len(stories), self.batch_size):
                batch = stories[k : k + self.batch_size]
                payload = {
                    "stories": [
                        {
                            "id": r.id,
                            "title": r.title,
                            "goal": r.goal,
                            "acceptance_criteria": r.acceptance_criteria,
                            "business_rules": r.business_rules,
                            "lang": r.lang,
                        }
                        for r in batch
                    ],
                    "context": [c for r in batch for c in rules.get(r.id, [])][:6],
                }
                out = self.ask("analysis.conditions", payload, {"conditions": []}, temperature=0.0)
                raw += [c for c in out.get("conditions", []) if isinstance(c, dict) and _text(c.get("title"))]
            self.raw = raw
            return {"conditions": len(raw)}

        def merge_similar() -> dict[str, Any]:
            """Conditions that test the same thing (near-identical text and the same numbers) become one condition
            linked to all their stories."""
            merged: list[dict[str, Any]] = []
            for c in self.raw:
                key = f"{_text(c.get('title'))} {' '.join(_lines(c.get('criteria')))}"
                twin = next(
                    (
                        m
                        for m in merged
                        if checks.is_duplicate(key, f"{m['title']} {' '.join(m['criteria'])}")
                    ),
                    None,
                )
                if twin:
                    twin["req_ids"] = list(dict.fromkeys(twin["req_ids"] + list(c.get("req_ids", []))))
                    twin["notes"] = [*twin.get("notes", []), "merged: the same condition for several stories"]
                else:
                    merged.append(
                        {
                            "title": _text(c["title"]),
                            "description": _text(c.get("description")),
                            "req_ids": [x for x in _lines(c.get("req_ids")) if x in self.by_id],
                            "criteria": _lines(c.get("criteria")),
                            "technique_hints": [
                                t for t in _lines(c.get("technique_hints")) if t in TECHNIQUES
                            ],
                            "notes": [],
                        }
                    )
            self.merged = [m for m in merged if m["req_ids"]]
            return {"conditions": len(self.merged), "merged_away": len(self.raw) - len(self.merged)}

        def prioritise() -> dict[str, Any]:
            """Risk-based priority (ISTQB 5.2): the story's priority, raised when past defects hit the same topic."""
            defects = self.last("retrieve_defect_history", {}) or {}
            counts = {"high": 0, "medium": 0, "low": 0}
            for m in self.merged:
                level = max(story_level(self.by_id[r].priority) for r in m["req_ids"])
                reasons = [f"story priority {self.by_id[r].priority or 'not set'}" for r in m["req_ids"][:1]]
                hits = [d for r in m["req_ids"] for d in defects.get(r, [])]
                text = f"{m['title']} {' '.join(m['criteria'])}"
                close = [
                    d
                    for d in hits
                    if _amounts(text) & _amounts(_summary(d)) or checks.overlap(text, d) >= 0.4
                ]
                if close:
                    level = 2
                    reasons.append("past defect on the same behaviour: " + _defect_label(close[0]))
                elif hits:
                    level = min(2, level + 1)
                    reasons.append("past defects in this story's area: " + _defect_label(hits[0]))
                m["priority"], m["reason"] = NAME[level], "; ".join(reasons)
                counts[m["priority"]] += 1
            return counts

        def check_analysis() -> dict[str, Any]:
            """Every acceptance criterion and business rule is covered; criteria are kept word for word."""
            added, vague = 0, 0
            for r in stories:
                for c in r.acceptance_criteria + r.business_rules:
                    if not any(_covers(m, c) for m in self.merged if r.id in m["req_ids"]):
                        self.merged.append(
                            {
                                "title": c[:80],
                                "description": f"{r.title}: {c}",
                                "req_ids": [r.id],
                                "criteria": [c],
                                "technique_hints": ["atdd"],
                                "priority": NAME[story_level(r.priority)],
                                "reason": f"story priority {r.priority or 'not set'}",
                                "notes": ["added by the coverage check: criterion was not covered"],
                            }
                        )
                        added += 1
            for m in self.merged:
                terms = checks.vague_terms(m["title"] + " " + m["description"])
                if terms:
                    m["notes"].append(f"vague wording: {', '.join(terms)}")
                    vague += 1
            return {"added_for_coverage": added, "vague": vague, "conditions": len(self.merged)}

        return {
            "retrieve_domain_rules": retrieve_domain_rules,
            "retrieve_defect_history": retrieve_defect_history,
            "propose_conditions": propose_conditions,
            "merge_similar": merge_similar,
            "prioritise": prioritise,
            "check_analysis": check_analysis,
        }

    # ------------------------------------------------------------------ entry point
    def analyse(self, stories: list[Requirement], first_number: int = 1) -> list[TestCondition]:
        self.stories, self.by_id = stories, {r.id: r for r in stories}
        self.raw, self.merged = [], []
        self.loop({"task": "test analysis", "stories": [r.id for r in stories]})
        for tool in ("propose_conditions", "merge_similar", "prioritise", "check_analysis"):  # guardrail
            if self.last(tool) is None:
                self.call(self.tools(), tool, why="Always runs.")
        order = sorted(
            self.merged,
            key=lambda m: (
                -LEVEL.get(m.get("priority", "medium"), 1),
                [r.id for r in stories].index(m["req_ids"][0]),
            ),
        )
        out = []
        for k, m in enumerate(order):
            r0 = self.by_id[m["req_ids"][0]]
            out.append(
                TestCondition(
                    id=f"TCO-{first_number + k:03d}",
                    title=m["title"],
                    description=m["description"],
                    req_ids=m["req_ids"],
                    criteria=m["criteria"],
                    technique_hints=m["technique_hints"],
                    priority=m.get("priority", "medium"),
                    reason=m.get("reason", ""),
                    lang=r0.lang,
                    notes=m.get("notes", []),
                )
            )
        return out


def _covers(m: dict[str, Any], criterion: str) -> bool:
    if criterion in m["criteria"]:
        return True
    return checks.overlap(criterion, " ".join([m["title"], m["description"], *m["criteria"]])) >= 0.6


def _defect_label(text: str) -> str:
    did = re.search(r"defect_id:\s*(\S+?);", text)
    summary = re.search(r"summary:\s*([^;]+)", text)
    return f"{did.group(1) if did else 'defect'} '{(summary.group(1) if summary else text)[:70].strip()}'"


def _amounts(text: str) -> set[str]:
    """Numbers with at least 2 digits (small numbers like 1 or 3 appear everywhere)."""
    return {n for n in checks.numbers(text) if len(n.replace(",", "").replace(".", "")) >= 2}


def _summary(text: str) -> str:
    """The summary of a defect record ('summary: …'), or the whole text."""
    m = re.search(r"summary:\s*([^;]+)", text)
    return m.group(1) if m else text


def _topic_match(summary: str, story: str) -> bool:
    """At least 2 specific words of the defect summary, and at least 40 % of them, occur in the story."""
    words = {w for w in re.findall(r"[a-zäöüß]{3,}", summary.lower())} - {"eur", "with", "although", "within"}
    share = checks.overlap(" ".join(words), story)
    return share >= 0.4 and share * len(words) >= 2
