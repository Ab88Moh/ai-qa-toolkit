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


def _golden():
    import yaml

    return yaml.safe_load((ROOT / "tests" / "golden" / "rag_queries.yaml").read_text(encoding="utf-8"))[
        "queries"
    ]


def test_search_page_shows_only_matching_stories_offline(ws):
    """Offline (hash embedder) only keyword matches are shown: no list of 15 unrelated stories."""
    from aiqa.adapters import read_pdf
    from aiqa.llm.mock import MockLLM
    from aiqa.rag.ingest import index_requirements

    index_requirements(ws.store, read_pdf(SAMPLES / "banking_requirements_v1.pdf", MockLLM()))
    assert ws.search_matches("Kontosperre") == []  # 'Konto' in 'Kontostand' is no match
    hits = ws.search_matches("Tageslimit")
    assert [h["title"] for h in hits] == ["Überweisungslimit"] and hits[0]["match"] == "keyword"
    assert "Password rules" in [h["title"] for h in ws.search_matches("password length")]
    keyword_queries = [g for g in _golden() if g["kind"] != "cross"]
    found = sum(any(h["title"] == g["expect"] for h in ws.search_matches(g["q"])) for g in keyword_queries)
    assert found / len(keyword_queries) >= 0.8, found  # the filter keeps the expected stories


@pytest.mark.model
def test_search_shows_few_relevant_stories_with_real_model(settings):
    """Measured with the real model on the 30 golden queries (sentence relevance, rag.search_min_similarity 0.35,
    rag.search_max_gap 0.15): 29 kept, 24 first, median 4.5 shown. Known miss: 'Kontosperre …' (the model rates
    'Kontostand' higher because of the shared 'Konto')."""
    import statistics

    from aiqa.adapters import read_pdf
    from aiqa.llm.mock import MockLLM
    from aiqa.rag.ingest import index_requirements
    from aiqa.workspace import Workspace

    settings.embedding.provider = "fastembed"
    w = Workspace(settings)
    index_requirements(w.store, read_pdf(SAMPLES / "banking_requirements_v1.pdf", MockLLM()))
    golden = _golden()
    results = {g["q"]: [h["title"] for h in w.search_matches(g["q"])] for g in golden}
    kept = [g["q"] for g in golden if g["expect"] in results[g["q"]]]
    first = [g["q"] for g in golden if results[g["q"]][:1] == [g["expect"]]]
    assert len(kept) / len(golden) >= 0.9, sorted(set(results) - set(kept))
    assert len(first) / len(golden) >= 0.75, sorted(set(results) - set(first))
    assert statistics.median(len(t) for t in results.values()) <= 6  # a few stories, not a list of 15
    for unrelated in ("weather forecast tomorrow", "Pizza bestellen"):
        assert w.search_matches(unrelated) == [], unrelated
    hits = w.search_matches("password must contain a digit")
    assert [h["relevance"] for h in hits] == sorted((h["relevance"] for h in hits), reverse=True)
