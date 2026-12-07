"""Run candidates, measure speed / CPU / memory, parse quality, and score with the configured weights."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import statistics
import subprocess
import time
from pathlib import Path
from typing import Any

import psutil

from .groups import GROUPS, PROFILES, SAMPLES, Candidate


# ------------------------------------------------------------------ availability
def missing_needs(c: Candidate) -> list[str]:
    miss = []
    for n in c.needs:
        kind, _, arg = n.partition(":")
        if kind == "python" and importlib.util.find_spec(arg) is None:
            miss.append(f"Python module '{arg}' not installed")
        elif kind == "cmd" and shutil.which(arg) is None:
            miss.append(f"command '{arg}' not found")
        elif kind == "docker" and shutil.which("docker") is None:
            miss.append("Docker not available")
        elif kind == "ollama":
            try:
                import httpx

                httpx.get(
                    os.environ.get("AIQA_OLLAMA_URL", "http://localhost:11434") + "/api/tags", timeout=2
                )
            except Exception:  # noqa: BLE001
                miss.append("Ollama server not reachable")
        elif kind == "file" and not Path(arg).exists():
            miss.append(f"{Path(arg).name} not found (setup not provided yet)")
        elif kind == "github" and not (
            os.environ.get("GITHUB_TOKEN") and os.environ.get("GITHUB_REPOSITORY")
        ):
            miss.append("GITHUB_TOKEN / GITHUB_REPOSITORY not set")
    return miss


# ------------------------------------------------------------------ one run
def run_once(c: Candidate, timeout: int = 900) -> dict[str, Any]:
    t0 = time.perf_counter()
    proc = psutil.Popen(c.cmd, cwd=c.cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    peak, cpu = 0, 0.0
    while proc.poll() is None:
        try:
            procs = [proc, *proc.children(recursive=True)]
            peak = max(peak, sum(p.memory_info().rss for p in procs))
            cpu = max(cpu, sum(sum(p.cpu_times()[:2]) for p in procs))
        except psutil.Error:
            pass
        if time.perf_counter() - t0 > timeout:
            proc.kill()
            break
        time.sleep(0.02)
    out, err = proc.communicate()
    wall = time.perf_counter() - t0
    return {
        "seconds": wall,
        "cpu_seconds": max(cpu, 0.0),
        "peak_mb": peak / 1e6,
        "rc": proc.returncode,
        "stdout": out,
        "stderr": err,
    }


# ------------------------------------------------------------------ quality parsers
def _defect_lines() -> set[int]:
    lines = (SAMPLES / "static" / "buggy.py").read_text().splitlines()
    return {i for i, line in enumerate(lines, start=1) if "DEFECT" in line}


def quality(c: Candidate, run: dict[str, Any]) -> dict[str, Any]:
    p = c.parser
    if p in ("ruff_json", "pylint_json"):
        try:
            data = json.loads(run["stdout"] or "[]")
        except json.JSONDecodeError:
            return {"score": 0.0, "note": "unparsable output"}
        lines = {(d.get("location") or {}).get("row") if p == "ruff_json" else d.get("line") for d in data}
        truth = _defect_lines()
        tp, fp = len(lines & truth), len(lines - truth)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / len(truth)
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        return {"score": 100 * f1, "found": tp, "planted": len(truth), "false_positives": fp}
    if p in ("pytest_summary", "robot_summary"):
        text = run["stdout"] + run["stderr"]
        m = (
            re.search(r"(\d+) failed", text)
            if p == "pytest_summary"
            else re.search(r"(\d+) tests?, \d+ passed, (\d+) failed", text)
        )
        failed = (
            int(m.group(1) if p == "pytest_summary" else m.group(2))
            if m
            else len(re.findall(r"^FAILED ", text, re.M))
        )
        return {"score": 100 * min(failed, 3) / 3, "found": min(failed, 3), "planted": 3}
    if p == "llm_json":
        try:
            d = json.loads(run["stdout"].strip().splitlines()[-1])
        except (json.JSONDecodeError, IndexError):
            return {"score": 0.0, "note": "no result"}
        return {
            "score": 100
            * (0.4 * d["valid_json_rate"] + 0.3 * d["judge_avg"] / 5 + 0.3 * d["issues_found_rate"]),
            **d,
        }
    return {"score": 100.0 if run["rc"] == 0 else 0.0, "exit_code": run["rc"]}


# ------------------------------------------------------------------ scoring
def score(results: list[dict[str, Any]], weights: dict[str, float]) -> list[dict[str, Any]]:
    """Each dimension 0-100 relative to the best candidate; total = weighted sum."""
    if not results:
        return []

    def rel_low(key: str) -> dict[str, float]:  # lower is better
        vals = {r["tool"]: max(r["raw"][key], 1e-6) for r in results}
        best = min(vals.values())
        return {t: 100 * best / v for t, v in vals.items()}

    speed, cost = rel_low("seconds"), rel_low("cost_usd")
    mem, steps, cfg = rel_low("peak_mb"), rel_low("setup_steps"), rel_low("config_lines_plus1")
    out = []
    for r in results:
        t = r["tool"]
        sc = {
            "quality": r["raw"]["quality"],
            "speed": speed[t],
            "cost": cost[t],
            "effort": (mem[t] + steps[t] + cfg[t]) / 3,
        }
        total = sum(weights.get(k, 0) * v for k, v in sc.items()) / (sum(weights.values()) or 1)
        out.append(
            {
                "tool": t,
                "total": round(total, 1),
                "scores": {k: round(v, 1) for k, v in sc.items()},
                "raw": r["raw"],
                "source": {k: "measured" for k in sc} | {"effort": "measured + config"},
            }
        )
    return sorted(out, key=lambda x: x["total"], reverse=True)


def run_group(
    group: str,
    repetitions: int = 3,
    profile: str = "standard",
    cpu_minute_rate: float = 0.008,
    include_experimental: bool = False,
    keep: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """keep: earlier measurements of fixed-repetition candidates; they are reused, not run again."""
    g = GROUPS[group]
    kept = {m["tool"]: m for m in keep or []}
    only = PROFILES.get(profile, {}).get(group)
    measured, skipped = [], []
    for c in g["candidates"]:
        if only and c.tool not in only:
            continue
        if c.status != "ready" and not include_experimental:
            skipped.append(
                {"tool": c.tool, "reason": "experimental: run in CI or Codespaces with --experimental"}
            )
            continue
        miss = missing_needs(c)
        if miss:
            skipped.append({"tool": c.tool, "reason": "; ".join(miss)})
            continue
        if c.repetitions and c.tool in kept:
            measured.append(kept[c.tool])
            continue
        runs = [run_once(c) for _ in range(c.repetitions or repetitions)]
        secs = [r["seconds"] for r in runs]
        med = sorted(runs, key=lambda r: r["seconds"])[len(runs) // 2]
        q = quality(c, med)
        cv = (
            statistics.pstdev(secs) / statistics.mean(secs)
            if len(secs) > 1 and statistics.mean(secs)
            else 0.0
        )
        measured.append(
            {
                "tool": c.tool,
                "raw": {
                    "seconds": round(statistics.median(secs), 3),
                    "cv": round(cv, 3),
                    "cpu_seconds": round(med["cpu_seconds"], 3),
                    "peak_mb": round(med["peak_mb"], 1),
                    "cost_usd": round(med["cpu_seconds"] / 60 * cpu_minute_rate, 6),
                    "quality": round(q.pop("score"), 1),
                    "quality_detail": q,
                    "setup_steps": c.setup_steps,
                    "config_lines": c.config_lines,
                    "config_lines_plus1": c.config_lines + 1,
                    "runs": len(runs),
                },
            }
        )
    return {
        "group": group,
        "task": g["task"],
        "measured": measured,
        "skipped": skipped,
        "max_cv": max((m["raw"]["cv"] for m in measured), default=0.0),
    }


def save(result: dict[str, Any], data_dir: str | Path) -> Path:
    d = Path(data_dir) / "benchmarks"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{result['group']}_{time.strftime('%Y%m%d-%H%M%S')}.json"
    p.write_text(json.dumps(result, indent=1, default=str))
    return p
