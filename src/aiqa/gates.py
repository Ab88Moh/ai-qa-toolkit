"""Gate 1 and Gate 2: fixed rules in code. Agents cannot skip or pass them; only a person can override."""

from __future__ import annotations

from .config import GatesCfg
from .schemas import GateResult, Requirement, ReviewResult, TestCase, TestCondition

NOT_COUNTED = "(no evidence: not counted in the score)"
SEV_PENALTY = {"critical": 35, "major": 15, "minor": 5}


def score(findings: list) -> int:
    """Testability score 0-100, computed from the findings so every lost point has a reason."""
    counted = [
        f for f in findings if not str(f.text).endswith(NOT_COUNTED)
    ]  # small findings without evidence
    return max(0, 100 - sum(SEV_PENALTY[str(f.severity)] for f in counted))


def blocking_rule_findings(r: Requirement, findings: list) -> list[str]:
    """Major findings of a code rule block Gate 1 on their own: rule findings are reliable, and one major defect
    (a conflict with a policy, a vague word in a criterion) must not pass because it costs only 15 points.
    A vague word only in the goal or benefit does not block: the criteria can still be tested."""
    criteria = " ".join(r.acceptance_criteria + r.business_rules).lower()
    out = []
    for f in findings:
        if str(f.severity) != "major" or "(rule check)" not in f.text:
            continue
        if f.type == "ambiguity" and f.evidence and f.evidence.lower() not in criteria:
            continue
        out.append(f.text[:120])
    return out


def gate1(reqs: list[Requirement], reviews: dict[str, ReviewResult], cfg: GatesCfg) -> GateResult:
    passed, failed, details = [], [], {}
    for r in reqs:
        rv = reviews.get(r.id)
        if rv is None:
            continue
        critical = any(str(f.severity) == "critical" for f in rv.findings)
        blocking = blocking_rule_findings(r, rv.findings)
        ok = rv.score >= cfg.gate1_min_score and not critical and not blocking and r.status == "complete"
        (passed if ok else failed).append(r.id)
        details[r.id] = {"score": rv.score, "critical": critical, "status": r.status}
        if blocking:
            details[r.id]["blocking_rule_findings"] = blocking
    return GateResult(
        gate="gate1",
        passed=not failed,
        passed_ids=passed,
        failed_ids=failed,
        details={"threshold": cfg.gate1_min_score, "stories": details},
    )


def gate2(
    approved: list[Requirement],
    cases: list[TestCase],
    cfg: GatesCfg,
    conditions: list[TestCondition] | None = None,
) -> GateResult:
    """Exit criteria per story: it has live cases, their judge average reaches the threshold, and every
    test condition linked to the story is covered by at least one live case."""
    passed, failed, details = [], [], {}
    live = [c for c in cases if c.status not in ("rejected", "obsolete", "suspect")]
    covered = {cid for c in live for cid in c.condition_ids}
    for r in approved:
        mine = [c for c in live if c.req_id == r.id]
        scores = [c.judge_score for c in mine if c.judge_score is not None]
        avg = sum(scores) / len(scores) if scores else 0.0
        linked = [c.id for c in conditions or [] if r.id in c.req_ids]
        open_ = [cid for cid in linked if cid not in covered]
        ok = bool(mine) and avg >= cfg.gate2_min_judge and not open_
        (passed if ok else failed).append(r.id)
        details[r.id] = {"cases": len(mine), "judge_avg": round(avg, 2)}
        if linked:
            details[r.id].update(conditions=len(linked), uncovered_conditions=open_)
    return GateResult(
        gate="gate2",
        passed=not failed,
        passed_ids=passed,
        failed_ids=failed,
        details={"threshold": cfg.gate2_min_judge, "stories": details},
    )
