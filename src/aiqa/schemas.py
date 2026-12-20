"""Pydantic models for every JSON that moves between steps and agents."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Source(BaseModel):
    file: str
    version: int = 1
    pages: list[int] = Field(default_factory=list)
    sheet: str | None = None
    row: int | None = None
    text: str = ""  # the original sentences the story was extracted from
    section: str = ""  # heading of the document section
    section_text: str = ""  # the whole section, word for word (used to compare document versions)


class Requirement(BaseModel):
    id: str
    title: str
    role: str = ""
    goal: str = ""
    benefit: str = ""
    acceptance_criteria: list[str] = Field(default_factory=list)
    business_rules: list[str] = Field(default_factory=list)
    priority: str = ""
    lang: str = "en"
    status: str = "complete"  # complete | incomplete | excluded
    generated_id: bool = False  # True if the ID was made by the toolkit, not taken from the document
    source: Source
    adapter_notes: list[str] = Field(default_factory=list)

    def text(self) -> str:
        parts = [self.title]
        de = self.lang == "de"
        if self.goal:
            who = (
                (f"Als {self.role} möchte ich " if de else f"As a {self.role}, I want ") if self.role else ""
            )
            sentence = who + self.goal if who else self.goal
            if self.benefit:
                sentence += (", damit " if de else ", so that ") + self.benefit
            parts.append(sentence)
        parts += self.acceptance_criteria + self.business_rules
        return "\n".join(p for p in parts if p)


class Severity(StrEnum):
    minor = "minor"
    major = "major"
    critical = "critical"


class Finding(BaseModel):
    type: str  # ambiguity | completeness | consistency | testability
    severity: Severity
    text: str
    evidence: str = ""
    penalty: int = 0


class ReviewResult(BaseModel):
    req_id: str
    score: int
    findings: list[Finding] = Field(default_factory=list)


class Rewrite(BaseModel):
    req_id: str
    proposed_criteria: list[str]
    questions: list[str] = Field(default_factory=list)


class TestCondition(BaseModel):
    """ISTQB test analysis: WHAT to test. A condition can trace to several stories; test cases are designed for it."""

    __test__ = False  # not a pytest class

    id: str
    title: str
    description: str = ""
    req_ids: list[str] = Field(default_factory=list)  # one or more stories
    criteria: list[str] = Field(
        default_factory=list
    )  # the acceptance criteria / rules it covers, word for word
    technique_hints: list[str] = Field(default_factory=list)
    priority: str = "medium"  # high | medium | low (risk-based)
    reason: str = ""  # why it exists and why this priority
    lang: str = "en"
    status: str = "proposed"  # proposed | approved | edited | removed | suspect | obsolete
    notes: list[str] = Field(default_factory=list)
    origin: str = "ai"  # ai | person (added by a person at the conditions review)


class TestStep(BaseModel):
    __test__ = False  # not a pytest class

    action: str
    expected: str


TC_STATUSES = ["specified", "not yet implemented", "implemented", "productive", "invalid"]


class TestCase(BaseModel):
    """ISTQB test case: preconditions, inputs, actions, expected results and postconditions."""

    __test__ = False  # not a pytest class

    id: str
    req_id: str
    technique: str
    title: str
    objective: str = ""  # what the case checks and why (the "Description" column)
    test_type: str = "positive"  # positive | negative (invalid input, violated rule, invalid transition)
    tc_status: str = "specified"  # life cycle after design, see TC_STATUSES; set further by a person
    preconditions: list[str] = Field(default_factory=list)
    inputs: dict[str, Any] = Field(default_factory=dict)
    steps: list[TestStep] = Field(default_factory=list)
    expected_result: str
    postconditions: list[str] = Field(default_factory=list)
    priority: str = "medium"
    lang: str = "en"
    rationale: str = ""
    sources: list[str] = Field(default_factory=list)  # RAG chunk ids that support the expected result
    condition_ids: list[str] = Field(default_factory=list)  # test conditions this case covers
    status: str = "proposed"  # proposed | kept | edited | rejected | suspect | obsolete
    judge_score: float | None = None
    judge_notes: list[str] = Field(default_factory=list)
    origin: str = "ai"  # ai | person (added by a person at Gate 2)


class Decision(BaseModel):
    point: str  # upload | gate1 | gate2 | change_report | sign_off
    target: str
    action: str
    reason: str = ""
    user: str = "tester"
    time: str = Field(default_factory=now)


class GateResult(BaseModel):
    gate: str
    passed: bool
    passed_ids: list[str] = Field(default_factory=list)
    failed_ids: list[str] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class AgentStep(BaseModel):
    agent: str
    action: str
    args: dict[str, Any] = Field(default_factory=dict)
    summary: str = ""
    ms: int = 0
    tokens: int = 0
    time: str = Field(default_factory=now)
