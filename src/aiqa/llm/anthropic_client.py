"""Optional Anthropic provider. Used only if AIQA_PROVIDER=anthropic and ANTHROPIC_API_KEY is set."""

from __future__ import annotations

from .base import LLM, parse_json


class AnthropicLLM(LLM):
    name = "anthropic"

    def __init__(self, model: str = "claude-haiku-5-5", temperature: float = 0.2):
        super().__init__(model, temperature)
        import anthropic  # optional dependency: pip install .[anthropic]

        self.client = anthropic.Anthropic()

    def _call(self, task, system, user, payload, temperature):
        r = self.client.messages.create(
            model=self.model,
            max_tokens=4096,
            temperature=self.temperature if temperature is None else temperature,
            system=system + "\nReturn one JSON object and nothing else.",
            messages=[{"role": "user", "content": user}],
        )
        text = "".join(b.text for b in r.content if getattr(b, "type", "") == "text")
        return parse_json(text), r.usage.input_tokens, r.usage.output_tokens
