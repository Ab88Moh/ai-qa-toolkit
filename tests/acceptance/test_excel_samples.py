"""The Excel samples carry the same stories as the PDFs, as a backlog export would (one row per story)."""

import pytest
from conftest import SAMPLES

from aiqa.adapters import read_excel
from aiqa.llm.mock import MockLLM


@pytest.mark.parametrize(
    ("name", "v1", "v2"),
    [("requirements", 6, 6), ("banking_requirements", 32, 33), ("body_requirements", 25, 26)],
)
def test_excel_samples_have_all_stories_with_stable_ids(name, v1, v2):
    r1, mapping = read_excel(SAMPLES / f"{name}_v1.xlsx", MockLLM())
    r2, _ = read_excel(SAMPLES / f"{name}_v2.xlsx", MockLLM())
    assert len(r1) == v1 and len(r2) == v2
    assert set(mapping.values()) >= {"id", "title", "role", "goal", "benefit", "acceptance_criteria"}
    assert not any(r.generated_id for r in r1 + r2)
    kept = {r.id for r in r1} & {r.id for r in r2}
    assert len(kept) >= v1 - 3  # unchanged and changed stories keep their ID in version 2


def test_shall_requirements_and_german_stories_are_split_into_columns():
    reqs = {r.id: r for r in read_excel(SAMPLES / "body_requirements_v1.xlsx", MockLLM())[0]}
    assert reqs["BCM-WIN-07"].role == "" and reqs["BCM-WIN-07"].goal.startswith("The window lifter shall")
    assert reqs["BCM-03"].role == "Fahrer" and reqs["BCM-03"].benefit.startswith("die Batterie")
