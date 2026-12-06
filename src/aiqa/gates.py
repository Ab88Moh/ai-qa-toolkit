"""Gate 1 and Gate 2: fixed rules in code. Agents cannot skip or pass them; only a person can override."""

from __future__ import annotations

from .config import GatesCfg
from .schemas import GateResult, Requirement, ReviewResult, TestCase

SEV_PENALTY = {"critical": 35, "major": 15, "minor": 5}


def score(findings: list) -> int:
    """Testability score 0-100, computed from the findings so every lost point has a reason."""
    return max(0, 100 - sum(SEV_PENALTY[str(f.severity)] for f in findings))


def gate1(reqs: list[Requirement], reviews: dict[str, ReviewResult], cfg: GatesCfg) -> GateResult:
    passed, failed, details = [], [], {}
    for r in reqs:
        rv = reviews.get(r.id)
        if rv is None:
            continue
        critical = any(str(f.severity) == "critical" for f in rv.findings)
        ok = rv.score >= cfg.gate1_min_score and not critical and r.status == "complete"
        (passed if ok else failed).append(r.id)
        details[r.id] = {"score": rv.score, "critical": critical, "status": r.status}
    return GateResult(
        gate="gate1",
        passed=not failed,
        passed_ids=passed,
        failed_ids=failed,
        details={"threshold": cfg.gate1_min_score, "stories": details},
    )


def gate2(approved: list[Requirement], cases: list[TestCase], cfg: GatesCfg) -> GateResult:
    passed, failed, details = [], [], {}
    for r in approved:
        mine = [c for c in cases if c.req_id == r.id and c.status not in ("rejected", "obsolete", "suspect")]
        scores = [c.judge_score for c in mine if c.judge_score is not None]
        avg = sum(scores) / len(scores) if scores else 0.0
        ok = bool(mine) and avg >= cfg.gate2_min_judge
        (passed if ok else failed).append(r.id)
        details[r.id] = {"cases": len(mine), "judge_avg": round(avg, 2)}
    return GateResult(
        gate="gate2",
        passed=not failed,
        passed_ids=passed,
        failed_ids=failed,
        details={"threshold": cfg.gate2_min_judge, "stories": details},
    )
