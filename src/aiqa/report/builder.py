"""Builds the test design completion report (ISTQB FL v4.0, 5.3, adapted: tests are designed, not executed)."""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any

from jinja2 import Environment, PackageLoader, select_autoescape
from openpyxl import Workbook
from openpyxl.styles import Font

from ..config import Settings
from ..llm import LLM
from ..schemas import now
from ..state import RunState

LIVE = ("kept", "edited", "proposed")


def traceability(s: RunState) -> list[dict[str, Any]]:
    rows = []
    for r in s.active_reqs():
        cases = [c for c in s.cases if c.req_id == r.id]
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
            }
        )
    return rows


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
    ready = (
        bool(approved)
        and not not_approved
        and coverage == 1.0
        and judge_avg >= settings.gates.gate2_min_judge
    )
    return {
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


def build_report(s: RunState, settings: Settings, llm: LLM) -> dict[str, Any]:
    m = metrics(s, settings)
    words = llm.complete_json("report.summary", {"metrics": m})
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
            "text": words.get("summary", ""),
            "ai_generated": True,
            "edited_by_person": False,
            "model": f"{llm.name}:{llm.model}",
        },
        "metrics": m,
        "requirements_quality": {
            rid: {"score": rv.score, "findings": [f.model_dump(mode="json") for f in rv.findings]}
            for rid, rv in s.reviews.items()
        },
        "overrides": s.overrides,
        "design_rationale": s.design_rationale,
        "traceability": traceability(s),
        "tool_selection": s.tool_ranking,
        "changes": s.change_report,
        "deviations": deviations,
        "risks": words.get("risks", []),
        "lessons": words.get("lessons", []),
        "audit": [d.model_dump() for d in s.decisions],
        "usage": s.usage,
    }


def export(s: RunState, out_dir: str | Path) -> dict[str, Path]:
    """Write report.html, report.json, test_cases.xlsx/.csv/.json and traceability.csv."""
    d = Path(out_dir) / s.run_id
    d.mkdir(parents=True, exist_ok=True)
    files: dict[str, Path] = {}
    cases = [c for c in s.cases if c.status in LIVE]
    cols = [
        "id",
        "req_id",
        "technique",
        "title",
        "preconditions",
        "inputs",
        "steps",
        "expected_result",
        "priority",
        "lang",
        "status",
        "judge_score",
        "rationale",
        "sources",
    ]

    def row(c) -> list[Any]:
        x = c.model_dump(mode="json")
        x["preconditions"] = "\n".join(x["preconditions"])
        x["steps"] = "\n".join(
            f"{i + 1}. {st['action']} → {st['expected']}" for i, st in enumerate(x["steps"])
        )
        x["inputs"] = json.dumps(x["inputs"], ensure_ascii=False)
        x["sources"] = ", ".join(x["sources"])
        return [x[k] for k in cols]

    wb = Workbook()
    ws = wb.active
    ws.title = "Test cases"
    ws.append(cols)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for c in cases:
        ws.append(row(c))
    tr = wb.create_sheet("Traceability")
    tr.append(["req_id", "title", "approved", "override", "test cases", "suspect", "obsolete", "techniques"])
    for t in traceability(s):
        tr.append(
            [
                t["req_id"],
                t["title"],
                t["approved"],
                t["override"],
                ", ".join(t["cases"]),
                ", ".join(t["suspect"]),
                ", ".join(t["obsolete"]),
                ", ".join(t["techniques"]),
            ]
        )
    files["xlsx"] = d / "test_cases.xlsx"
    wb.save(files["xlsx"])
    files["csv"] = d / "test_cases.csv"
    with files["csv"].open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        w.writerows(row(c) for c in cases)
    files["json"] = d / "test_cases.json"
    files["json"].write_text(
        json.dumps([c.model_dump(mode="json") for c in cases], indent=1, ensure_ascii=False), "utf-8"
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
            r=s.report, reqs={r.id: r for r in s.requirements}, cases=cases
        )
        files["html"] = d / "report.html"
        files["html"].write_text(html, "utf-8")
    return files
