"""Human decisions at Upload, Change report, Gate 1, Gate 2 and Sign off. Each one is recorded."""

from __future__ import annotations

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


def gate2_action(
    s: RunState, case_id: str, action: str, edits: dict | None = None, reason: str = "", user: str = "tester"
) -> None:
    """action: keep | edit | reject"""
    c = next(c for c in s.cases if c.id == case_id)
    if action == "edit":
        for k, v in (edits or {}).items():
            if k in ("title", "expected_result", "priority"):
                setattr(c, k, v)
        c.status = "edited"
    elif action in ("keep", "reject"):
        c.status = "kept" if action == "keep" else "rejected"
    else:
        raise DecisionError(f"unknown action {action}")
    s.decide("gate2", case_id, action, reason, user)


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
