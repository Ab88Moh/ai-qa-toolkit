"""Agent 2 · Rewrite: proposes Given/When/Then criteria and questions for stories that failed Gate 1.
It only proposes; the tester accepts, edits or rejects at Gate 1."""

from __future__ import annotations

from typing import Any

from ..schemas import Requirement, ReviewResult, Rewrite
from .base import ToolAgent
from .review import STORY_FIELDS


class RewriteAgent(ToolAgent):
    name = "rewrite"
    plan = ["retrieve_glossary", "rewrite_story"]
    max_steps = 5

    def __init__(self, llm, store=None, log=None, mode: str = "efficient"):
        super().__init__(llm, log, mode)
        self.store = store

    def tools(self):
        def retrieve_glossary() -> list[dict[str, Any]]:
            if self.store is None:
                return []
            hits = self.store.search("domain_docs", f"{self.req.title} {self.req.goal}", k=3)
            return [{"id": h["id"], "source": h["source"], "text": h["text"]} for h in hits]

        def rewrite_story() -> dict[str, Any]:
            return self.llm.complete_json(
                "rewrite.story",
                {
                    "story": self.req.model_dump(include=STORY_FIELDS),
                    "findings": [f.model_dump(mode="json") for f in self.review.findings],
                    "glossary": self.last("retrieve_glossary", []),
                },
            )

        return {"retrieve_glossary": retrieve_glossary, "rewrite_story": rewrite_story}

    def rewrite(self, req: Requirement, review: ReviewResult) -> Rewrite:
        self.req, self.review = req, review
        self.loop({"story_id": req.id, "task": "propose testable criteria"})
        out = self.last("rewrite_story") or {}
        return Rewrite(
            req_id=req.id,
            proposed_criteria=out.get("proposed_criteria", []),
            questions=out.get("questions", []),
        )
