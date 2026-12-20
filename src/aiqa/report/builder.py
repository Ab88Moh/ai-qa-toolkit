"""Builds the test design completion report (ISTQB FL v4.0, 5.3, adapted: tests are designed, not executed)."""

from __future__ import annotations

import csv
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from jinja2 import Environment, PackageLoader, select_autoescape
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font

from .. import checks
from ..config import Settings
from ..llm import LLM
from ..schemas import now
from ..state import RunState

LIVE = ("kept", "edited", "proposed")


TC_COLUMNS = (
    "TC_ID",
    "TC_Type",
    "TC_Status",
    "Title",
    "Description",
    "Precondition",
    "Action",
    "Expected result",
    "Postcondition",
    "Story ID",
    "Test condition IDs",
    "Technique",
    "Priority",
    "Judge score",
)


def export_cases(s: RunState) -> list:
    """Every case a person may need to see: live ones, and rejected or obsolete ones as 'invalid'. Duplicates
    removed by the code check are left out (they repeat another case of the list)."""
    return [
        c
        for c in s.cases
        if c.status in LIVE
        or c.status in ("suspect", "obsolete")
        or (c.status == "rejected" and not any("duplicate of" in n for n in c.judge_notes))
    ]


def tc_row(c) -> dict[str, Any]:
    """One test case as a row of the test case list (ISTQB: preconditions, actions, expected results, postconditions)."""
    status = "invalid" if c.status in ("rejected", "obsolete") else c.tc_status
    objective = c.objective or c.rationale
    if c.status == "suspect":
        objective = f"[re-check: the story changed] {objective}"
    data = ", ".join(f"{k} = {v}" for k, v in c.inputs.items())
    actions = [f"{i + 1}. {st.action}" for i, st in enumerate(c.steps)] or ["1. " + c.title]
    if data:
        actions.append(f"Test data: {data}")
    expected = c.expected_result
    per_step = [(i + 1, st.expected.strip()) for i, st in enumerate(c.steps) if st.expected.strip()]
    if (
        len(c.steps) > 1 and per_step
    ):  # steps without an expected result of their own (e.g. added by a person)
        expected = "\n".join(f"{i}. {e}" for i, e in per_step) + f"\nOverall: {expected}"
    return {
        "TC_ID": c.id,
        "TC_Type": c.test_type,
        "TC_Status": status,
        "Title": c.title,
        "Description": objective,
        "Precondition": "\n".join(c.preconditions),
        "Action": "\n".join(actions),
        "Expected result": expected,
        "Postcondition": "\n".join(c.postconditions),
        "Story ID": c.req_id,
        "Test condition IDs": ", ".join(c.condition_ids),
        "Technique": c.technique,
        "Priority": c.priority,
        "Judge score": c.judge_score,
    }


def traceability(s: RunState) -> list[dict[str, Any]]:
    """Story → test condition → test case (three levels, ISTQB 1.4.4)."""
    rows = []
    for r in s.active_reqs():
        cases = [c for c in s.cases if c.req_id == r.id]
        conds = s.conditions_for(r.id)
        rows.append(
            {
                "req_id": r.id,
                "title": r.title,
                "approved": r.id in s.approved_ids,
                "override": r.id in s.overrides,
                "cases": [c.id for c in cases if c.status in LIVE],
                "suspect": [c.id for c in cases if c.status == "suspect"],
                "obsolete": [c.id for c in cases if c.status == "obsolete"],
                "techniques": sorted({c.technique for c in cases if c.status in LIVE}),
                "conditions": [
                    {
                        "id": k.id,
                        "title": k.title,
                        "cases": [c.id for c in s.cases if k.id in c.condition_ids and c.status in LIVE],
                    }
                    for k in conds
                ],
                "suspect_conditions": [
                    k.id for k in s.conditions if r.id in k.req_ids and k.status == "suspect"
                ],
            }
        )
    return rows


def conditions_table(s: RunState) -> list[dict[str, Any]]:
    live = [c for c in s.cases if c.status in LIVE]
    return [
        {
            "id": k.id,
            "title": k.title,
            "stories": k.req_ids,
            "priority": k.priority,
            "reason": k.reason,
            "status": k.status,
            "techniques": sorted({c.technique for c in live if k.id in c.condition_ids}),
            "cases": [c.id for c in live if k.id in c.condition_ids],
            "notes": k.notes,
        }
        for k in s.conditions
        if k.status != "proposed" or not s.conditions_approved
    ]


def metrics(s: RunState, settings: Settings) -> dict[str, Any]:
    live = [c for c in s.cases if c.status in LIVE]
    approved = s.approved_ids
    covered = [rid for rid in approved if any(c.req_id == rid for c in live)]
    scores = [c.judge_score for c in live if c.judge_score is not None]
    findings = Counter(f.type for rv in s.reviews.values() for f in rv.findings)
    sev = Counter(str(f.severity) for rv in s.reviews.values() for f in rv.findings)
    coverage = len(covered) / len(approved) if approved else 0.0
    judge_avg = sum(scores) / len(scores) if scores else 0.0
    not_approved = [r.id for r in s.active_reqs() if r.id not in approved]  # e.g. stuck at Gate 1
    gate2_failed = list(s.gate2.failed_ids) if s.gate2 else []
    conds = [k for k in s.live_conditions() if any(r in approved for r in k.req_ids)]
    linked = {cid for c in live for cid in c.condition_ids}
    open_conditions = [k.id for k in conds if k.id not in linked]
    with_conditions = [rid for rid in approved if s.conditions_for(rid)]
    ready = (
        bool(approved)
        and not not_approved
        and not gate2_failed
        and coverage == 1.0
        and not open_conditions
        and judge_avg >= settings.gates.gate2_min_judge
    )
    capped = Counter()
    for c in s.cases:
        for n in c.judge_notes:
            if n.startswith("code check:"):
                capped[
                    "another story"
                    if "another story" in n
                    else "duplicate"
                    if "duplicate" in n
                    else "incomplete"
                    if "no precondition" in n or "no postcondition" in n
                    else "vague"
                ] += 1
    rule_vague = sum(1 for rv in s.reviews.values() for f in rv.findings if "(rule check)" in f.text)
    return {
        "gate2_failed": gate2_failed,
        "capped_by_code": dict(capped),
        "rule_findings": rule_vague,
        "kept_with_warnings": sum(1 for c in live if any(n.startswith("code check:") for n in c.judge_notes)),
        "source": s.source_file,
        "version": s.version,
        "stories": len(s.active_reqs()),
        "excluded": len([r for r in s.requirements if r.status == "excluded"]),
        "gate1_passed": len(s.gate1.passed_ids) if s.gate1 else 0,
        "approved": len(approved),
        "overrides": len(s.overrides),
        "findings_by_type": dict(findings),
        "findings_by_severity": dict(sev),
        "top_finding": findings.most_common(1)[0][0] if findings else "",
        "rewrites_accepted": sum(
            1 for d in s.decisions if d.point == "gate1" and d.action in ("accept_rewrite", "edit")
        ),
        "conditions_total": len(conds),
        "conditions_shared": sum(len(k.req_ids) > 1 for k in conds),
        "conditions_by_priority": dict(Counter(k.priority for k in conds)),
        "conditions_removed": sum(k.status == "removed" for k in s.conditions),
        "conditions_edited": sum(k.status == "edited" for k in s.conditions),
        "conditions_added": sum(k.origin == "person" for k in s.live_conditions()),
        "cases_added": sum(c.origin == "person" for c in live),
        "story_condition_coverage": len(with_conditions) / len(approved) if approved else 0.0,
        "condition_coverage": (len(conds) - len(open_conditions)) / len(conds) if conds else 0.0,
        "open_conditions": open_conditions,
        "negative_cases": sum(c.test_type == "negative" for c in live),
        "positive_cases": sum(c.test_type == "positive" for c in live),
        "conditions_with_negative": sum(
            1 for k in conds if any(k.id in c.condition_ids and c.test_type == "negative" for c in live)
        ),
        "conditions_needing_negative": [
            k.id
            for k in conds
            if checks.has_invalid_side(" ".join([k.title, *k.criteria]))
            and not any(k.id in c.condition_ids and c.test_type == "negative" for c in live)
        ],
        "cases_without_pre_or_post": sum(1 for c in live if not c.preconditions or not c.postconditions),
        "cases_total": len(s.cases),
        "cases_kept": len(live),
        "cases_edited": sum(c.status == "edited" for c in s.cases),
        "cases_rejected": sum(c.status == "rejected" for c in s.cases),
        "by_technique": dict(Counter(c.technique for c in live)),
        "techniques": len({c.technique for c in live}),
        "coverage": coverage,
        "judge_avg": round(judge_avg, 2),
        "ungrounded": sum("ungrounded" in c.judge_notes for c in live),
        "retries": sum(s.retries.values()),
        "not_approved": not_approved,
        "ready": ready,
    }


def code_summary(m: dict[str, Any]) -> str:
    return (
        f"{m['stories']} stories from {m['source']} were reviewed; {m['gate1_passed']} passed Gate 1 "
        f"({m['overrides']} by override). Test analysis gave {m['conditions_total']} test conditions. "
        f"{m['cases_kept']} test cases were kept using {m['techniques']} techniques, "
        f"covering {m['coverage']:.0%} of the approved stories with an average judge score of {m['judge_avg']:.1f}/5. "
        f"Ready for test execution: {'yes' if m['ready'] else 'no'}."
    )


def _numbers(x: Any) -> set[float]:
    out: set[float] = set()
    if isinstance(x, bool):
        return out
    if isinstance(x, int | float):
        out |= {round(float(x), 2), round(float(x) * 100, 2), round(float(x), 1), float(round(x))}
    elif isinstance(x, dict):
        for v in x.values():
            out |= _numbers(v)
        out |= {float(len(x))}
    elif isinstance(x, list):
        out |= {float(len(x))}
        for v in x:
            out |= _numbers(v)
    return out


def check_summary(text: str, m: dict[str, Any]) -> tuple[str, str]:
    """Keep the AI summary only if every number in it appears in the metrics; otherwise use the code summary."""
    if not text.strip():
        return code_summary(m), "the model returned no summary"
    allowed = _numbers(m) | {0.0, 1.0, 2.0, 5.0, 100.0}
    found = [float(n) for n in re.findall(r"(?<![\w.])(\d+(?:\.\d+)?)(?![\w.])", text)]
    wrong = [n for n in found if round(n, 2) not in allowed and round(n, 1) not in allowed]
    claims_ready = (
        re.search(r"\bready for (test )?execution\b(?!: no)", text, re.I) and "not ready" not in text.lower()
    )
    if wrong:
        return code_summary(m), f"the AI summary contained numbers not in the metrics: {wrong[:5]}"
    if claims_ready and not m["ready"]:
        return code_summary(m), "the AI summary claimed readiness, but the run is not ready"
    return text, ""


def code_risks(m: dict[str, Any], s: RunState) -> list[str]:
    r = []
    if m["overrides"]:
        r.append(f"{m['overrides']} stories passed Gate 1 only by override: {', '.join(s.overrides)}.")
    if m["not_approved"]:
        r.append(f"Not approved at Gate 1, no tests designed: {', '.join(m['not_approved'])}.")
    if m["gate2_failed"]:
        r.append(
            f"Gate 2 failed for {', '.join(m['gate2_failed'])}: their test cases need review by a person."
        )
    if m["coverage"] < 1:
        r.append("Some approved stories have no kept test case.")
    if m.get("conditions_needing_negative"):
        r.append(
            "Test conditions that can be violated but have no negative test case: "
            + ", ".join(m["conditions_needing_negative"])
            + "."
        )
    if m.get("cases_without_pre_or_post"):
        r.append(
            f"{m['cases_without_pre_or_post']} kept test cases have no precondition or no postcondition."
        )
    if m["open_conditions"]:
        r.append(f"Test conditions without a kept test case: {', '.join(m['open_conditions'])}.")
    if m["conditions_total"] and m["story_condition_coverage"] < 1:
        r.append("Some approved stories have no test condition (all were removed at the conditions review).")
    if m["ungrounded"]:
        r.append(f"{m['ungrounded']} kept test cases have expected results without a supporting source.")
    if m["kept_with_warnings"]:
        r.append(
            f"{m['kept_with_warnings']} kept test cases have code-check warnings (vague, duplicate or other story)."
        )
    r.append("Test cases were generated by an AI model; they have not been executed.")
    return r


def code_lessons(m: dict[str, Any], s: RunState) -> list[str]:
    out = []
    if m["findings_by_type"]:
        kind, n = Counter(m["findings_by_type"]).most_common(1)[0]
        out.append(f"Most frequent requirement finding: {kind} ({n}).")
    if m["rule_findings"]:
        out.append(
            f"The rule check found {m['rule_findings']} vague term(s) that a model may rate too mildly."
        )
    if m["capped_by_code"]:
        out.append(
            "Code checks lowered the score of test cases: "
            + ", ".join(f"{k} {v}" for k, v in m["capped_by_code"].items())
            + "."
        )
    if m["conditions_removed"] or m["conditions_edited"]:
        out.append(
            f"At the conditions review a person edited {m['conditions_edited']} and removed "
            f"{m['conditions_removed']} proposed test conditions."
        )
    if m.get("conditions_added") or m.get("cases_added"):
        out.append(
            f"A person added {m.get('conditions_added', 0)} test conditions and {m.get('cases_added', 0)} test "
            "cases the AI had missed (marked 'added by a person'; added cases use the technique "
            "experience_based)."
        )
    retried = [rid for rid, n in s.retries.items() if n]
    if retried:
        out.append(f"Stories that needed design retries: {', '.join(retried)}.")
    return out


def build_report(s: RunState, settings: Settings, llm: LLM) -> dict[str, Any]:
    m = metrics(s, settings)
    words = llm.complete_json("report.summary", {"metrics": m})
    summary, replaced = check_summary(words.get("summary", ""), m)
    deviations = [
        f"{r.id}: imported as incomplete" for r in s.requirements if "Missing" in " ".join(r.adapter_notes)
    ]
    deviations += [f"{rid}: not approved at Gate 1, so it has no test cases" for rid in m["not_approved"]]
    deviations += [
        f"{rid}: Gate 2 still failed after {n} retries"
        for rid, n in s.retries.items()
        if s.gate2 and rid in s.gate2.failed_ids
    ]
    return {
        "title": "Test design completion report",
        "status": "Draft",
        "created": now(),
        "run_id": s.run_id,
        "summary": {
            "text": summary,
            "ai_generated": not replaced,
            "replaced_reason": replaced,
            "edited_by_person": False,
            "model": f"{llm.name}:{llm.model}",
        },
        "metrics": m,
        "requirements_quality": {
            rid: {"score": rv.score, "findings": [f.model_dump(mode="json") for f in rv.findings]}
            for rid, rv in s.reviews.items()
        },
        "overrides": s.overrides,
        "conditions": conditions_table(s),
        "design_rationale": s.design_rationale,
        "traceability": traceability(s),
        "tool_selection": s.tool_ranking,
        "changes": s.change_report,
        "deviations": deviations,
        "risks": code_risks(m, s),  # from the metrics, never invented by a model
        "lessons": code_lessons(m, s),
        "audit": [d.model_dump() for d in s.decisions],
        "usage": s.usage,
    }


def export(s: RunState, out_dir: str | Path) -> dict[str, Path]:
    """Write report.html, report.json, test_cases.xlsx/.csv/.json and traceability.csv."""
    d = Path(out_dir) / s.run_id
    d.mkdir(parents=True, exist_ok=True)
    files: dict[str, Path] = {}
    cases = export_cases(s)
    cols = list(TC_COLUMNS)

    def row(c) -> list[Any]:
        return list(tc_row(c).values())

    wb = Workbook()
    ws = wb.active
    ws.title = "Test cases"
    ws.append(cols)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for c in cases:
        ws.append(row(c))
    for col, width in zip(
        "ABCDEFGHIJKLMN", (16, 10, 18, 34, 44, 36, 50, 44, 36, 10, 16, 22, 9, 9), strict=True
    ):
        ws.column_dimensions[col].width = width
    for r in ws.iter_rows(min_row=2):
        for cell in r:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    tc = wb.create_sheet("Test conditions")
    tc.append(["id", "title", "stories", "priority", "reason", "status", "techniques", "test cases", "notes"])
    for k in conditions_table(s):
        tc.append(
            [
                k["id"],
                k["title"],
                ", ".join(k["stories"]),
                k["priority"],
                k["reason"],
                k["status"],
                ", ".join(k["techniques"]),
                ", ".join(k["cases"]),
                "; ".join(k["notes"]),
            ]
        )
    tr = wb.create_sheet("Traceability")
    tr.append(
        [
            "req_id",
            "title",
            "approved",
            "override",
            "test condition",
            "test cases",
            "suspect",
            "obsolete",
            "techniques",
        ]
    )
    for t in traceability(s):
        base = [t["req_id"], t["title"], t["approved"], t["override"]]
        tail = [", ".join(t["suspect"]), ", ".join(t["obsolete"]), ", ".join(t["techniques"])]
        if t["conditions"]:
            for k in t["conditions"]:
                tr.append([*base, f"{k['id']} {k['title']}", ", ".join(k["cases"]), *tail])
        else:
            tr.append([*base, "", ", ".join(t["cases"]), *tail])
    for sheet in (ws, tc, tr):
        for cell in sheet[1]:
            cell.font = Font(bold=True)
    files["xlsx"] = d / "test_cases.xlsx"
    wb.save(files["xlsx"])
    files["csv"] = d / "test_cases.csv"
    with files["csv"].open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        w.writerows(row(c) for c in cases)
    files["json"] = d / "test_cases.json"
    files["json"].write_text(
        json.dumps(
            [{**c.model_dump(mode="json"), "tc_status": tc_row(c)["TC_Status"]} for c in cases],
            indent=1,
            ensure_ascii=False,
        ),
        "utf-8",
    )
    if s.report:
        files["report_json"] = d / "report.json"
        files["report_json"].write_text(
            json.dumps(s.report, indent=1, ensure_ascii=False, default=str), "utf-8"
        )
        env = Environment(
            loader=PackageLoader("aiqa", "report"), autoescape=select_autoescape(["html", "j2"])
        )
        html = env.get_template("report.html.j2").render(
            r=s.report, reqs={r.id: r for r in s.requirements}, cases=cases, rows=[tc_row(c) for c in cases]
        )
        files["html"] = d / "report.html"
        files["html"].write_text(html, "utf-8")
    return files
