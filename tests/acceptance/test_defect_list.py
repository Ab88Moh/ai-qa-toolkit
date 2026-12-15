"""docs/PLANTED-DEFECTS.md is generated from the answer keys; it must not drift from them."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "samples"))

import make_defect_list  # noqa: E402


def test_planted_defect_list_matches_the_answer_keys():
    doc = (ROOT / "docs" / "PLANTED-DEFECTS.md").read_text(encoding="utf-8")
    assert doc == make_defect_list.render(), "run: python samples/make_defect_list.py"
    assert "**21 in 32 stories**" in doc and "**18 in 25 stories**" in doc
