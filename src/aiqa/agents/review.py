"""Agent 1 · Review: ISTQB checklist-based static review of one story (FL v4.0, chapter 3)."""

from __future__ import annotations

from typing import Any

from ..gates import SEV_PENALTY, score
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
    plan = ["checklist_review", "retrieve_context", "check_consistency"]
    max_steps = 6

    def __init__(self, llm, store=None, log=None, mode: str = "efficient"):
        super().__init__(llm, log, mode)
        self.store = store
        self.req: Requirement | None = None

    def tools(self):
        r = self.req
        assert r is not None
        story = r.model_dump(include=STORY_FIELDS)

        def checklist_review() -> dict[str, Any]:
            return self.llm.complete_json("review.story", {"story": story})

        def retrieve_context() -> list[dict[str, Any]]:
            if self.store is None:
                return []
            hits = self.store.search("domain_docs", f"{r.title} {r.goal}", k=3)
            return [{"id": h["id"], "source": h["source"], "text": h["text"]} for h in hits]

        def check_consistency() -> dict[str, Any]:
            ctx = self.last("retrieve_context", [])
            if not ctx:
                return {"findings": []}
            return self.llm.complete_json("review.consistency", {"story": story, "context": ctx})

        return {
            "checklist_review": checklist_review,
            "retrieve_context": retrieve_context,
            "check_consistency": check_consistency,
        }

    def review(self, req: Requirement) -> ReviewResult:
        self.req = req
        self.loop({"story_id": req.id, "task": "checklist-based review"})
        raw = (self.last("checklist_review") or {}).get("findings", []) + (
            self.last("check_consistency") or {}
        ).get("findings", [])
        findings: list[Finding] = []
        for f in raw:
            try:
                findings.append(
                    Finding(
                        type=f["type"], severity=f["severity"], text=f["text"], evidence=f.get("evidence", "")
                    )
                )
            except (KeyError, ValueError):
                continue  # ignore malformed findings from a model
        if req.status == "incomplete" and not any(str(f.severity) == "critical" for f in findings):
            findings.append(
                Finding(type="completeness", severity="critical", text="Story is incomplete after import.")
            )
        for f in findings:
            f.penalty = SEV_PENALTY[str(f.severity)]
        return ReviewResult(req_id=req.id, score=score(findings), findings=findings)
