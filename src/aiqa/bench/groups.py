"""Tool groups and their candidates. Every candidate gets the same task on the same sample project.

needs: what the machine must have. Candidates whose needs are missing are skipped and reported, never guessed.
  python:<module>  importable Python module     cmd:<name>  executable on PATH
  docker           Docker daemon                ollama      Ollama server reachable
  github           GITHUB_TOKEN and GITHUB_REPOSITORY set (GitHub Actions timing via API)
status: 'ready' (implemented and tested) or 'experimental' (defined, needs its environment in CI or Codespaces)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

SAMPLES = Path(__file__).parent / "samples"


@dataclass
class Candidate:
    tool: str
    cmd: list[str]
    parser: str
    needs: list[str] = field(default_factory=list)
    cwd: str | None = None
    setup_steps: int = 1
    config_lines: int = 0
    status: str = "ready"


STATIC = str(SAMPLES / "static" / "buggy.py")
TA = str(SAMPLES / "testauto")

GROUPS: dict[str, dict] = {
    "static_analysis": {
        "task": "Find the planted defects in samples/static/buggy.py",
        "truth": "static",
        "candidates": [
            Candidate(
                "ruff",
                [
                    "ruff",
                    "check",
                    "--select",
                    "E,F,B",
                    "--output-format",
                    "json",
                    "--no-cache",
                    "--isolated",
                    STATIC,
                ],
                "ruff_json",
                ["cmd:ruff"],
                setup_steps=1,
                config_lines=3,
            ),
            Candidate(
                "pylint",
                ["pylint", "--output-format=json", "--disable=C,R", STATIC],
                "pylint_json",
                ["cmd:pylint"],
                setup_steps=1,
                config_lines=8,
            ),
            Candidate(
                "sonarqube",
                ["sonar-scanner"],
                "exit_code",
                ["docker", "cmd:sonar-scanner"],
                setup_steps=4,
                config_lines=10,
                status="experimental",
            ),
        ],
    },
    "test_automation": {
        "task": "Run the same 6 tests against samples/testauto/shop.py, which has 3 planted bugs",
        "truth": "testauto",
        "candidates": [
            Candidate(
                "pytest",
                [
                    "python",
                    "-m",
                    "pytest",
                    "-q",
                    "-o",
                    "addopts=",
                    "-p",
                    "no:cacheprovider",
                    "--rootdir",
                    TA,
                    "tests_pytest",
                ],
                "pytest_summary",
                ["python:pytest"],
                cwd=TA,
                setup_steps=1,
                config_lines=0,
            ),
            Candidate(
                "robot",
                [
                    "python",
                    "-m",
                    "robot",
                    "--output",
                    "NONE",
                    "--report",
                    "NONE",
                    "--log",
                    "NONE",
                    "--pythonpath",
                    ".",
                    "tests_robot",
                ],
                "robot_summary",
                ["python:robot"],
                cwd=TA,
                setup_steps=1,
                config_lines=2,
            ),
            Candidate(
                "playwright",
                ["python", "-m", "pytest", "ui_playwright"],
                "pytest_summary",
                ["python:playwright"],
                cwd=TA,
                setup_steps=2,
                status="experimental",
            ),
            Candidate(
                "selenium",
                ["python", "-m", "pytest", "ui_selenium"],
                "pytest_summary",
                ["python:selenium"],
                cwd=TA,
                setup_steps=2,
                status="experimental",
            ),
            Candidate(
                "cypress",
                ["npx", "cypress", "run"],
                "exit_code",
                ["cmd:npx"],
                cwd=TA,
                setup_steps=3,
                status="experimental",
            ),
        ],
    },
    "llm_models": {
        "task": "Review and design tests for the sample requirements with each Ollama model",
        "truth": "llm",
        "candidates": [
            Candidate(
                m,
                ["python", "-m", "aiqa.bench.llm_task", "--model", m],
                "llm_json",
                ["ollama"],
                setup_steps=2,
                config_lines=1,
            )
            for m in ("qwen2.5:1.5b", "qwen2.5:7b", "llama3.1:8b", "mistral:7b")
        ],
    },
    "ci_cd": {
        "task": "Run the same pipeline (install, lint, test) on the sample project",
        "truth": "exit",
        "candidates": [
            Candidate(
                "github-actions",
                ["python", "-m", "aiqa.bench.gh_actions"],
                "exit_code",
                ["github"],
                setup_steps=1,
                config_lines=25,
                status="experimental",
            ),
            Candidate(
                "jenkins",
                ["docker", "compose", "-f", "bench/ci/jenkins.yml", "run", "--rm", "jenkins"],
                "exit_code",
                ["docker"],
                setup_steps=4,
                config_lines=30,
                status="experimental",
            ),
            Candidate(
                "gitlab-runner",
                ["docker", "compose", "-f", "bench/ci/gitlab.yml", "run", "--rm", "runner"],
                "exit_code",
                ["docker"],
                setup_steps=3,
                config_lines=25,
                status="experimental",
            ),
        ],
    },
}

PROFILES = {
    "light": {
        "llm_models": ["qwen2.5:1.5b"],
        "static_analysis": ["ruff", "pylint"],
        "test_automation": ["pytest", "robot"],
    },
    "standard": {},  # all candidates of the chosen group
    "full": {},
}
