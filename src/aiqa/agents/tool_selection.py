"""Agent 5 · Tool selection: benchmarks interchangeable tools and recommends one (ISTQB FL v4.0, 6.2).
Speed, cost and quality come only from measured runs. Documentation (RAG) only explains the result."""

from __future__ import annotations

from typing import Any

from ..bench import runner
from ..config import Settings
from ..llm.mock import tool_selection_decide
from .base import ToolAgent


def no_comparison(measured: list[dict[str, Any]]) -> str:
    if not measured:
        return "No candidate could be measured: no comparison possible."
    m = measured[0]
    ok = "succeeded" if m["raw"]["quality"] >= 100 else f"quality {m['raw']['quality']}"
    return (
        f"Only 1 candidate measured ({m['tool']}: {m['raw']['seconds']} s, {ok}): no comparison possible. "
        "Relative scores and a ranking need at least 2 measured candidates."
    )


class ToolSelectionAgent(ToolAgent):
    name = "tool_selection"
    decide_task = "tool_selection.decide"
    max_steps = 8
    code_policy = staticmethod(tool_selection_decide)  # benchmark, re-run if noisy, rank, explain

    def __init__(
        self,
        llm,
        settings: Settings,
        store=None,
        log=None,
        include_experimental: bool = False,
        mode: str = "efficient",
    ):
        super().__init__(llm, log, mode)
        self.settings, self.store, self.experimental = settings, store, include_experimental

    def tools(self):
        b = self.settings.benchmark

        def retrieve_tool_docs() -> list[dict[str, Any]]:
            if self.store is None:
                return []
            from ..bench.groups import GROUPS

            names = " ".join(c.tool for c in GROUPS[self.group]["candidates"])
            hits = self.store.search("tool_knowledge", f"{self.group.replace('_', ' ')} {names}", k=8)
            return [
                {"id": h["id"], "tool": h.get("tool", ""), "source": h["source"], "text": h["text"]}
                for h in hits
            ]

        def run_benchmark(extra_repetitions: int = 0) -> dict[str, Any]:
            res = runner.run_group(
                self.group,
                b.repetitions + int(extra_repetitions),
                b.profile,
                b.cpu_minute_rate,
                self.experimental,
                keep=self.result.get("measured"),  # slow candidates (GitHub runs, models) are not run again
            )
            self.result = res
            return {
                "measured": [m["tool"] for m in res["measured"]],
                "skipped": res["skipped"],
                "max_cv": res["max_cv"],
            }

        def rank() -> dict[str, Any]:
            measured = self.result["measured"]
            if len(measured) < 2:  # scores are relative to the best candidate: one candidate is no comparison
                self.ranking = []
                return {"order": [], "note": no_comparison(measured)}
            self.ranking = runner.score(measured, b.weights)
            return {"order": [(r["tool"], r["total"]) for r in self.ranking]}

        def explain() -> dict[str, Any]:
            if not self.ranking:
                return {"explanation": no_comparison(self.result["measured"]), "doc_notes": {}}
            docs = self.last("retrieve_tool_docs", [])
            return self.llm.complete_json(
                "tool_selection.explain", {"group": self.group, "ranking": self.ranking, "docs": docs}
            )

        return {
            "retrieve_tool_docs": retrieve_tool_docs,
            "run_benchmark": run_benchmark,
            "rank": rank,
            "explain": explain,
        }

    def select(self, group: str) -> dict[str, Any]:
        self.group, self.result, self.ranking = group, {"measured": [], "skipped": []}, []
        self.loop({"group": group, "task": "benchmark and recommend"})
        exp = self.last("explain") or {}
        return {
            "group": group,
            "task": self.result.get("task", ""),
            "weights": self.settings.benchmark.weights,
            "ranking": self.ranking,
            "comparison": bool(self.ranking),
            "measured": [{"tool": m["tool"], "raw": m["raw"]} for m in self.result.get("measured", [])],
            "skipped": self.result.get("skipped", []),
            "recommendation": self.ranking[0]["tool"] if self.ranking else None,
            "explanation": exp.get("explanation", ""),
            "doc_notes": exp.get("doc_notes", {}),
            "note": "Scores are measured; documentation is used only to explain them.",
        }
