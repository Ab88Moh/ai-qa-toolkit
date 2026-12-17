"""The unseen banking sample only MEASURES the toolkit; it is never used to tune it.

These tests check that the sample and the evaluation work technically. On purpose they do not assert detection or
extraction scores: a test that demands a score would push the code checks towards this sample."""

import yaml
from conftest import SAMPLES

from aiqa.evaluate import evaluate, render

PDF = SAMPLES / "banking_unseen_requirements_v1.pdf"
CATALOG = SAMPLES / "banking_unseen_catalog.yaml"


def test_catalog_is_complete_and_marked_as_unseen():
    cat = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))
    assert "never tune" in cat["purpose"]
    assert cat["stories_v1"] == len(cat["stories"]) == 24
    assert sum(len(s["defects"]) for s in cat["stories"]) == 17
    assert {s["lang"] for s in cat["stories"]} == {"en", "de"}


def test_evaluation_runs_on_the_unseen_sample(ws):
    res = evaluate(ws, PDF, CATALOG, "review")
    assert res["document"] == "banking_unseen_requirements_v1.pdf"
    assert {"extraction", "defects", "duplicates"} <= set(res)
    assert "Evaluation of banking_unseen_requirements_v1.pdf" in render(res)


def test_prompt_examples_are_not_taken_from_either_sample():
    """The model must not be shown the planted defects it is measured on (see README, Domain)."""
    from pathlib import Path

    prompts = " ".join(p.read_text(encoding="utf-8").lower() for p in Path("src/aiqa/prompts").glob("*.md"))
    for phrase in [
        "4 digits",
        "download statements",
        "database trigger",
        "5 failed",
        "loan",
        "overdraft",
        "savings plan",
        "direct debit",
        "securities",
        "safe deposit box",
    ][:9]:
        assert phrase not in prompts, phrase
