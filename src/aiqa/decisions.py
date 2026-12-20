"""Human decisions at Upload, Change report, Gate 1, Conditions review, Gate 2 and Sign off. Each one is recorded."""

from __future__ import annotations

import re

from .schemas import TestCase, TestCondition, TestStep
from .state import RunState


class DecisionError(ValueError):
    pass


def confirm_upload(s: RunState, user: str = "tester") -> None:
    s.confirmed = True
    s.decide("upload", s.source_file, "confirmed", f"{len(s.requirements)} stories", user)


def exclude_story(s: RunState, rid: str, reason: str, user: str = "tester") -> None:
    s.req(rid).status = "excluded"
    s.decide("upload", rid, "excluded", reason, user)


def approve_changes(
    s: RunState, user: str = "tester", editorial_overrides: dict[str, str] | None = None
) -> None:
    """Approve the impact analysis. editorial_overrides: {req_id: reason} for changes the tester calls editorial."""
    for rid, reason in (editorial_overrides or {}).items():
        for c in s.cases:
            if c.req_id == rid and c.status == "suspect":
                c.status = "kept"
        s.decide("change_report", rid, "marked editorial", reason, user)
    s.change_approved = True
    s.decide("change_report", f"v{s.version}", "approved", "", user)


def gate1_action(
    s: RunState,
    rid: str,
    action: str,
    reason: str = "",
    criteria: list[str] | None = None,
    user: str = "tester",
) -> None:
    """action: accept_rewrite | edit | override | exclude"""
    if action in ("accept_rewrite", "edit"):
        new = criteria if action == "edit" else s.rewrites[rid].proposed_criteria
        if not new:
            raise DecisionError("no criteria given")
        r = s.req(rid)
        r.acceptance_criteria = list(new)
        r.status = "complete" if r.goal else r.status
        s.reviews.pop(rid, None)
        s.rewrites.pop(rid, None)
        s.gate1, s.gate1_decided = None, False  # re-review, then Gate 1 runs again
    elif action == "override":
        if not reason.strip():
            raise DecisionError("an override needs a reason")
        s.approved_ids = sorted(set(s.approved_ids) | {rid})
        s.overrides[rid] = reason
    elif action == "exclude":
        s.req(rid).status = "excluded"
    else:
        raise DecisionError(f"unknown action {action}")
    s.decide("gate1", rid, action, reason, user)


def gate1_done(s: RunState, user: str = "tester") -> None:
    s.gate1_decided = True
    s.decide("gate1", "all", "done", f"approved: {len(s.approved_ids)}", user)


def conditions_action(
    s: RunState, cid: str, action: str, edits: dict | None = None, reason: str = "", user: str = "tester"
) -> None:
    """action: approve | edit | remove. Edits may change title, description, priority, req_ids, technique_hints."""
    c = next((c for c in s.conditions if c.id == cid), None)
    if c is None:
        raise DecisionError(f"unknown test condition {cid}")
    if action == "approve":
        c.status = "approved"
    elif action == "edit":
        for k, v in (edits or {}).items():
            if k == "req_ids":
                ids = [x for x in v if x in s.approved_ids]
                if not ids:
                    raise DecisionError("a test condition needs at least one approved story")
                c.req_ids = list(dict.fromkeys(ids))
            elif k == "priority":
                if v not in ("high", "medium", "low"):
                    raise DecisionError("priority must be high, medium or low")
                c.priority = v
            elif k in ("title", "description"):
                if k == "title" and not str(v).strip():
                    raise DecisionError("a test condition needs a title")
                setattr(c, k, str(v))
            elif k == "technique_hints":
                c.technique_hints = list(v)
        c.status = "edited"
    elif action == "remove":
        if not reason.strip():
            raise DecisionError("removing a test condition needs a reason")
        c.status = "removed"
    else:
        raise DecisionError(f"unknown action {action}")
    s.decide("conditions", cid, action, reason, user)


def add_condition(
    s: RunState,
    title: str,
    req_ids: list[str],
    priority: str = "medium",
    description: str = "",
    reason: str = "",
    user: str = "tester",
) -> str:
    """A test condition the analysis missed, added by a person before test design. Its text counts as the
    criterion it covers, so test design creates cases for it and Gate 2 checks that it is covered."""
    if s.conditions_approved:
        raise DecisionError("the conditions are already approved")
    if not title.strip():
        raise DecisionError("a test condition needs a title")
    ids = list(dict.fromkeys(x for x in req_ids if x in s.approved_ids))
    if not ids:
        raise DecisionError("a test condition needs at least one approved story")
    if priority not in ("high", "medium", "low"):
        raise DecisionError("priority must be high, medium or low")
    numbers = [int(c.id.split("-")[-1]) for c in s.conditions if c.id.split("-")[-1].isdigit()]
    cid = f"TCO-{max(numbers, default=0) + 1:03d}"
    text = title.strip() + (f": {description.strip()}" if description.strip() else "")
    s.conditions.append(
        TestCondition(
            id=cid,
            title=title.strip(),
            description=description.strip(),
            req_ids=ids,
            criteria=[text],
            priority=priority,
            reason="added by a person" + (f": {reason.strip()}" if reason.strip() else ""),
            lang=s.req(ids[0]).lang,
            status="approved",
            origin="person",
            notes=["added by a person at the conditions review"],
        )
    )
    s.decide("conditions", cid, "add", reason, user)
    return cid


def merge_conditions(s: RunState, ids: list[str], reason: str = "", user: str = "tester") -> str:
    """Merge conditions that test the same thing: the first one keeps all stories and criteria; the others are removed."""
    found = [c for c in s.live_conditions() if c.id in ids]
    if len(found) < 2:
        raise DecisionError("select at least two test conditions to merge")
    keep, rest = found[0], found[1:]
    for c in rest:
        keep.req_ids = list(dict.fromkeys(keep.req_ids + c.req_ids))
        keep.criteria = list(dict.fromkeys(keep.criteria + c.criteria))
        keep.technique_hints = list(dict.fromkeys(keep.technique_hints + c.technique_hints))
        c.status = "removed"
        c.notes.append(f"merged into {keep.id}")
    order = {"low": 0, "medium": 1, "high": 2}
    keep.priority = max([keep, *rest], key=lambda c: order.get(c.priority, 1)).priority
    keep.notes.append("merged from " + ", ".join(c.id for c in rest))
    keep.status = "edited"
    s.decide("conditions", keep.id, "merge", f"{', '.join(c.id for c in rest)}: {reason}".rstrip(": "), user)
    return keep.id


def conditions_done(s: RunState, user: str = "tester") -> None:
    """Conditions without a decision are approved; test design starts."""
    for c in s.conditions:
        if c.status == "proposed":
            c.status = "approved"
    s.conditions_approved = True
    s.decide("conditions", "all", "done", f"approved: {len(s.live_conditions())}", user)


def gate2_action(
    s: RunState, case_id: str, action: str, edits: dict | None = None, reason: str = "", user: str = "tester"
) -> None:
    """action: keep | edit | reject"""
    c = next(c for c in s.cases if c.id == case_id)
    if action == "edit":
        for k, v in (edits or {}).items():
            if k in ("title", "objective", "expected_result", "priority"):
                setattr(c, k, v)
            elif k == "steps":
                c.steps = _steps(v, c.steps)
            elif k in ("preconditions", "postconditions"):
                setattr(c, k, [x.strip() for x in (v.splitlines() if isinstance(v, str) else v) if x.strip()])
            elif k == "test_type" and v in ("positive", "negative"):
                c.test_type = v
            elif k == "tc_status":
                from .schemas import TC_STATUSES

                if v not in TC_STATUSES:
                    raise DecisionError(f"TC_Status must be one of {TC_STATUSES}")
                c.tc_status = v
        c.status = "edited"
    elif action in ("keep", "reject"):
        c.status = "kept" if action == "keep" else "rejected"
    else:
        raise DecisionError(f"unknown action {action}")
    s.decide("gate2", case_id, action, reason, user)


def _steps(text: str | list[str], old: list[TestStep]) -> list[TestStep]:
    """One step per line; a leading '1.' is numbering. The expected result of a step stays with its position."""
    lines = text.splitlines() if isinstance(text, str) else list(text)
    acts = [re.sub(r"^\s*\d+[.)]\s*", "", x).strip() for x in lines]
    acts = [a for a in acts if a]
    return [TestStep(action=a, expected=old[i].expected if i < len(old) else "") for i, a in enumerate(acts)]


def add_case(
    s: RunState,
    req_id: str,
    condition_ids: list[str],
    title: str,
    expected_result: str,
    test_type: str = "positive",
    objective: str = "",
    preconditions: str = "",
    steps: str = "",
    postconditions: str = "",
    reason: str = "",
    user: str = "tester",
) -> str:
    """A test case added by a person at Gate 2 (experience-based, e.g. error guessing). It is kept, traces to
    its story and conditions, and is marked as added by a person in the report."""
    if req_id not in s.approved_ids:
        raise DecisionError("a test case needs an approved story")
    if not title.strip() or not expected_result.strip() or not steps.strip():
        raise DecisionError("a test case needs a title, an action and an expected result")
    if test_type not in ("positive", "negative"):
        raise DecisionError("TC_Type must be positive or negative")
    valid = {c.id for c in s.conditions_for(req_id)}
    conds = [c for c in condition_ids if c in valid]
    if valid and not conds:
        raise DecisionError("link the test case to at least one test condition of the story")
    prefix = f"TC-{req_id}-"
    numbers = [
        int(c.id[len(prefix) :]) for c in s.cases if c.id.startswith(prefix) and c.id[len(prefix) :].isdigit()
    ]
    cid = f"{prefix}{max(numbers, default=0) + 1:02d}"
    s.cases.append(
        TestCase(
            id=cid,
            req_id=req_id,
            technique="experience_based",
            title=title.strip(),
            objective=objective.strip(),
            test_type=test_type,
            preconditions=[x.strip() for x in preconditions.splitlines() if x.strip()],
            steps=_steps(steps, []),
            expected_result=expected_result.strip(),
            postconditions=[x.strip() for x in postconditions.splitlines() if x.strip()],
            priority=max(
                (c.priority for c in s.conditions if c.id in conds),
                key=lambda p: {"low": 0, "medium": 1, "high": 2}.get(p, 1),
                default="medium",
            ),
            lang=s.req(req_id).lang,
            rationale="added by a person" + (f": {reason.strip()}" if reason.strip() else ""),
            condition_ids=conds,
            status="kept",
            origin="person",
        )
    )
    s.decide("gate2", cid, "add", reason, user)
    return cid


def request_new_round(s: RunState, rid: str, user: str = "tester") -> None:
    for c in s.cases:
        if c.req_id == rid and c.status == "proposed":
            c.status = "rejected"
    s.designed_ids = [x for x in s.designed_ids if x != rid]
    s.gate2, s.gate2_decided, s.judged = None, False, False
    s.decide("gate2", rid, "new round", "", user)


def gate2_done(s: RunState, min_judge: float, user: str = "tester") -> None:
    """Proposed cases without a decision are kept if the judge scored them at or above the threshold."""
    for c in s.cases:
        if c.status == "proposed":
            c.status = "kept" if (c.judge_score or 0) >= min_judge else "rejected"
    s.gate2_decided = True
    s.decide("gate2", "all", "done", "", user)


def sign_off(
    s: RunState,
    approve: bool,
    reason: str = "",
    send_back: str | None = None,
    user: str = "tester",
    summary: str | None = None,
) -> None:
    if summary is not None and s.report:
        s.report["summary"]["text"] = summary
        s.report["summary"]["edited_by_person"] = True
    if approve:
        s.signed_off = True
        if s.report:
            s.report["status"] = "Final"
            s.report["signed_off_by"] = user
        s.decide("sign_off", s.run_id, "approved", reason, user)
        return
    if send_back not in ("gate1", "gate2"):
        raise DecisionError("send_back must be gate1 or gate2")
    s.report = None
    if send_back == "gate1":
        s.gate1_decided = False
    s.gate2_decided = False
    s.decide("sign_off", s.run_id, f"sent back to {send_back}", reason, user)
