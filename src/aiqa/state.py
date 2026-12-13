"""Run state: everything one pipeline run knows, saved as JSON after every step (audit trail)."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from .schemas import (
    AgentStep,
    Decision,
    GateResult,
    Requirement,
    ReviewResult,
    Rewrite,
    TestCase,
    TestCondition,
    now,
)


class RunState(BaseModel):
    run_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    created: str = Field(default_factory=now)
    source_file: str = ""
    version: int = 1
    previous_run: str | None = None
    requirements: list[Requirement] = Field(default_factory=list)
    confirmed: bool = False
    reviews: dict[str, ReviewResult] = Field(default_factory=dict)
    rewrites: dict[str, Rewrite] = Field(default_factory=dict)
    gate1: GateResult | None = None
    gate1_decided: bool = False
    approved_ids: list[str] = Field(default_factory=list)  # passed Gate 1 or overridden
    overrides: dict[str, str] = Field(default_factory=dict)  # req_id -> reason
    conditions: list[TestCondition] = Field(default_factory=list)
    analyzed_ids: list[str] = Field(default_factory=list)  # approved stories that went through test analysis
    conditions_approved: bool = False
    designed_ids: list[str] = Field(default_factory=list)
    design_rationale: dict[str, list[dict[str, str]]] = Field(default_factory=dict)
    cases: list[TestCase] = Field(default_factory=list)
    judged: bool = False
    gate2: GateResult | None = None
    gate2_decided: bool = False
    retries: dict[str, int] = Field(default_factory=dict)
    change_report: dict[str, Any] | None = None
    change_approved: bool = False
    tool_ranking: dict[str, Any] | None = None
    report: dict[str, Any] | None = None
    signed_off: bool = False
    decisions: list[Decision] = Field(default_factory=list)
    log: list[AgentStep] = Field(default_factory=list)
    usage: dict[str, Any] = Field(default_factory=dict)

    # ------------------------------------------------------------------ helpers
    def req(self, rid: str) -> Requirement:
        return next(r for r in self.requirements if r.id == rid)

    def active_reqs(self) -> list[Requirement]:
        return [r for r in self.requirements if r.status != "excluded"]

    def live_conditions(self) -> list[TestCondition]:
        return [c for c in self.conditions if c.status in ("proposed", "approved", "edited")]

    def conditions_for(self, rid: str) -> list[TestCondition]:
        return [c for c in self.live_conditions() if rid in c.req_ids]

    def cases_for(self, rid: str, include_rejected: bool = False) -> list[TestCase]:
        bad = set() if include_rejected else {"rejected", "obsolete", "suspect"}
        return [c for c in self.cases if c.req_id == rid and c.status not in bad]

    def decide(self, point: str, target: str, action: str, reason: str = "", user: str = "tester") -> None:
        self.decisions.append(Decision(point=point, target=target, action=action, reason=reason, user=user))

    # ------------------------------------------------------------------ persistence
    def save(self, data_dir: str | Path) -> Path:
        d = Path(data_dir) / "runs" / self.run_id
        d.mkdir(parents=True, exist_ok=True)
        p = d / "state.json"
        p.write_text(self.model_dump_json(indent=1), encoding="utf-8")
        (d / "requirements.json").write_text(
            json.dumps([r.model_dump() for r in self.requirements], indent=1, ensure_ascii=False),
            encoding="utf-8",
        )
        return p

    @classmethod
    def load(cls, data_dir: str | Path, run_id: str) -> RunState:
        p = Path(data_dir) / "runs" / run_id / "state.json"
        return cls.model_validate_json(p.read_text(encoding="utf-8"))

    @staticmethod
    def list_runs(data_dir: str | Path) -> list[dict[str, Any]]:
        out = []
        for p in sorted(
            (Path(data_dir) / "runs").glob("*/state.json"), key=lambda x: x.stat().st_mtime, reverse=True
        ):
            d = json.loads(p.read_text(encoding="utf-8"))
            out.append(
                {
                    "run_id": d["run_id"],
                    "created": d["created"],
                    "source": d["source_file"],
                    "version": d["version"],
                    "signed_off": d["signed_off"],
                }
            )
        return out
