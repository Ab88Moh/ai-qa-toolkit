"""Optional OpenAI provider. Used only if AIQA_PROVIDER=openai and OPENAI_API_KEY is set."""

from __future__ import annotations

from .base import LLM, parse_json


class OpenAILLM(LLM):
    name = "openai"

    def __init__(self, model: str = "gpt-4o-mini", temperature: float = 0.2):
        super().__init__(model, temperature)
        from openai import OpenAI  # optional dependency: pip install .[openai]

        self.client = OpenAI()

    def _call(self, task, system, user, payload, temperature):
        r = self.client.chat.completions.create(
            model=self.model,
            temperature=self.temperature if temperature is None else temperature,
            response_format={"type": "json_object"},
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        )
        u = r.usage
        return parse_json(r.choices[0].message.content or "{}"), u.prompt_tokens, u.completion_tokens
