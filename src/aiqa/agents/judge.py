"""Agent 4 · Quality judge: schema check, duplicates, per-case score, grounding check, coverage gaps."""

from __future__ import annotations

import re
from typing import Any

from ..schemas import Requirement, TestCase
from .base import ToolAgent
from .review import STORY_FIELDS


class JudgeAgent(ToolAgent):
    name = "judge"
    plan = ["validate_schema", "find_duplicates", "score_cases", "find_gaps"]
    max_steps = 8

    def __init__(self, llm, store=None, log=None, mode: str = "efficient"):
        super().__init__(llm, log, mode)
        self.store = store

    def tools(self):
        story = self.req.model_dump(include=STORY_FIELDS)

        def validate_schema() -> dict[str, Any]:
            bad = []
            for c in self.cases:
                try:
                    TestCase.model_validate(c.model_dump())
                    if not c.steps:
                        bad.append(c.id)
                except Exception:  # noqa: BLE001
                    bad.append(c.id)
            return {"invalid": bad}

        def find_duplicates() -> dict[str, Any]:
            seen, dups = {}, []
            for c in self.cases:
                key = re.sub(r"\W+", " ", f"{c.inputs} {c.expected_result}".lower()).strip()
                if key in seen:
                    dups.append(c.id)
                    c.judge_notes.append(f"Duplicate of {seen[key]}.")
                else:
                    seen[key] = c.id
            return {"duplicates": dups}

        def apply(c: TestCase, out: dict[str, Any]) -> None:
            c.judge_score = float(out.get("score", 1))
            c.judge_notes += [n for n in out.get("notes", []) if n not in c.judge_notes]
            if not out.get("grounded", True) and "ungrounded" not in c.judge_notes:
                c.judge_notes.append("ungrounded")
            if c.id in (self.last("find_duplicates") or {}).get("duplicates", []):
                c.judge_score = min(c.judge_score, 2.0)

        def score_cases() -> dict[str, Any]:
            """One LLM call scores all cases of the story; cases missing from the answer are scored one by one."""
            ctx: list[dict[str, Any]] = []
            if self.store is not None:
                query = f"{self.req.title} {self.req.goal} " + " ".join(self.req.acceptance_criteria)
                ctx = [
                    {"id": h["id"], "text": h["text"]} for h in self.store.search("domain_docs", query, k=3)
                ]
            compact = [
                {
                    "id": c.id,
                    "technique": c.technique,
                    "title": c.title,
                    "inputs": c.inputs,
                    "steps": [s.model_dump() for s in c.steps],
                    "expected_result": c.expected_result,
                }
                for c in self.cases
            ]
            out = self.llm.complete_json(
                "judge.batch", {"cases": compact, "story": story, "context": ctx}, temperature=0.0
            )
            by_id = {str(x.get("id")): x for x in out.get("scores", []) if isinstance(x, dict)}
            for c in self.cases:
                if c.id in by_id:
                    apply(c, by_id[c.id])
                else:
                    apply(
                        c,
                        self.llm.complete_json(
                            "judge.score",
                            {"case": c.model_dump(mode="json"), "story": story, "context": ctx},
                            temperature=0.0,
                        ),
                    )
            scores = [c.judge_score for c in self.cases if c.judge_score is not None]
            return {"avg": round(sum(scores) / len(scores), 2) if scores else 0.0}

        def find_gaps() -> dict[str, Any]:
            have = {c.technique for c in self.cases}
            return {"techniques_used": sorted(have), "cases": len(self.cases)}

        return {
            "validate_schema": validate_schema,
            "find_duplicates": find_duplicates,
            "score_cases": score_cases,
            "find_gaps": find_gaps,
        }

    def judge(self, req: Requirement, cases: list[TestCase]) -> dict[str, Any]:
        self.req, self.cases = req, cases
        self.loop({"story_id": req.id, "task": "judge test cases"})
        return {
            "avg": (self.last("score_cases") or {}).get("avg", 0.0),
            "invalid": (self.last("validate_schema") or {}).get("invalid", []),
            "duplicates": (self.last("find_duplicates") or {}).get("duplicates", []),
        }
