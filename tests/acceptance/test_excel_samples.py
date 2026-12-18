"""The Excel samples carry the same stories as the PDFs, as a backlog export would (one row per story)."""

import pytest
from conftest import SAMPLES

from aiqa.adapters import read_excel
from aiqa.llm.mock import MockLLM


@pytest.mark.parametrize(
    ("name", "v1", "v2"),
    [("banking_requirements", 32, 33)],
)
def test_excel_samples_have_all_stories_with_stable_ids(name, v1, v2):
    r1, mapping = read_excel(SAMPLES / f"{name}_v1.xlsx", MockLLM())
    r2, _ = read_excel(SAMPLES / f"{name}_v2.xlsx", MockLLM())
    assert len(r1) == v1 and len(r2) == v2
    assert set(mapping.values()) >= {"id", "title", "role", "goal", "benefit", "acceptance_criteria"}
    assert not any(r.generated_id for r in r1 + r2)
    kept = {r.id for r in r1} & {r.id for r in r2}
    assert len(kept) >= v1 - 3  # unchanged and changed stories keep their ID in version 2


def test_unseen_excel_sample_has_all_stories():
    reqs, _ = read_excel(SAMPLES / "banking_unseen_requirements_v1.xlsx", MockLLM())
    assert len(reqs) == 24 and not any(r.generated_id for r in reqs)


def test_shall_requirements_and_german_stories_are_split_into_columns():
    reqs = {r.id: r for r in read_excel(SAMPLES / "banking_unseen_requirements_v1.xlsx", MockLLM())[0]}
    assert reqs["BKU-09"].role == "" and reqs["BKU-09"].goal.startswith("The portal shall store")
    assert reqs["BKU-03"].role == "Kunde" and reqs["BKU-03"].benefit.startswith("ich weiß")
    assert reqs["INV-310"].title == "Securities order"


@pytest.mark.parametrize(
    ("xlsx", "catalog"),
    [
        ("banking_requirements_v1.xlsx", "banking_catalog.yaml"),
        ("banking_unseen_requirements_v1.xlsx", "banking_unseen_catalog.yaml"),
    ],
)
def test_excel_import_matches_the_answer_key(xlsx, catalog):
    """Same criteria count as the answer key, and only stories without goal or criteria are incomplete:
    a missing role or benefit is a minor review finding, as in the PDF import (it made 7 stories fail Gate 1)."""
    import yaml

    key = {s["title"]: s for s in yaml.safe_load((SAMPLES / catalog).read_text(encoding="utf-8"))["stories"]}
    for r in read_excel(SAMPLES / xlsx, MockLLM())[0]:
        s = key[r.title]
        assert len(r.acceptance_criteria) == len(s.get("ac") or []), r.title
        no_ac = any(d["type"] == "missing_ac" for d in s.get("defects") or [])
        assert (r.status == "incomplete") == no_ac, r.title


def test_semicolon_splits_criteria_only_in_a_one_line_cell():
    from aiqa.adapters.excel import _split

    assert _split("A is shown; B is saved; C is sent") == ["A is shown", "B is saved", "C is sent"]
    assert _split("Login works\nThe amount is at least 1 EUR; more than 2 decimals are rejected") == [
        "Login works",
        "The amount is at least 1 EUR; more than 2 decimals are rejected",
    ]
    assert _split("• A; with a note\n• B") == ["A; with a note", "B"]
