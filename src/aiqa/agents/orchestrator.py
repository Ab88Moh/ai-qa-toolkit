"""Agent 0 · Orchestrator: runs the pipeline step by step.

The orchestrator's LLM chooses the next step, but only from the steps that code allows in the current state
(`allowed_steps`). Gates are code, and human decision points stop the run until a person acts in the GUI
(or, in CI, a pull-request approval). The orchestrator cannot pass a gate or approve its own work.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from .. import gates
from ..config import Settings
from ..llm import LLM
from ..schemas import AgentStep
from ..state import RunState
from .judge import JudgeAgent
from .review import ReviewAgent
from .rewrite import RewriteAgent
from .test_analysis import TestAnalysisAgent
from .test_design import TestDesignAgent

WAIT = {"confirm_upload", "approve_changes", "gate1_review", "conditions_review", "gate2_review", "sign_off"}


def allowed_steps(s: RunState, max_retries: int) -> list[str]:
    """The state machine. Returns automatic steps, or one human wait point."""
    if not s.confirmed:
        return ["confirm_upload"]
    if s.change_report and not s.change_approved:
        return ["approve_changes"]
    active = [r.id for r in s.active_reqs()]
    if any(rid not in s.reviews for rid in active):
        return ["review"]
    if s.gate1 is None:
        return ["gate1"]
    failed = [rid for rid in s.gate1.failed_ids if rid in active and rid not in s.approved_ids]
    if any(rid not in s.rewrites for rid in failed):
        return ["rewrite"]
    if failed and not s.gate1_decided:
        return ["gate1_review"]
    if any(rid not in s.analyzed_ids for rid in s.approved_ids):
        return ["analyse"]
    if not s.conditions_approved:
        return ["conditions_review"]
    if any(rid not in s.designed_ids for rid in s.approved_ids):
        return ["design"]
    if not s.judged:
        return ["judge"]
    if s.gate2 is None:
        return ["gate2"]
    retry = [rid for rid in s.gate2.failed_ids if s.retries.get(rid, 0) < max_retries]
    if retry and not s.gate2_decided:
        return ["design_retry"]
    if not s.gate2_decided:
        return ["gate2_review"]
    if s.report is None:
        return ["report"]
    if not s.signed_off:
        return ["sign_off"]
    return ["finish"]


class Orchestrator:
    name = "orchestrator"

    def __init__(
        self,
        settings: Settings,
        llm: LLM,
        store=None,
        on_step: Callable[[RunState], None] | None = None,
        progress: Callable[[AgentStep], None] | None = None,
    ):
        self.s, self.llm, self.store = settings, llm, store
        self.on_step = on_step or (lambda st: None)
        self.progress = progress or (lambda step: None)  # e.g. print each step in the CLI
        self.mode = settings.agents.decide_mode
        self.deadline: float | None = None  # time.monotonic() value; after it, no further story is judged
        self.design_deadline: float | None = None  # earlier: leaves time to judge what was designed

    def _out_of_time(self, s: RunState, stage: str, todo: list[str]) -> bool:
        """Test design: at the design deadline, stories not yet designed leave this run (with a note).
        Judging: at the deadline, stories not yet judged stay in the run unscored and fail Gate 2, so they still
        count in the measurement. Either way the run can finish."""
        deadline = (self.design_deadline or self.deadline) if stage == "test design" else self.deadline
        if deadline is None or time.monotonic() < deadline or not todo:
            return False
        if stage == "test design":
            s.approved_ids = [r for r in s.approved_ids if r not in todo]
            msg = f"time budget reached in {stage}: left out {', '.join(todo)}"
        else:
            for c in s.cases:
                if c.req_id in todo and c.judge_score is None and c.status == "proposed":
                    c.judge_notes.append("not judged (time budget)")
            msg = f"time budget reached in {stage}: not judged, Gate 2 fails for {', '.join(todo)}"
        self._note(s, "orchestrator", "time_budget", msg)
        return True

    def _log(self, state: RunState) -> Callable[[AgentStep], None]:
        def log(step: AgentStep) -> None:
            state.log.append(step)
            self.progress(step)

        return log

    def _note(self, s: RunState, agent: str, action: str, summary: str) -> None:
        """A result line in the log and the progress output (no LLM call)."""
        self._log(s)(AgentStep(agent=agent, action=action, summary=summary))

    def run(self, state: RunState, max_steps: int | None = None) -> str:
        """Run automatic steps until a human decision is needed or the run is finished. Returns that point."""
        for _ in range(max_steps or self.s.agents.max_steps_orchestrator):
            allowed = allowed_steps(state, self.s.gates.max_retries)
            if allowed[0] in WAIT or allowed[0] == "finish":
                state.usage = {
                    "calls": self.llm.usage.calls,
                    "tokens": self.llm.usage.tokens,
                    "seconds": round(self.llm.usage.seconds, 1),
                    "provider": self.llm.name,
                    "model": self.llm.model,
                }
                self.on_step(state)
                return allowed[0]
            if len(allowed) == 1 and self.mode == "efficient":
                d = {
                    "action": allowed[0],
                    "why": "only step the state machine allows",
                }  # no choice: no LLM call
            else:
                d = self.llm.complete_json(
                    "orchestrator.decide",
                    {"state": self._summary(state), "allowed": allowed},
                    temperature=0.0,
                )
            action = d.get("action") if d.get("action") in allowed else allowed[0]  # guardrail
            self._log(state)(AgentStep(agent=self.name, action=action, summary=d.get("why", "")))
            getattr(self, f"_do_{action}")(state)
            self.on_step(state)
        raise RuntimeError("orchestrator step limit reached")

    @staticmethod
    def _summary(s: RunState) -> dict[str, Any]:
        return {
            "stories": len(s.active_reqs()),
            "reviewed": len(s.reviews),
            "approved": len(s.approved_ids),
            "conditions": len(s.live_conditions()),
            "designed": len(s.designed_ids),
            "cases": len(s.cases),
            "judged": s.judged,
        }

    # ------------------------------------------------------------------ automatic steps
    def _do_review(self, s: RunState) -> None:
        agent = ReviewAgent(self.llm, self.store, self._log(s), self.mode, self.s.rag.duplicate_threshold)
        agent.order = {r.id: k for k, r in enumerate(s.requirements)}
        for r in s.active_reqs():
            if r.id not in s.reviews:
                s.reviews[r.id] = rv = agent.review(r)
                self._note(
                    s, "review", "score", f"{r.id} {r.title}: {rv.score}/100, {len(rv.findings)} findings"
                )

    def _do_gate1(self, s: RunState) -> None:
        s.gate1 = gates.gate1(s.active_reqs(), s.reviews, self.s.gates)
        s.approved_ids = sorted(set(s.approved_ids) | set(s.gate1.passed_ids))
        if not s.gate1.failed_ids:
            s.gate1_decided = True
        self._note(s, "gate1", "result", f"passed {s.gate1.passed_ids}, failed {s.gate1.failed_ids}")

    def _do_rewrite(self, s: RunState) -> None:
        agent = RewriteAgent(self.llm, self.store, self._log(s), self.mode)
        for rid in s.gate1.failed_ids:  # type: ignore[union-attr]
            if rid not in s.rewrites and rid not in s.approved_ids:
                s.rewrites[rid] = agent.rewrite(s.req(rid), s.reviews[rid])

    def _do_analyse(self, s: RunState) -> None:
        todo = [s.req(rid) for rid in s.approved_ids if rid not in s.analyzed_ids]
        numbers = [int(c.id.split("-")[-1]) for c in s.conditions if c.id.split("-")[-1].isdigit()]
        agent = TestAnalysisAgent(self.llm, self.store, self._log(s), self.mode)
        new = agent.analyse(todo, first_number=max(numbers, default=0) + 1)
        s.conditions += new
        s.analyzed_ids += [r.id for r in todo]
        if new:
            s.conditions_approved = False
        prio = {p: sum(c.priority == p for c in new) for p in ("high", "medium", "low")}
        self._note(
            s,
            "test_analysis",
            "conditions",
            f"{len(new)} test conditions for {len(todo)} stories (priority {prio})",
        )

    def _primary(self, s: RunState, rid: str):
        """Conditions designed with this story: those whose first (primary) story it is."""
        return [c for c in s.live_conditions() if c.req_ids and c.req_ids[0] == rid]

    def _designer(self, s: RunState) -> TestDesignAgent:
        return TestDesignAgent(
            self.llm, self.store, self.s.techniques, 6, self._log(s), self.s.agents.output_language, self.mode
        )

    def _do_design(self, s: RunState) -> None:
        agent = self._designer(s)
        for rid in list(s.approved_ids):
            if self._out_of_time(s, "test design", [r for r in s.approved_ids if r not in s.designed_ids]):
                break
            if rid not in s.designed_ids:
                cases, why = agent.design(s.req(rid), s.cases, conditions=self._primary(s, rid))
                s.cases += cases
                s.design_rationale[rid] = why
                s.designed_ids.append(rid)
                techs = sorted({c.technique for c in cases})
                self._note(s, "test_design", "cases", f"{rid}: {len(cases)} cases ({', '.join(techs)})")
        s.judged = False

    def _do_judge(self, s: RunState) -> None:
        agent = JudgeAgent(self.llm, self.store, self._log(s), self.mode)
        judged: set[str] = set()
        for rid in list(s.approved_ids):
            if self._out_of_time(s, "judging", [r for r in s.approved_ids if r not in judged]):
                break
            judged.add(rid)
            mine = [
                c for c in s.cases if c.req_id == rid and c.judge_score is None and c.status == "proposed"
            ]
            if mine:
                others = {r.id: r.text() for r in s.active_reqs() if r.id != rid}
                existing = [
                    c
                    for c in s.cases
                    if c.req_id == rid
                    and c.judge_score is not None
                    and c.status in ("proposed", "kept", "edited")
                ]
                out = agent.judge(s.req(rid), mine, others, existing)
                capped = {k: v for k, v in out["capped_by_code"].items() if v}
                extra = f", capped by code checks: {capped}" if capped else ""
                self._note(
                    s, "judge", "score", f"{rid}: average {out['avg']}/5 over {len(mine)} cases{extra}"
                )
        s.judged = True

    def _do_gate2(self, s: RunState) -> None:
        s.gate2 = gates.gate2([s.req(r) for r in s.approved_ids], s.cases, self.s.gates, s.live_conditions())
        self._note(s, "gate2", "result", f"passed {s.gate2.passed_ids}, failed {s.gate2.failed_ids}")

    def _do_design_retry(self, s: RunState) -> None:
        agent = self._designer(s)
        if self.deadline is not None and time.monotonic() >= self.deadline:
            s.retries = {r: self.s.gates.max_retries for r in s.gate2.failed_ids}  # type: ignore[union-attr]
            self._note(s, "orchestrator", "time_budget", "time budget reached: no design retries")
            return
        for rid in s.gate2.failed_ids:  # type: ignore[union-attr]
            if s.retries.get(rid, 0) >= self.s.gates.max_retries:
                continue
            s.retries[rid] = s.retries.get(rid, 0) + 1
            old = [c for c in s.cases if c.req_id == rid and c.status == "proposed"]
            feedback = sorted({n for c in old for n in c.judge_notes})
            for c in old:
                if (c.judge_score or 0) < self.s.gates.gate2_min_judge:
                    c.status = "rejected"
                    c.judge_notes.append("Replaced in retry.")
            cases, why = agent.design(
                s.req(rid), s.cases, feedback=feedback, conditions=self._primary(s, rid)
            )
            s.cases += cases
            known = s.design_rationale.setdefault(rid, [])
            known += [w for w in why if w not in known]  # each technique reason once
        s.judged, s.gate2 = False, None

    def _do_report(self, s: RunState) -> None:
        from ..report.builder import build_report

        s.report = build_report(s, self.s, self.llm)
