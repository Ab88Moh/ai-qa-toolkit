"""Ollama provider: local models over HTTP, JSON mode."""

from __future__ import annotations

from typing import Any

import httpx

from .base import LLM, LLMError, parse_json


class OllamaLLM(LLM):
    name = "ollama"

    def __init__(
        self,
        model: str,
        url: str = "http://localhost:11434",
        temperature: float = 0.2,
        timeout_s: int = 300,
        max_tokens: int = 2048,
    ):
        super().__init__(model, temperature)
        self.url = url.rstrip("/")
        self.timeout = timeout_s
        self.max_tokens = max_tokens

    def _call(self, task, system, user, payload, temperature) -> tuple[dict[str, Any], int, int]:
        body = {
            "model": self.model,
            "stream": False,
            "format": "json",
            "options": {
                "temperature": self.temperature if temperature is None else temperature,
                "num_predict": self.max_tokens,  # an endless answer is cut off; the JSON check then asks once more
            },
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        try:
            r = httpx.post(f"{self.url}/api/chat", json=body, timeout=self.timeout)
            r.raise_for_status()
        except httpx.HTTPError as e:
            raise LLMError(f"Ollama not reachable at {self.url}: {e}") from e
        data = r.json()
        return (
            parse_json(data["message"]["content"]),
            data.get("prompt_eval_count", 0),
            data.get("eval_count", 0),
        )
