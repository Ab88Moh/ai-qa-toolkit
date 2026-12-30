"""Configuration: aiqa.yaml plus a few environment-variable overrides."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field


class LLMCfg(BaseModel):
    provider: str = "mock"
    model: str = "qwen2.5:1.5b"
    ollama_url: str = "http://localhost:11434"
    temperature: float = 0.2
    timeout_s: int = 300
    max_tokens: int = 2048  # longest answer per call; stops a small model that repeats itself endlessly


class EmbeddingCfg(BaseModel):
    provider: str = "fastembed"
    dense_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


class QdrantCfg(BaseModel):
    mode: str = "local"
    path: str = "data/qdrant"
    url: str = "http://localhost:6333"


class RagCfg(BaseModel):
    top_k: int = 5
    chunk_tokens: int = 400
    overlap: float = 0.15
    match_threshold: float = 0.85
    duplicate_threshold: float = 0.65  # candidates for a duplicate; a model call confirms each pair
    min_recall_at_5: float = 0.8
    min_mrr: float = 0.6
    # search page: meaning matches below the minimum, or more than the gap below the best match, are not shown
    search_min_similarity: float = 0.35
    search_max_gap: float = 0.15


class GatesCfg(BaseModel):
    gate1_min_score: int = 70
    gate2_min_judge: float = 4.0
    max_retries: int = 2


class AgentsCfg(BaseModel):
    decide_mode: str = "efficient"  # efficient: LLM only for real choices | full: LLM decides every step
    max_steps_orchestrator: int = 40
    max_tool_calls_design: int = 6
    output_language: str = "auto"


class BenchCfg(BaseModel):
    weights: dict[str, float] = Field(
        default_factory=lambda: {"quality": 0.40, "speed": 0.25, "cost": 0.20, "effort": 0.15}
    )
    repetitions: int = 3
    cpu_minute_rate: float = 0.008
    profile: str = "light"


class PathsCfg(BaseModel):
    data: str = "data"
    knowledge: str = "knowledge"
    reports: str = "reports"


class Settings(BaseModel):
    llm: LLMCfg = Field(default_factory=LLMCfg)
    embedding: EmbeddingCfg = Field(default_factory=EmbeddingCfg)
    qdrant: QdrantCfg = Field(default_factory=QdrantCfg)
    rag: RagCfg = Field(default_factory=RagCfg)
    gates: GatesCfg = Field(default_factory=GatesCfg)
    agents: AgentsCfg = Field(default_factory=AgentsCfg)
    techniques: list[str] = Field(
        default_factory=lambda: [
            "equivalence_partitioning",
            "boundary_value_analysis",
            "decision_table",
            "state_transition",
            "atdd",
        ]
    )
    benchmark: BenchCfg = Field(default_factory=BenchCfg)
    paths: PathsCfg = Field(default_factory=PathsCfg)


_ENV = {
    "AIQA_PROVIDER": ("llm", "provider"),
    "AIQA_MODEL": ("llm", "model"),
    "AIQA_OLLAMA_URL": ("llm", "ollama_url"),
    "AIQA_LLM_TIMEOUT": ("llm", "timeout_s"),
    "AIQA_EMBEDDER": ("embedding", "provider"),
    "AIQA_QDRANT_MODE": ("qdrant", "mode"),
    "AIQA_QDRANT_URL": ("qdrant", "url"),
    "AIQA_DATA": ("paths", "data"),
}


def load_settings(path: str | Path | None = None) -> Settings:
    """Read aiqa.yaml (or the given file), then apply AIQA_* environment variables."""
    raw: dict[str, Any] = {}
    p = Path(path or os.environ.get("AIQA_CONFIG", "aiqa.yaml"))
    if p.exists():
        raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    for env, (section, key) in _ENV.items():
        if os.environ.get(env):
            raw.setdefault(section, {})[key] = os.environ[env]
    s = Settings.model_validate(raw)
    if os.environ.get("AIQA_DATA"):
        s.qdrant.path = str(Path(s.paths.data) / "qdrant")
    return s
