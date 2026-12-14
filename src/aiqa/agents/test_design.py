"""Agent 4 · Test design: decides which ISTQB techniques fit a story, retrieves business rules and
similar past tests (RAG), generates test cases per technique for the story's approved test conditions,
links every case to the conditions it covers, checks coverage and closes gaps."""

from __future__ import annotations

import re
from typing import Any

from .. import checks
from ..llm.mock import analyse_story, choose_techniques
from ..schemas import AgentStep, Requirement, TestCase, TestCondition, TestStep
from .base import ToolAgent
from .review import STORY_FIELDS

TECHNIQUES = [
    "equivalence_partitioning",
    "boundary_value_analysis",
    "decision_table",
    "state_transition",
    "atdd",
]


NOT_APPLICABLE = re.compile(
    r"not applicable|does not (provide|involve|describe|have|mention) any|no (numeric|basis|states?\b)"
    r"|there are no multiple|nicht anwendbar|keine (zahlen|zustände)",
    re.I,
)


LIMIT = re.compile(
    r"\b(at least|at most|up to|more than|less than|fewer than|between|maximum|minimum|exactly|within"
    r"|mindestens|höchstens|bis zu|mehr als|weniger als|zwischen|genau|innerhalb)\b[^.;]{0,25}?\d",
    re.I,
)


def _tokens(t: str) -> set[str]:
    return set(re.findall(r"[a-zäöüß0-9]{3,}", t.lower()))


class TestDesignAgent(ToolAgent):
    __test__ = False
    name = "test_design"
    decide_task = "design.decide"
    max_steps = 14
    code_policy = None  # the technique choice is always made by the LLM

    def __init__(
        self,
        llm,
        store=None,
        techniques: list[str] | None = None,
        max_gen_calls: int = 6,
        log=None,
        lang_out: str = "auto",
        mode: str = "efficient",
    ):
        super().__init__(llm, log, mode)
        self.store = store
        self.techniques = techniques or TECHNIQUES
        self.max_gen = max_gen_calls
        self.lang_out = lang_out

    def tools(self):
        story = self.req.model_dump(include=STORY_FIELDS)
        if self.lang_out in ("en", "de"):
            story["lang"] = self.lang_out
        tools: dict[str, Any] = {}

        tools["analyse_story"] = lambda: analyse_story(story)

        def retrieve_domain_rules() -> list[dict[str, Any]]:
            if self.store is None:
                return []
            hits = self.store.search(
                "domain_docs",
                f"{self.req.title} {self.req.goal} " + " ".join(self.req.acceptance_criteria),
                k=3,
            )
            return [{"id": h["id"], "source": h["source"], "text": h["text"]} for h in hits]

        def retrieve_similar_tests() -> list[dict[str, Any]]:
            if self.store is None:
                return []
            hits = self.store.search("test_history", f"{self.req.title} {self.req.goal}", k=5)
            return [{"id": h["id"], "doc_type": h.get("doc_type"), "text": h["text"]} for h in hits]

        tools["retrieve_domain_rules"] = retrieve_domain_rules
        tools["retrieve_similar_tests"] = retrieve_similar_tests

        def make_gen(t: str):
            def gen(only: list[str] | None = None) -> dict[str, Any]:
                if self._gen_calls >= self.max_gen:
                    return {"error": f"limit of {self.max_gen} generation calls reached", "cases": []}
                self._gen_calls += 1
                ctx = self.last("retrieve_domain_rules", []) + [
                    {"id": x["id"], "text": x["text"]} for x in self.last("retrieve_similar_tests", [])
                ]
                out = self.llm.complete_json(
                    "design.generate",
                    {
                        "story": story,
                        "technique": t,
                        "context": ctx,
                        "only": only or [],
                        "conditions": [
                            {"id": c.id, "title": c.title, "criteria": c.criteria} for c in self.conditions
                        ],
                        "examples": [
                            x["text"]
                            for x in self.last("retrieve_similar_tests", [])
                            if x.get("doc_type") == "test"
                        ][:3],
                        "feedback": self.feedback,
                    },
                )
                self._add(t, out.get("cases", []))
                return out

            return gen

        for t in self.techniques:
            tools[f"gen_{t}"] = make_gen(t)

        def check_coverage() -> dict[str, Any]:
            linked = {cid for x in self.cases for cid in x.condition_ids}
            uncovered = []
            for c in self.req.acceptance_criteria:
                ct = _tokens(c)
                hit = any(
                    len(ct & _tokens(x.expected_result + " " + x.rationale + " " + x.title)) / max(1, len(ct))
                    >= 0.5
                    for x in self.cases
                )
                if not hit:
                    uncovered.append(c)
            open_conditions = [c for c in self.conditions if c.id not in linked]
            for c in open_conditions:  # a condition without a case: its criteria are gaps too
                uncovered += [k for k in (c.criteria or [c.title]) if k not in uncovered]
            return {
                "criteria": len(self.req.acceptance_criteria),
                "uncovered": uncovered,
                "uncovered_conditions": [c.id for c in open_conditions],
                "n_cases": len(self.cases),
            }

        tools["check_coverage"] = check_coverage
        return tools

    def _add(self, technique: str, raw: list[dict[str, Any]]) -> None:
        seen = {(c.technique, c.title.lower(), c.expected_result.lower()) for c in self.cases}
        for x in raw:
            key = (technique, str(x.get("title", "")).lower(), str(x.get("expected_result", "")).lower())
            if key in seen or not x.get("expected_result"):
                continue
            seen.add(key)
            n = len([c for c in self.all_cases if c.req_id == self.req.id]) + len(self.cases) + 1
            self.cases.append(
                TestCase(
                    id=f"TC-{self.req.id}-{n:02d}",
                    req_id=self.req.id,
                    technique=technique,
                    title=str(x.get("title", ""))[:120],
                    preconditions=list(x.get("preconditions", [])),
                    inputs=dict(x.get("inputs", {})),
                    steps=[TestStep(**s) for s in x.get("steps", []) if "action" in s and "expected" in s],
                    expected_result=str(x["expected_result"]),
                    priority=x.get("priority", "medium"),
                    lang=self.req.lang if self.lang_out == "auto" else self.lang_out,
                    rationale=str(x.get("rationale", "")),
                    sources=list(x.get("sources", [])),
                    condition_ids=self._link(x),
                )
            )

    def _link(self, x: dict[str, Any]) -> list[str]:
        """The conditions a case covers: the model's choice if valid, otherwise the closest condition (code)."""
        if not self.conditions:
            return []
        valid = {c.id for c in self.conditions}
        given = [str(c) for c in x.get("condition_ids", []) or [] if str(c) in valid]
        if given:
            return list(dict.fromkeys(given))
        text = " ".join(
            [str(x.get("title", "")), str(x.get("expected_result", "")), str(x.get("rationale", ""))]
            + [str(s.get("action", "")) for s in x.get("steps", []) if isinstance(s, dict)]
            + [str(p) for p in x.get("preconditions", [])]
        )
        best = max(self.conditions, key=lambda c: checks.overlap(" ".join([c.title, *c.criteria]), text))
        return [best.id]

    def design(
        self,
        req: Requirement,
        existing: list[TestCase] | None = None,
        feedback: list[str] | None = None,
        conditions: list[TestCondition] | None = None,
    ) -> tuple[list[TestCase], list[dict[str, str]]]:
        """Return (new test cases, technique decisions with reasons). Cases link to the given test conditions."""
        self.req, self.cases, self.all_cases, self._gen_calls = req, [], existing or [], 0
        self.conditions = conditions or []
        self.feedback = feedback or []
        if self.mode == "efficient":
            hist = self._efficient()
        else:
            hist = self.loop(
                {"story_id": req.id, "task": "design test cases"},
                extra={"story": req.model_dump(include=STORY_FIELDS), "techniques": self.techniques},
            )
        why = [{"tool": h["action"], "why": h.get("why", "")} for h in hist if h["action"].startswith("gen_")]
        return self.cases, why

    def _efficient(self) -> list[dict[str, Any]]:
        """Code runs the fixed steps; one LLM call ('design.plan') chooses the techniques and says why."""
        tools = self.tools()
        self.history = []
        analysis = self.call(tools, "analyse_story", why="Find numbers, rules and states first.")
        self.call(tools, "retrieve_domain_rules", why="Business rules may define boundaries.")
        self.call(tools, "retrieve_similar_tests", why="Reuse proven tests as examples.")
        before = self.llm.usage.tokens
        plan = self.llm.complete_json(
            "design.plan",
            {
                "story": self.req.model_dump(include=STORY_FIELDS),
                "analysis": analysis,
                "techniques": self.techniques,
                "domain_rules": [x["text"][:300] for x in self.last("retrieve_domain_rules", [])],
                "conditions": [
                    {"id": c.id, "title": c.title, "technique_hints": c.technique_hints}
                    for c in self.conditions
                ],
            },
            temperature=0.0,
        )
        chosen = [
            p
            for p in plan.get("techniques", [])
            if isinstance(p, dict) and p.get("technique") in self.techniques
        ]
        for p in [p for p in chosen if NOT_APPLICABLE.search(str(p.get("why", "")))]:
            chosen.remove(p)  # the model chose a technique and said in the same breath that it does not fit
            self.log(
                AgentStep(
                    agent=self.name,
                    action="skip_technique",
                    summary=f"{p['technique']}: skipped by code, the model's own reason says it does not apply",
                )
            )
        bva = "boundary_value_analysis"
        if bva in self.techniques and not any(p["technique"] == bva for p in chosen):
            limits = [c for c in self.req.acceptance_criteria + self.req.business_rules if LIMIT.search(c)]
            if limits:  # ISTQB 4.2.2: a numeric limit has boundaries, and defects cluster there
                chosen.append({"technique": bva, "why": f"code rule: numeric limit in '{limits[0][:60]}'"})
        if not chosen:  # the model gave nothing usable: fall back to the rule-based choice
            chosen = [
                {"technique": t, "why": "fallback rule"} for t in choose_techniques(analysis, self.techniques)
            ]
        first = True
        for p in chosen:
            self.call(
                tools, f"gen_{p['technique']}", why=p.get("why", ""), tokens_before=before if first else None
            )
            first = False
        cov = self.call(tools, "check_coverage", why="Every criterion needs at least one test.")
        gaps = cov.get("uncovered", [])
        if gaps and "atdd" in self.techniques:
            self.call(tools, "gen_atdd", {"only": gaps}, "Close coverage gaps with acceptance tests.")
            self.call(tools, "check_coverage", why="Re-check after closing gaps.")
        return self.history
