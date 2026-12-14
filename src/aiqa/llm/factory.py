"""Create the configured LLM provider."""

from __future__ import annotations

from ..config import Settings
from .base import LLM


def make_llm(settings: Settings) -> LLM:
    c = settings.llm
    if c.provider == "mock":
        from .mock import MockLLM

        return MockLLM()
    if c.provider == "ollama":
        from .ollama import OllamaLLM

        return OllamaLLM(c.model, c.ollama_url, c.temperature, c.timeout_s, c.max_tokens)
    if c.provider == "openai":
        from .openai_client import OpenAILLM

        return OpenAILLM(c.model if c.model.startswith("gpt") else "gpt-4o-mini", c.temperature)
    if c.provider == "anthropic":
        from .anthropic_client import AnthropicLLM

        return AnthropicLLM(c.model if c.model.startswith("claude") else "claude-haiku-5-5", c.temperature)
    raise ValueError(f"unknown LLM provider: {c.provider}")
