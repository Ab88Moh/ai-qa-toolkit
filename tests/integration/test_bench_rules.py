"""Integration tests for the benchmark rules: missing setups are skipped, slow candidates run once and are
reused on a noise re-run, and the GitHub Actions candidate times the small bench pipeline, not the CI."""

import time

import httpx

from aiqa.bench import gh_actions, runner
from aiqa.bench.groups import GROUPS, Candidate


def reasons(res):
    return {s["tool"]: s["reason"] for s in res["skipped"]}


def test_candidates_without_setup_files_are_skipped_not_scored(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    res = runner.run_group("ci_cd", repetitions=1, include_experimental=True)
    r = reasons(res)
    assert res["measured"] == []
    assert "jenkins.yml not found" in r["jenkins"] and "gitlab.yml not found" in r["gitlab-runner"]
    assert "GITHUB_TOKEN" in r["github-actions"]


def test_ui_candidates_need_their_test_folders():
    r = reasons(runner.run_group("test_automation", repetitions=1, include_experimental=True))
    assert "ui_playwright not found" in r["playwright"] and "cypress.config.js not found" in r["cypress"]


def test_slow_candidates_have_fixed_repetitions():
    assert next(c for c in GROUPS["ci_cd"]["candidates"] if c.tool == "github-actions").repetitions == 1
    assert all(c.repetitions == 1 for c in GROUPS["llm_models"]["candidates"])


def test_fixed_candidates_run_once_and_are_reused(monkeypatch):
    calls = []

    def fake_run(c, timeout=900):
        calls.append(c.tool)
        return {"seconds": 1.0, "cpu_seconds": 0.1, "peak_mb": 10.0, "rc": 0, "stdout": "", "stderr": ""}

    monkeypatch.setattr(runner, "run_once", fake_run)
    monkeypatch.setitem(
        GROUPS,
        "demo",
        {
            "task": "t",
            "truth": "exit",
            "candidates": [
                Candidate("slow", ["x"], "exit_code", repetitions=1),
                Candidate("fast", ["x"], "exit_code"),
            ],
        },
    )
    first = runner.run_group("demo", repetitions=3)
    assert calls.count("slow") == 1 and calls.count("fast") == 3
    calls.clear()
    second = runner.run_group("demo", repetitions=5, keep=first["measured"])
    assert "slow" not in calls and calls.count("fast") == 5
    assert next(m for m in second["measured"] if m["tool"] == "slow") is first["measured"][0]


def test_github_candidate_times_bench_pipeline_not_ci(monkeypatch):
    urls = []

    class R:
        def __init__(self, data=None):
            self.data = data

        def raise_for_status(self):
            pass

        def json(self):
            return self.data

    def post(url, **kw):
        urls.append(url)
        return R()

    def get(url, **kw):
        urls.append(url)
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        return R(
            {
                "workflow_runs": [
                    {"created_at": now, "status": "completed", "conclusion": "success", "html_url": "u"}
                ]
            }
        )

    monkeypatch.setenv("GITHUB_REPOSITORY", "me/repo")
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    assert gh_actions.main() == 0
    assert all("/workflows/bench-pipeline.yml/" in u for u in urls) and not any("ci.yml" in u for u in urls)


def test_single_candidate_gives_no_ranking(monkeypatch, settings):
    from aiqa.agents.tool_selection import ToolSelectionAgent
    from aiqa.llm.mock import MockLLM

    def fake_run(c, timeout=900):
        return {"seconds": 2.0, "cpu_seconds": 0.2, "peak_mb": 20.0, "rc": 0, "stdout": "", "stderr": ""}

    monkeypatch.setattr(runner, "run_once", fake_run)
    monkeypatch.setitem(
        GROUPS,
        "solo",
        {
            "task": "t",
            "truth": "exit",
            "candidates": [
                Candidate("only-tool", ["x"], "exit_code"),
                Candidate("missing", ["x"], "exit_code", needs=["file:nope.yml"]),
            ],
        },
    )
    res = ToolSelectionAgent(MockLLM(), settings).select("solo")
    assert res["comparison"] is False and res["ranking"] == [] and res["recommendation"] is None
    assert "no comparison possible" in res["explanation"] and res["measured"][0]["tool"] == "only-tool"
    assert res["skipped"][0]["tool"] == "missing"
