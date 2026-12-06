"""A small tool-using agent loop: the LLM picks the next tool, sees the result, and decides again.

Guardrails: only listed tools can run, unknown actions are reported back to the model,
and the loop stops at max_steps. Every step is logged (agent, tool, arguments, time, tokens).
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

from ..llm import LLM
from ..schemas import AgentStep

Logger = Callable[[AgentStep], None]


def summarize(result: Any, limit: int = 1200) -> Any:
    """Keep the history short for small local models: large lists become counts."""
    if isinstance(result, dict) and isinstance(result.get("cases"), list):
        return {"cases": len(result["cases"]), **{k: v for k, v in result.items() if k != "cases"}}
    if isinstance(result, list):
        return {"items": len(result), "first": summarize(result[0]) if result else None}
    text = json.dumps(result, ensure_ascii=False, default=str)
    return result if len(text) <= limit else {"truncated": text[:limit]}


class ToolAgent:
    name = "agent"
    decide_task = "agent.decide"
    plan: list[str] = []
    max_steps = 12

    def __init__(self, llm: LLM, log: Logger | None = None):
        self.llm = llm
        self.log = log or (lambda step: None)

    def tools(self) -> dict[str, Callable[..., Any]]:
        raise NotImplementedError

    def last(self, action: str, default: Any = None) -> Any:
        """Latest result of a tool in the current loop."""
        for h in reversed(getattr(self, "history", [])):
            if h["action"] == action:
                return h["result"]
        return default

    def loop(self, goal: dict[str, Any], extra: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        tools = self.tools()
        history: list[dict[str, Any]] = []
        self.history = history  # tools can read earlier results through self.last()
        for _ in range(self.max_steps):
            payload = {
                "agent": self.name,
                "goal": goal,
                "tools": list(tools),
                "suggested_order": self.plan,
                "history": [{"action": h["action"], "result": summarize(h["result"])} for h in history],
                **(extra or {}),
            }
            before = self.llm.usage.tokens
            d = self.llm.complete_json(self.decide_task, payload, temperature=0.0)
            action, args = d.get("action", "finish"), d.get("args") or {}
            if action == "finish":
                break
            t0 = time.perf_counter()
            if action not in tools:
                result: Any = {"error": f"unknown tool '{action}'. Use one of {list(tools)} or finish."}
            else:
                try:
                    result = tools[action](**args)
                except TypeError as e:  # the model passed wrong arguments
                    result = {"error": str(e)}
            history.append({"action": action, "args": args, "result": result, "why": d.get("why", "")})
            self.log(
                AgentStep(
                    agent=self.name,
                    action=action,
                    args=args,
                    summary=d.get("why", ""),
                    ms=int((time.perf_counter() - t0) * 1000),
                    tokens=self.llm.usage.tokens - before,
                )
            )
        return history


def results(history: list[dict[str, Any]]) -> dict[str, Any]:
    """Last result of every tool, by name."""
    return {h["action"]: h["result"] for h in history}
