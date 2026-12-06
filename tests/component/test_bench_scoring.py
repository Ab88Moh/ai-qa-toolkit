"""Component tests: benchmark scoring and needs detection."""

from aiqa.bench.groups import Candidate
from aiqa.bench.runner import missing_needs, quality, score

W = {"quality": 0.4, "speed": 0.25, "cost": 0.2, "effort": 0.15}


def raw(seconds, quality_, mem=50.0, steps=1, cfg=0):
    return {
        "seconds": seconds,
        "cost_usd": seconds / 1000,
        "peak_mb": mem,
        "setup_steps": steps,
        "config_lines_plus1": cfg + 1,
        "quality": quality_,
    }


def test_best_tool_gets_100_and_weights_apply():
    r = score([{"tool": "a", "raw": raw(1, 100)}, {"tool": "b", "raw": raw(2, 50)}], W)
    assert r[0]["tool"] == "a" and r[0]["total"] == 100.0
    b = r[1]["scores"]
    assert b["speed"] == 50.0 and b["quality"] == 50
    assert r[1]["total"] == round(0.4 * 50 + 0.25 * 50 + 0.2 * 50 + 0.15 * 100, 1)


def test_quality_beats_speed_with_default_weights():
    r = score([{"tool": "fast", "raw": raw(1, 40)}, {"tool": "good", "raw": raw(1.5, 100)}], W)
    assert r[0]["tool"] == "good"


def test_missing_needs_reported():
    c = Candidate(
        "x", ["x"], "exit_code", needs=["cmd:definitely-not-installed", "python:no_such_module_xyz"]
    )
    assert len(missing_needs(c)) == 2


def test_quality_parsers():
    c = Candidate("p", [], "pytest_summary")
    assert quality(c, {"stdout": "2 failed, 4 passed", "stderr": "", "rc": 1})["found"] == 2
    c = Candidate("r", [], "robot_summary")
    assert quality(c, {"stdout": "6 tests, 3 passed, 3 failed", "stderr": "", "rc": 1})["score"] == 100
    c = Candidate("e", [], "exit_code")
    assert quality(c, {"stdout": "", "stderr": "", "rc": 0})["score"] == 100
