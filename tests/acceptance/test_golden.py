"""Acceptance tests: golden expectations a tester would check by hand."""

from pathlib import Path

import pytest
from conftest import ROOT, SAMPLES, by_title

from aiqa.agents.test_design import TestDesignAgent
from aiqa.rag.evaluate import evaluate


def bva_values(cases):
    return sorted(c.inputs["value"] for c in cases if c.technique == "boundary_value_analysis")


def test_golden_boundaries(llm, store, reqs_v1):
    agent = TestDesignAgent(llm, store)
    assert bva_values(agent.design(by_title(reqs_v1, "Password rules"))[0]) == [7, 8, 64, 65]
    assert bva_values(agent.design(by_title(reqs_v1, "Account lockout"))[0])[:2] == [2, 3]
    assert {0, 5000, 5000.01} <= set(bva_values(agent.design(by_title(reqs_v1, "Überweisungslimit"))[0]))


def test_golden_rag_queries(ws):
    res = evaluate(
        ws, ROOT / "tests" / "golden" / "rag_queries.yaml", SAMPLES / "banking_requirements_v1.pdf"
    )
    assert res["recall_by_kind"]["en"] >= 0.9 and res["recall_by_kind"]["de"] >= 0.9
    assert res["mrr"] >= ws.settings.rag.min_mrr


@pytest.mark.model
def test_cross_language_with_real_model(settings, tmp_path):
    """Needs the multilingual embedding model (downloaded from Hugging Face). Runs in CI and Codespaces."""
    from aiqa.workspace import Workspace

    settings.embedding.provider = "fastembed"
    res = evaluate(
        Workspace(settings),
        ROOT / "tests" / "golden" / "rag_queries.yaml",
        SAMPLES / "banking_requirements_v1.pdf",
    )
    assert res["recall_by_kind"]["cross"] >= 0.8 and res["recall_at_5"] >= settings.rag.min_recall_at_5
    assert Path(tmp_path).exists()
