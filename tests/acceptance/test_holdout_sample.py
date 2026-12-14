"""The hold-out sample (vehicle body functions) only MEASURES the toolkit; it is never used to tune it.

These tests check that the sample and the evaluation work technically. On purpose they do not assert detection
or extraction scores: a test that demands a score would push the code checks towards this sample and turn it into
a second tuning set."""

import yaml
from conftest import SAMPLES

from aiqa.evaluate import evaluate, render

V1, V2 = SAMPLES / "body_requirements_v1.pdf", SAMPLES / "body_requirements_v2.pdf"
CATALOG = SAMPLES / "body_catalog.yaml"


def test_catalog_is_complete_and_marked_as_holdout():
    cat = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))
    assert "never tune" in cat["purpose"]
    assert cat["stories_v1"] == len(cat["stories"]) == 25
    assert sum(len(s["defects"]) for s in cat["stories"]) == 18
    assert {s["lang"] for s in cat["stories"]} == {"en", "de"}


def test_evaluation_runs_on_the_holdout_sample(ws):
    res = evaluate(ws, V1, CATALOG, "review", V2)
    assert res["document"] == "body_requirements_v1.pdf"
    assert {"extraction", "defects", "duplicates", "impact"} <= set(res)
    assert "Evaluation of body_requirements_v1.pdf" in render(res)
    # the evaluation must read the duplicate pairs of any sample (it once only knew banking keys like S08)
    # (with the mock, V14 is not extracted, so only the V09/V11 pair can be measured)
    assert "V09 V11" in [x["pair"] for x in res["duplicates"]["duplicate_pairs"]]
