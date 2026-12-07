"""Benchmark candidate 'github-actions': start the small bench-pipeline.yml (not the project's CI) and wait.
Needs GITHUB_TOKEN and GITHUB_REPOSITORY (owner/name). Exit code 0 = the run succeeded."""

from __future__ import annotations

import os
import sys
import time

import httpx


def main() -> int:
    repo, token = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"]
    ref = os.environ.get("GITHUB_REF_NAME", "main")
    api = f"https://api.github.com/repos/{repo}/actions"
    h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    wf = os.environ.get("AIQA_BENCH_WORKFLOW", "bench-pipeline.yml")
    started = time.time()
    r = httpx.post(f"{api}/workflows/{wf}/dispatches", headers=h, json={"ref": ref}, timeout=30)
    r.raise_for_status()
    run = None
    for _ in range(180):  # up to 30 minutes
        time.sleep(10)
        runs = httpx.get(
            f"{api}/workflows/{wf}/runs",
            headers=h,
            params={"event": "workflow_dispatch", "per_page": 5},
            timeout=30,
        ).json()["workflow_runs"]
        run = next(
            (
                x
                for x in runs
                if x["created_at"] >= time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(started - 60))
            ),
            None,
        )
        if run and run["status"] == "completed":
            break
    print({"conclusion": run and run["conclusion"], "url": run and run["html_url"]})
    return 0 if run and run["conclusion"] == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
