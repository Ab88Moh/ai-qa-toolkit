"""Integration tests: real benchmark runs (skipped if the tools are not installed)."""

import shutil

import pytest

from aiqa.bench import runner


@pytest.mark.skipif(not (shutil.which("ruff") and shutil.which("pylint")), reason="ruff and pylint needed")
def test_static_analysis_group_measures_both_tools():
    res = runner.run_group("static_analysis", repetitions=1)
    tools = {m["tool"]: m["raw"] for m in res["measured"]}
    assert set(tools) == {"ruff", "pylint"}
    assert tools["ruff"]["quality_detail"]["planted"] == 8 and tools["ruff"]["quality"] > 0
    assert any(s["tool"] == "sonarqube" for s in res["skipped"])
    assert (
        runner.score(res["measured"], {"quality": 0.4, "speed": 0.25, "cost": 0.2, "effort": 0.15})[0][
            "total"
        ]
        > 0
    )


def test_test_automation_pytest_finds_planted_bugs():
    res = runner.run_group("test_automation", repetitions=1)
    pt = next(m for m in res["measured"] if m["tool"] == "pytest")
    assert pt["raw"]["quality_detail"]["found"] == 3
