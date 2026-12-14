"""Provider-independent LLM interface. Every call asks for JSON and returns a dict."""

from __future__ import annotations

import json
import re
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from importlib import resources
from typing import Any


class LLMError(RuntimeError):
    pass


@dataclass
class Usage:
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    seconds: float = 0.0
    by_task: dict[str, int] = field(default_factory=dict)

    @property
    def tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


def load_prompt(task: str) -> str:
    """Prompt templates live in aiqa/prompts/<task>.md and are versioned with the code."""
    name = task.replace(".", "_") + ".md"
    try:
        return resources.files("aiqa.prompts").joinpath(name).read_text(encoding="utf-8")
    except FileNotFoundError:
        return "You are a precise assistant for software testing. Answer with JSON only."


def parse_json(text: str) -> dict[str, Any]:
    """Parse a model answer, tolerating ```json fences and text around the object."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1)
    try:
        val = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise LLMError(f"model did not return JSON: {text[:200]}") from None
        val = json.loads(m.group(0))
    if not isinstance(val, dict):
        raise LLMError("model returned JSON that is not an object")
    return val


class LLM(ABC):
    name = "base"

    def __init__(self, model: str = "", temperature: float = 0.2):
        self.model = model
        self.temperature = temperature
        self.usage = Usage()
        self.slow_s = 60.0  # calls slower than this are reported through on_slow
        self.on_slow: Callable[[str], None] = lambda msg: None

    def complete_json(
        self, task: str, payload: dict[str, Any], temperature: float | None = None
    ) -> dict[str, Any]:
        """Run one task. `task` selects the prompt template, `payload` is sent as JSON."""
        system = load_prompt(task)
        user = json.dumps(payload, ensure_ascii=False, default=str)
        t0 = time.perf_counter()
        last: Exception | None = None
        for _ in range(2):  # one retry if the model breaks the JSON format
            try:
                out, p_tok, c_tok = self._call(task, system, user, payload, temperature)
                break
            except (LLMError, json.JSONDecodeError) as e:
                last = e
        else:
            raise LLMError(f"{self.name}: task {task} failed: {last}")
        u = self.usage
        u.calls += 1
        u.prompt_tokens += p_tok
        u.completion_tokens += c_tok
        u.seconds += time.perf_counter() - t0
        u.by_task[task] = u.by_task.get(task, 0) + p_tok + c_tok
        took = time.perf_counter() - t0
        if took >= self.slow_s:
            self.on_slow(f"slow call: {task} took {took:.0f} s, answer {c_tok} tokens")
        return out

    @abstractmethod
    def _call(
        self, task: str, system: str, user: str, payload: dict[str, Any], temperature: float | None
    ) -> tuple[dict[str, Any], int, int]:
        """Return (json, prompt_tokens, completion_tokens)."""
