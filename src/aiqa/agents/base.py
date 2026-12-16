"""A small tool-using agent loop: pick the next tool, run it, look at the result, decide again.

Two decision modes (aiqa.yaml → agents.decide_mode):
  efficient (default)  code follows the agent's standard order and asks the LLM only where there is a real
                       choice (for example which test techniques fit a story). Far fewer LLM calls, which
                       matters for small models on a CPU.
  full                 the LLM decides every step ("agent.decide"), the classic agent loop.

Guardrails in both modes: only listed tools can run, unknown actions are reported back, the loop stops at
max_steps, and every step is logged (agent, tool, reason, time, tokens).
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

from ..llm import LLM, LLMError
from ..llm.mock import agent_decide
from ..schemas import AgentStep

Logger = Callable[[AgentStep], None]
Policy = Callable[[dict[str, Any]], dict[str, Any]]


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
    plan_why: dict[str, str] = {}  # reason per standard step, shown in the log
    max_steps = 12
    code_policy: Policy | None = staticmethod(
        agent_decide
    )  # used in efficient mode; None = always ask the LLM

    def __init__(self, llm: LLM, log: Logger | None = None, mode: str = "efficient"):
        self.llm = llm
        self.log = log or (lambda step: None)
        self.mode = mode
        self.history: list[dict[str, Any]] = []

    def tools(self) -> dict[str, Callable[..., Any]]:
        raise NotImplementedError

    def last(self, action: str, default: Any = None) -> Any:
        """Latest result of a tool in the current loop."""
        for h in reversed(self.history):
            if h["action"] == action:
                return h["result"]
        return default

    def ask(self, task: str, payload: dict[str, Any], default: dict[str, Any], **kw: Any) -> dict[str, Any]:
        """One model call. If it fails (timeout, network, broken answer), log it and return `default`, so one failed
        call does not stop the whole run; the evaluation and the run monitor show the failed calls."""
        try:
            return self.llm.complete_json(task, payload, **kw)
        except LLMError as e:
            self.log(AgentStep(agent=self.name, action="llm_failed", summary=f"{task}: {str(e)[:160]}"))
            return dict(default)

    def call(
        self,
        tools: dict[str, Callable[..., Any]],
        action: str,
        args: dict[str, Any] | None = None,
        why: str = "",
        tokens_before: int | None = None,
    ) -> Any:
        """Run one tool (or report an unknown one), record it in the history and the log."""
        args = args or {}
        before = self.llm.usage.tokens if tokens_before is None else tokens_before
        t0 = time.perf_counter()
        if action not in tools:
            result: Any = {"error": f"unknown tool '{action}'. Use one of {list(tools)} or finish."}
        else:
            try:
                result = tools[action](**args)
            except TypeError as e:  # the model passed wrong arguments
                result = {"error": str(e)}
        self.history.append({"action": action, "args": args, "result": result, "why": why})
        self.log(
            AgentStep(
                agent=self.name,
                action=action,
                args=args,
                summary=why,
                ms=int((time.perf_counter() - t0) * 1000),
                tokens=self.llm.usage.tokens - before,
            )
        )
        return result

    def loop(self, goal: dict[str, Any], extra: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        tools = self.tools()
        self.history = []
        for _ in range(self.max_steps):
            payload = {
                "agent": self.name,
                "goal": goal,
                "tools": list(tools),
                "suggested_order": self.plan,
                "history": [{"action": h["action"], "result": summarize(h["result"])} for h in self.history],
                **(extra or {}),
            }
            before = self.llm.usage.tokens
            if self.mode == "efficient" and self.code_policy is not None:
                d = self.code_policy(payload)
                if d.get("action") in self.plan_why:  # the standard order, with the reason for each step
                    d = {**d, "why": self.plan_why[d["action"]]}
            else:
                d = self.llm.complete_json(self.decide_task, payload, temperature=0.0)
            action = d.get("action", "finish")
            if action == "finish":
                break
            self.call(tools, action, d.get("args") or {}, d.get("why", ""), before)
        return self.history


def results(history: list[dict[str, Any]]) -> dict[str, Any]:
    """Last result of every tool, by name."""
    return {h["action"]: h["result"] for h in history}
