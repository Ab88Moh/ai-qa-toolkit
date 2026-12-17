"""Shared fixtures. Tests run offline: mock LLM, hash embedder, Qdrant in memory."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from aiqa.adapters import read_pdf
from aiqa.config import Settings
from aiqa.llm.mock import MockLLM
from aiqa.rag import KnowledgeStore
from aiqa.rag.embed import HashEmbedder
from aiqa.rag.ingest import index_requirements, ingest_knowledge
from aiqa.workspace import Workspace

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"


@pytest.fixture
def settings(tmp_path) -> Settings:
    s = Settings()
    s.embedding.provider = "hash"
    s.qdrant.path = ":memory:"
    s.paths.data = str(tmp_path / "data")
    s.paths.reports = str(tmp_path / "reports")
    s.paths.knowledge = str(tmp_path / "knowledge")
    shutil.copytree(ROOT / "knowledge" / "samples", tmp_path / "knowledge" / "samples")
    return s


@pytest.fixture
def llm() -> MockLLM:
    return MockLLM()


@pytest.fixture
def store(settings) -> KnowledgeStore:
    st = KnowledgeStore(settings, embedder=HashEmbedder())
    ingest_knowledge(st, settings.paths.knowledge, Path(settings.paths.data) / "manifest.json")
    return st


@pytest.fixture(scope="session")
def reqs_v1():
    return read_pdf(SAMPLES / "banking_requirements_v1.pdf", MockLLM())


@pytest.fixture
def indexed(store, reqs_v1):
    index_requirements(store, [r.model_copy(deep=True) for r in reqs_v1])
    return store


@pytest.fixture
def ws(settings, llm, store) -> Workspace:
    return Workspace(settings, llm, store)


def by_title(reqs, title):
    return next(r for r in reqs if r.title == title)
