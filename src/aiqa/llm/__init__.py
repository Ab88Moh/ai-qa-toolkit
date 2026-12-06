"""LLM gateway: one interface, several providers (mock, ollama, openai, anthropic)."""

from .base import LLM, LLMError, Usage
from .factory import make_llm

__all__ = ["LLM", "LLMError", "Usage", "make_llm"]
