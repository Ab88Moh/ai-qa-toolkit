"""Acceptance tests on the extended sample (32 stories with planted errors) against its answer key.

Asserted: what code and the rule-based mock are designed to handle (extraction pitfalls, rule-layer and mock-layer
defects, impact analysis). Measured only: defects that need a real model or the multilingual embedding model;
`aiqa evaluate` reports them, and the model test below checks the duplicate search with the real model."""

import importlib.util
from pathlib import Path

import pytest
import yaml
from conftest import ROOT, SAMPLES

from aiqa.adapters import read_pdf
from aiqa.agents.review import ReviewAgent
from aiqa.evaluate import evaluate, render
from aiqa.llm.mock import MockLLM
from aiqa.rag.ingest import index_requirements

CATALOG = SAMPLES / "banking_catalog.yaml"
V1, V2 = SAMPLES / "banking_requirements_v1.pdf", SAMPLES / "banking_requirements_v2.pdf"


@pytest.fixture(scope="module")
def review_result(tmp_path_factory):
    from aiqa.config import Settings
    from aiqa.workspace import Workspace

    s = Settings()
    s.embedding.provider, s.qdrant.path = "hash", ":memory:"
    s.paths.data = str(tmp_path_factory.mktemp("eval"))
    return evaluate(Workspace(s, MockLLM()), V1, CATALOG, "review", V2)


def test_answer_key_matches_the_generator():
    spec = importlib.util.spec_from_file_location("gen", SAMPLES / "make_banking_samples.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    assert yaml.safe_load(CATALOG.read_text(encoding="utf-8")) == yaml.safe_load(
        yaml.safe_dump(gen.catalog(), allow_unicode=True, sort_keys=False)
    ), "banking_catalog.yaml was edited by hand or not regenerated"


def test_every_story_extracted_despite_pdf_pitfalls(review_result):
    e = review_result["extraction"]
    assert (e["expected"], e["matched"], e["extracted"]) == (32, 32, 32)
    assert e["missing"] == [] and e["extra"] == []
    assert e["criteria_count_wrong"] == []  # table, page break, (cid:127) bullets, mixed bullet symbols
    assert e["header_footer_in_criteria"] == [] and e["explicit_ids_kept"]


def test_all_rule_layer_defects_are_found(review_result):
    assert review_result["defects"]["by_expected_layer"]["rules"] == "14/14"
    rows = review_result["defects"]["rows"]
    assert all(r["found"] and r["found_by"] == "rules" for r in rows if r["expected_layer"] == "rules")


def test_duplicate_calibration_is_reported(review_result):
    d = review_result["duplicates"]
    assert {x["pair"] for x in d["duplicate_pairs"]} == {"S08 S31", "S19 S20"}
    assert len(d["most_similar_other_pairs"]) == 3


def test_gate1_for_stories_with_rule_layer_defects(review_result):
    wrong = [r["story"] for r in review_result["defects"]["rows"] if r["defect"].startswith("gate1")]
    assert not set(wrong) & {"S03", "S05", "S07", "S16", "S29"}  # vague, missing criteria, TBD


def test_impact_analysis_of_version_2(review_result):
    i = review_result["impact"]
    assert i["correct"] == "32/32" and i["added_actual"] == i["added_expected"]


def test_report_renders(review_result):
    text = render(review_result)
    assert "defect detection percentage" in text and "Impact analysis v2" in text


def test_full_stage_designs_the_expected_boundaries(ws):
    res = evaluate(ws, V1, CATALOG, "full")
    found, expected = map(int, res["design"]["boundary_coverage"].split("/"))
    # REQ-006 and REQ-014 stop at Gate 1 (policy conflicts), so their boundaries are not designed
    assert expected >= 25 and found / expected >= 0.9


def test_duplicate_search_finds_the_reworded_story(store):
    reqs = read_pdf(V1, MockLLM())
    index_requirements(store, reqs)
    dup = next(r for r in reqs if r.title.startswith("see a list of all my accounts"))
    rv = ReviewAgent(MockLLM(), store, dup_threshold=0.7).review(dup)  # hash embedder: lower threshold
    assert any("Possible duplicate" in f.text and "Account overview" in f.text for f in rv.findings)


@pytest.mark.model
def test_real_embedding_ranks_duplicates_above_unrelated_stories(settings):
    from aiqa.rag import KnowledgeStore

    settings.embedding.provider = "fastembed"
    st = KnowledgeStore(settings)
    reqs = {r.title: r for r in read_pdf(V1, MockLLM())}
    sim = lambda a, b: st.dense_similarity(reqs[a].text(), reqs[b].text())  # noqa: E731
    assert sim("Save payee", "Empfänger speichern") > sim("Save payee", "Card limits")
    assert sim("Account overview", "see a list of all my accounts with their balances") > sim(
        "Account overview", "PIN change"
    )
    assert Path(ROOT).exists()
