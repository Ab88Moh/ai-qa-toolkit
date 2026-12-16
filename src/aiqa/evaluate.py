"""Evaluate a pipeline run against an answer key (samples/banking_catalog.yaml).

It measures what was found and what was missed: extraction (stories, criteria, IDs, headers/footers), planted
requirement defects (defect detection percentage per layer), Gate 1 decisions, and optionally test design
(boundary values, techniques) and the impact analysis of version 2. Nothing here is asserted: it is a measurement,
so different models (mock, qwen2.5:3b, qwen2.5:7b) can be compared on the same oracle.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml

from . import checks, decisions
from .agents.orchestrator import allowed_steps
from .schemas import Requirement

CRITICISM = re.compile(
    r"\b(not|no|missing|wrong|incorrect|duplicate|ungrounded|unclear|vague|ambigu\w*|unsupported|lacks?|fails?"
    r"|nicht|kein\w*|falsch|fehlt|doppelt)\b|code check",
    re.I,
)
KEYWORDS = {
    "placeholder": r"tbd|placeholder|platzhalter|open point|offen",
    "contradicts_domain": r"contradict|conflict|inconsisten|differ|widerspr|policy|richtlinie",
    "internal_contradiction": r"contradict|conflict|inconsisten|widerspr|both .* and|exactly",
    "and_or": r"and/or|und/oder",
    "compound": r"split|multiple|several|compound|separate|more than one|mehrere|aufteil",
    "implementation_detail": r"implementation|technical|technolog|design|mysql|trigger|database|solution",
    "untestable": r"measur|testab|verif|wcag|objective",
    "missing_unit": r"unit|currency|einheit|währung|eur",
    "mixed_language": r"language|sprache",
    "missing_role": r"role|as a|rolle|actor|user type",
    "missing_benefit": r"benefit|so that|nutzen|damit|value",
    "duplicate": r"duplicate|similar|doppel|redundant|same requirement",
}


def _text(f: Any) -> str:
    return f"{f.type} {f.text} {f.evidence}".lower()


def detect(defect: dict[str, Any], req: Requirement, findings: list[Any]) -> tuple[bool, str]:
    """Was a planted defect reported? Returns (found, which layer found it: rules or model)."""
    t = defect["type"]
    hits: list[Any] = []
    if t in ("vague_en", "vague_de"):
        terms = [w.strip(" '") for w in re.split(r",|\s", defect.get("note", "")) if w.strip(" '")]
        hits = [f for f in findings if f.type == "ambiguity" and any(w.lower() in _text(f) for w in terms)]
    elif t == "missing_ac":
        if req.status == "incomplete" or not req.acceptance_criteria:
            hits = [f for f in findings if f.type == "completeness"] or ["status"]
    elif t == "untestable":
        hits = [f for f in findings if f.type == "testability" or re.search(KEYWORDS[t], _text(f))]
    elif t in ("contradicts_domain", "internal_contradiction"):
        hits = [
            f
            for f in findings
            if (f.type == "consistency" or re.search(KEYWORDS[t], _text(f)))
            and "duplicate" not in _text(f)
            and "language" not in _text(f)
        ]
    else:
        hits = [f for f in findings if re.search(KEYWORDS.get(t, r"$^"), _text(f))]
    if not hits:
        return False, ""
    layer = "rules" if any(isinstance(h, str) or "(rule check)" in h.text for h in hits) else "model"
    return True, layer


def match(
    catalog: list[dict[str, Any]], reqs: list[Requirement], minimum: float = 0.6
) -> dict[str, Requirement]:
    """Catalog key → extracted story, by the share of the catalog sentence's words found in the story text."""
    pairs = sorted(
        (
            (checks.overlap(c["sentence"], r.text() + " " + r.source.text), c["key"], r.id)
            for c in catalog
            for r in reqs
        ),
        reverse=True,
    )
    by_id = {r.id: r for r in reqs}
    out: dict[str, Requirement] = {}
    used: set[str] = set()
    for score, key, rid in pairs:
        if score >= minimum and key not in out and rid not in used:
            out[key] = by_id[rid]
            used.add(rid)
    return out


def _numbers(text: str) -> set[float]:
    return {float(n.replace(",", ".")) for n in re.findall(r"-?\d+(?:[.,]\d+)?", text)}


def evaluate(
    ws: Any,
    pdf: str | Path,
    catalog_path: str | Path,
    stage: str = "review",
    v2_pdf: str | Path | None = None,
    progress: Callable[[str], None] | None = None,
    design_limit: int = 0,
    max_retries: int | None = None,
    time_budget_min: float = 0,
) -> dict[str, Any]:
    """design_limit: in stage 'full', only the first N approved stories go on to test analysis and design (a small
    model needs hours for all). max_retries: override the Gate 2 design retries (0 = measure the first design)."""
    started = time.monotonic()
    if max_retries is not None:
        ws.settings.gates.max_retries = max_retries
    say = progress or (lambda m: None)
    cat = yaml.safe_load(Path(catalog_path).read_text(encoding="utf-8"))
    stories = cat["stories"]
    idx = ws.ingest()  # the review compares stories with the domain documents: make sure they are indexed
    say(f"knowledge base: {idx['stats']}")
    say(f"import {Path(pdf).name}")
    s = ws.import_file(pdf, progress=say)
    ws.confirm(s, "evaluation")
    orch = ws.orchestrator(
        lambda st: say(
            f"{st.agent:13} {st.action:28} {st.summary}"[:150]
            + (f"  ({st.ms / 1000:.0f} s)" if st.ms >= 1000 else "")
        )
    )
    ws.llm.on_slow = lambda msg: say(f"{'llm':13} {msg}")
    if time_budget_min:
        orch.deadline = started + time_budget_min * 60
        orch.design_deadline = started + 0.75 * time_budget_min * 60  # the last quarter is kept for judging
        say(
            f"time budget: {time_budget_min:g} min; test design stops after {0.75 * time_budget_min:g} min, "
            "judging after the full budget"
        )
    while allowed_steps(s, ws.settings.gates.max_retries)[0] in ("review", "gate1"):
        step = allowed_steps(s, ws.settings.gates.max_retries)[0]
        getattr(orch, f"_do_{step}")(s)
    s.save(ws.data)

    found = match(stories, s.requirements)
    res: dict[str, Any] = {
        "document": Path(pdf).name,
        "stage": stage,
        "run_id": s.run_id,
        "model": f"{ws.llm.name}:{ws.llm.model}",
        "llm_calls": ws.llm.usage.calls,
    }

    # ------------------------------------------------------------------ extraction
    expected_titles = {c["key"]: c["title"] for c in stories}
    noise = [
        r.id
        for r in s.requirements
        if any(re.search(r"\bpage \d+|confidential", c, re.I) for c in r.acceptance_criteria)
    ]
    ac_wrong = [
        k
        for k, r in found.items()
        if len(r.acceptance_criteria) != len(next(c for c in stories if c["key"] == k)["ac"])
    ]
    ids_ok = all(found[c["key"]].id == c["id"] for c in stories if c.get("id") and c["key"] in found)
    res["extraction"] = {
        "expected": len(stories),
        "extracted": len(s.requirements),
        "matched": len(found),
        "missing": [f"{k} {expected_titles[k]}" for k in expected_titles if k not in found],
        "extra": [f"{r.id} {r.title}" for r in s.requirements if r not in found.values()],
        "criteria_count_wrong": ac_wrong,
        "header_footer_in_criteria": noise,
        "explicit_ids_kept": ids_ok,
    }

    # ------------------------------------------------------------------ defects and Gate 1
    rows, by_layer = [], {}
    gate_ok = gate_total = 0
    for c in stories:
        r = found.get(c["key"])
        findings = s.reviews[r.id].findings if r and r.id in s.reviews else []
        for d in c["defects"]:
            hit, layer = detect(d, r, findings) if r else (False, "")
            rows.append(
                {
                    "story": c["key"],
                    "title": c["title"],
                    "defect": d["type"],
                    "expected_layer": d["layer"],
                    "found": hit,
                    "found_by": layer,
                }
            )
            b = by_layer.setdefault(d["layer"], [0, 0])
            b[0] += hit
            b[1] += 1
        if r and s.gate1 and c["gate1"] in ("pass", "fail"):
            gate_total += 1
            actual = "pass" if r.id in s.gate1.passed_ids else "fail"
            gate_ok += actual == c["gate1"]
            if actual != c["gate1"]:
                rows.append(
                    {
                        "story": c["key"],
                        "title": c["title"],
                        "defect": f"gate1 expected {c['gate1']}",
                        "expected_layer": "-",
                        "found": False,
                        "found_by": f"actual {actual}",
                        "why": [
                            f"{f.severity} {f.type}: {f.text[:110]}"
                            + (f" «{f.evidence[:40]}»" if f.evidence else "")
                            for f in findings
                        ]
                        + [f"score {s.reviews[r.id].score}"],
                    }
                )
    total = sum(b[1] for b in by_layer.values())
    res["defects"] = {
        "planted": total,
        "found": sum(b[0] for b in by_layer.values()),
        "detection_percentage": round(100 * sum(b[0] for b in by_layer.values()) / total, 1)
        if total
        else 0.0,
        "by_expected_layer": {k: f"{v[0]}/{v[1]}" for k, v in sorted(by_layer.items())},
        "gate1_correct": f"{gate_ok}/{gate_total}",
        "rows": rows,
    }

    # ------------------------------------------------------------------ duplicate threshold calibration
    keys = [c["key"] for c in stories if c["key"] in found]
    vecs = dict(zip(keys, ws.store.embedder.embed([found[k].text() for k in keys]), strict=True))
    sim = lambda a, b: sum(x * y for x, y in zip(vecs[a], vecs[b], strict=True))  # noqa: E731
    dup_pairs = {
        tuple(sorted((c["key"], p)))
        for c in stories
        for d in c["defects"]
        if d["type"] == "duplicate"
        for p in re.findall(r"\b[A-Z]\d+[a-z]?\b", d.get("note", ""))
        if c["key"] in vecs and p in vecs
    }
    pairs = [(sim(a, b), a, b) for i, a in enumerate(keys) for b in keys[i + 1 :]]
    others = sorted((p for p in pairs if (p[1], p[2]) not in dup_pairs), reverse=True)
    res["duplicates"] = {
        "threshold": ws.settings.rag.duplicate_threshold,
        "embedder": ws.store.embedder.name,
        "duplicate_pairs": [
            {"pair": f"{a} {b}", "similarity": round(sim(a, b), 3)} for a, b in sorted(dup_pairs)
        ],
        "most_similar_other_pairs": [
            {"pair": f"{a} {b}", "similarity": round(v, 3)} for v, a, b in others[:3]
        ],
    }

    # ------------------------------------------------------------------ the rest of the pipeline (stage full)
    if stage == "full":
        say("review results (printed now, so they are kept if the full run is stopped):")
        for line in render(res).splitlines():
            say(f"  {line}")
        if design_limit and len(s.approved_ids) > design_limit:
            res["design_limit"] = (
                f"test analysis and design for the first {design_limit} of {len(s.approved_ids)} approved stories"
            )
            s.approved_ids = s.approved_ids[:design_limit]
            say(res["design_limit"])
        generated: list = []
        try:
            point = orch.run(s)
            while point not in ("sign_off", "finish"):
                if point == "gate2_review":  # what the agents produced, before the stand-in person decides
                    generated = [c.model_copy(deep=True) for c in s.cases if c.status == "proposed"]
                {
                    "approve_changes": lambda: decisions.approve_changes(s, "evaluation"),
                    "gate1_review": lambda: decisions.gate1_done(s, "evaluation"),
                    "conditions_review": lambda: decisions.conditions_done(s, "evaluation"),
                    "gate2_review": lambda: decisions.gate2_done(
                        s, ws.settings.gates.gate2_min_judge, "evaluation"
                    ),
                }[point]()
                point = orch.run(s)
        except Exception as e:  # report what exists and the error, instead of stopping without any result
            import traceback

            last = [x for x in s.log if x.agent != "orchestrator"][-1:] or [None]
            res["error"] = {
                "message": f"{type(e).__name__}: {e}"[:300],
                "during": f"{last[0].agent} {last[0].action}" if last[0] else "?",
                "where": traceback.format_exc().strip().splitlines()[-3:-1],
            }
            say(f"ERROR during the full stage: {res['error']['message']}")
            if not generated:
                generated = [c.model_copy(deep=True) for c in s.cases if c.status == "proposed"]

    # ------------------------------------------------------------------ test design
    if stage == "full":
        live = [c for c in s.cases if c.status in ("kept", "edited", "proposed")]

        def boundaries(cases: list) -> tuple[list[dict[str, Any]], str]:
            rows = []
            for c in stories:
                r = found.get(c["key"])
                if not r or not c["boundaries"] or r.id not in s.approved_ids:
                    continue
                values: set[float] = set()
                for tc in (x for x in cases if x.req_id == r.id):
                    values |= _numbers(f"{tc.title} {tc.inputs}")
                rows.append(
                    {
                        "story": c["key"],
                        "expected": c["boundaries"],
                        "found": [b for b in c["boundaries"] if float(b) in values],
                        "techniques_used": sorted({x.technique for x in cases if x.req_id == r.id}),
                    }
                )
            total = sum(len(d["expected"]) for d in rows)
            return rows, f"{sum(len(d['found']) for d in rows)}/{total}"

        design, kept_bounds = boundaries(live)
        gen_rows, gen_bounds = boundaries(generated)
        gen_scores = [c.judge_score for c in generated if c.judge_score is not None]
        by_key = {r.id: k for k, r in found.items()}
        # diagnostics: why are boundary values missing, and does the judge contradict its own notes?
        log = [
            x for x in s.log if x.action in ("boundaries_missing", "generation_blocked", "boundaries_by_code")
        ]
        diag = []
        for row in gen_rows:
            miss = [b for b in row["expected"] if b not in row["found"]]
            if not miss:
                continue
            rid = found[row["story"]].id
            diag.append(
                {
                    "story": row["story"],
                    "missing": miss,
                    "requested": [
                        x.summary.split(": ", 1)[1]
                        for x in log
                        if x.action == "boundaries_missing" and x.summary.startswith(f"{rid}:")
                    ],
                    "by_code": [
                        x.summary.split(": ", 1)[1]
                        for x in log
                        if x.action == "boundaries_by_code" and x.summary.startswith(f"{rid}:")
                    ],
                    "blocked": [
                        x.summary.split(": ", 1)[1]
                        for x in log
                        if x.action == "generation_blocked" and x.summary.startswith(f"{rid}:")
                    ],
                    "bva_cases": [
                        f"{c.title[:60]} | inputs {c.inputs}"[:140]
                        for c in generated
                        if c.req_id == rid and c.technique == "boundary_value_analysis"
                    ][:6],
                }
            )
        contradicting = [
            c
            for c in generated
            if (c.judge_score or 0) <= 2
            and c.judge_notes
            and not any(CRITICISM.search(n) for n in c.judge_notes)
        ]
        titles = {r.id: r.title for r in s.requirements}
        other = []
        for c in s.cases:
            for n in c.judge_notes:
                m = re.search(r"another story\? \(([^)]+)\)", n)
                if m and len(other) < 6:
                    named = ", ".join(f"{x} {titles.get(x, '')}" for x in m.group(1).split(", "))
                    other.append(
                        f"{by_key.get(c.req_id, c.req_id)} {c.title[:50]} → {c.expected_result[:50]} | named: {named[:60]}"
                    )
        res["diagnostics"] = {
            "boundaries": diag,
            "other_story_examples": other,
            "judge_low_score_without_criticism": len(contradicting),
            "judge_examples": [
                f"{by_key.get(c.req_id, c.req_id)} {c.judge_score} {c.title[:50]} | {' / '.join(c.judge_notes)[:120]}"
                for c in contradicting[:3]
            ],
        }
        res["generated"] = {
            "cases": len(generated),
            "judge_average": round(sum(gen_scores) / len(gen_scores), 2) if gen_scores else 0.0,
            "boundary_coverage": gen_bounds,
            "stories": gen_rows,
            "conditions_with_cases": len({cid for c in generated for cid in c.condition_ids}),
            "negative": sum(c.test_type == "negative" for c in generated),
            "conditions_with_negative": len(
                {cid for c in generated if c.test_type == "negative" for cid in c.condition_ids}
            ),
            "without_pre_or_post": sum(1 for c in generated if not c.preconditions or not c.postconditions),
            "negative_missing": list(
                dict.fromkeys(x.summary for x in s.log if x.action == "negative_missing")
            ),
            "lowest_scored": [
                {
                    "story": by_key.get(c.req_id, c.req_id),
                    "technique": c.technique,
                    "title": c.title,
                    "expected": c.expected_result,
                    "score": c.judge_score,
                    "notes": c.judge_notes,
                }
                for c in sorted(generated, key=lambda c: c.judge_score or 0)[:8]
            ],
        }
        scores = [c.judge_score for c in live if c.judge_score is not None]
        capped: dict[str, int] = {}
        for c in s.cases:
            for n in c.judge_notes:
                if n.startswith("code check:"):
                    k = (
                        "other story"
                        if "another story" in n
                        else "duplicate"
                        if "duplicate" in n
                        else "incomplete"
                        if "no precondition" in n or "no postcondition" in n
                        else "vague"
                    )
                    capped[k] = capped.get(k, 0) + 1
        by_id = {r.id: k for k, r in found.items()}
        res["gate2_rows"] = [
            {
                "story": by_id.get(rid, rid),
                "title": s.req(rid).title,
                "passed": bool(s.gate2 and rid in s.gate2.passed_ids),
                **(s.gate2.details["stories"].get(rid, {}) if s.gate2 else {}),
                "removed_duplicates": sum(
                    1 for c in s.cases if c.req_id == rid and any("duplicate of" in n for n in c.judge_notes)
                ),
                "other_story": sum(
                    1 for c in s.cases if c.req_id == rid and any("another story" in n for n in c.judge_notes)
                ),
            }
            for rid in s.approved_ids
        ]
        res["left_out"] = "; ".join(x.summary for x in s.log if x.action == "time_budget")
        res["minutes"] = round((time.monotonic() - started) / 60, 1)
        res["design"] = {
            "boundary_coverage": kept_bounds,
            "stories": design,
            "judge": {
                "average": round(sum(scores) / len(scores), 2) if scores else 0.0,
                "cases": len(live),
                "gate2_passed": f"{len(s.gate2.passed_ids) if s.gate2 else 0}/{len(s.approved_ids)}",
                "capped": capped,
                "skipped_techniques": sum(1 for x in s.log if x.action == "skip_technique"),
            },
        }
        conds = s.live_conditions()
        covered = {cid for c in live for cid in c.condition_ids}
        crit = [(rid, k) for rid in s.approved_ids for k in s.req(rid).acceptance_criteria]
        in_cond = [x for x in crit if any(x[1] in c.criteria for c in s.conditions_for(x[0]))]
        res["analysis"] = {
            "conditions": len(conds),
            "shared_by_several_stories": sum(len(c.req_ids) > 1 for c in conds),
            "priority": {p: sum(c.priority == p for c in conds) for p in ("high", "medium", "low")},
            "criteria_in_conditions": f"{len(in_cond)}/{len(crit)}",
            "conditions_with_cases": f"{sum(c.id in covered for c in conds)}/{len(conds)}",
            "uncovered_conditions": [c.id for c in conds if c.id not in covered],
        }

    # ------------------------------------------------------------------ version 2
    if v2_pdf:
        say(f"import {Path(v2_pdf).name} as version 2")
        s2 = ws.import_file(v2_pdf, previous=s, progress=say)
        rep = s2.change_report
        kinds = {x["id"]: "changed" for x in rep["changed"]} | {
            x["id"]: "editorial" for x in rep["editorial"]
        }
        kinds |= {i: "unchanged" for i in rep["unchanged"]} | {i: "deleted" for i in rep["deleted"]}
        v2rows, ok, split_deleted = [], 0, 0
        for c in stories:
            r = found.get(c["key"])
            if not r:
                continue
            actual = kinds.get(r.id, "?")
            # a split story is fine as 'changed' (+1 added) or as 'deleted' (+2 added: both parts are new)
            accepted = {"changed", "deleted"} if c["v2"] == "split" else {c["v2"]}
            ok += actual in accepted
            split_deleted += c["v2"] == "split" and actual == "deleted"
            v2rows.append(
                {
                    "story": c["key"],
                    "title": c["title"],
                    "expected": c["v2"],
                    "actual": actual,
                    "ok": actual in accepted,
                }
            )
        res["impact"] = {
            "correct": f"{ok}/{len(v2rows)}",
            "added_expected": len(cat.get("v2_added", [])) + split_deleted,
            "added_actual": len(rep["added"]),
            "suspect_cases": len(rep["suspect_cases"]),
            "suspect_conditions": len(rep.get("suspect_conditions", [])),
            "rows": [x for x in v2rows if not x["ok"]],
        }
    failed = [x.summary for x in s.log if x.action == "llm_failed"]
    if failed:
        by_task: dict[str, int] = {}
        for f in failed:
            by_task[f.split(":", 1)[0]] = by_task.get(f.split(":", 1)[0], 0) + 1
        res["llm_failed"] = {"count": len(failed), "by_task": by_task, "first": failed[0]}
    res["llm_calls_review"] = res["llm_calls"]
    res["llm_calls"] = ws.llm.usage.calls  # all calls: review, design, judge, report and version 2
    res["minutes"] = round((time.monotonic() - started) / 60, 1)
    return res


def render(res: dict[str, Any]) -> str:
    e, d = res["extraction"], res["defects"]
    lines = [
        f"Evaluation of {res['document']} · stage {res['stage']} · {res['model']} · {res['llm_calls']} LLM calls"
        + (f" ({res['llm_calls_review']} in the review stage)" if res.get("llm_calls_review") else "")
        + (f" · {res['minutes']} min" if res.get("minutes") else ""),
        "",
        f"Extraction: {e['matched']}/{e['expected']} stories matched, {e['extracted']} extracted",
        f"  missing: {', '.join(e['missing']) or '-'}",
        f"  extra (not in the answer key): {', '.join(e['extra']) or '-'}",
        f"  wrong number of criteria: {', '.join(e['criteria_count_wrong']) or '-'}",
        f"  header/footer text in criteria: {', '.join(e['header_footer_in_criteria']) or '-'}",
        f"  explicit IDs kept: {'yes' if e['explicit_ids_kept'] else 'no'}",
        "",
        f"Requirement defects: {d['found']}/{d['planted']} found = {d['detection_percentage']}% "
        f"(defect detection percentage)",
        "  by expected layer: " + ", ".join(f"{k} {v}" for k, v in d["by_expected_layer"].items()),
        f"  Gate 1 decisions as expected: {d['gate1_correct']}",
        "",
        f"  {'story':5} {'title':26} {'defect / check':26} {'layer':6} result",
    ]
    for r in d["rows"]:
        mark = (
            f"found ({r['found_by']})"
            if r["found"]
            else ("MISSED" if r["expected_layer"] != "-" else r["found_by"])
        )
        lines.append(
            f"  {r['story']:5} {r['title'][:26]:26} {r['defect'][:26]:26} {r['expected_layer']:6} {mark}"
        )
        lines += [f"        {w}" for w in r.get("why", [])]
    if "duplicates" in res:
        dd = res["duplicates"]
        lines += [
            "",
            f"Duplicate search ({dd['embedder']}, threshold {dd['threshold']}): similarity of the known duplicates",
        ]
        lines += [f"  {x['pair']}: {x['similarity']}" for x in dd["duplicate_pairs"]]
        lines += ["  most similar pairs that are NOT duplicates:"]
        lines += [f"  {x['pair']}: {x['similarity']}" for x in dd["most_similar_other_pairs"]]
    if "llm_failed" in res:
        f = res["llm_failed"]
        lines += [
            "",
            f"Model calls that failed and were skipped: {f['count']} {f['by_task']}",
            f"  first: {f['first']}",
        ]
    if "error" in res:
        er = res["error"]
        lines += [
            "",
            f"ERROR during the full stage (after: {er['during']}): {er['message']}",
            *[f"  {w.strip()}" for w in er["where"]],
            "The results below cover what was done before the error.",
        ]
    if "design_limit" in res:
        lines += ["", f"Note: {res['design_limit']}"]
    if res.get("left_out"):
        lines += [f"Note: {res['left_out']}"]
    if "generated" in res:
        g = res["generated"]
        lines += [
            "",
            f"Test design as generated (before the Gate 2 decisions): {g['cases']} cases, judge average "
            f"{g['judge_average']}, boundary values {g['boundary_coverage']}, conditions with a case "
            f"{g['conditions_with_cases']}",
            f"  negative cases {g['negative']} of {g['cases']}; conditions with a negative case "
            f"{g['conditions_with_negative']}; cases without precondition or postcondition {g['without_pre_or_post']}"
            + (
                f"; still without a negative case: {'; '.join(g['negative_missing'])}"
                if g["negative_missing"]
                else ""
            ),
        ]
        lines += [f"  {x['story']}: expected {x['expected']}, generated {x['found']}" for x in g["stories"]]
        lines += ["  lowest-scored cases and the judge's reasons:"]
        for x in g["lowest_scored"]:
            lines.append(f"  {x['story']:5} {x['score']} {x['technique'][:20]:20} {x['title'][:60]}")
            lines.append(f"        expected: {x['expected'][:100]}")
            lines += [f"        judge: {n[:110]}" for n in x["notes"][:3]]
    if "diagnostics" in res:
        d = res["diagnostics"]
        lines += ["", "Diagnostics: missing boundary values (generated)"]
        for x in d["boundaries"]:
            lines.append(f"  {x['story']}: missing {x['missing']}")
            lines.append(f"        boundary check requested: {x['requested'] or 'nothing'}")
            lines.append(f"        generation blocked by the call limit: {x['blocked'] or 'no'}")
            lines.append(f"        created by code: {x.get('by_code') or 'nothing'}")
            lines += [f"        BVA case: {c}" for c in x["bva_cases"]] or ["        BVA case: none"]
        lines.append(
            f"  judge: {d['judge_low_score_without_criticism']} cases scored 2 or lower although no note criticises them"
        )
        if d.get("other_story_examples"):
            lines.append(
                "  'belongs to another story' examples (case → expected | story named by the check):"
            )
            lines += [f"        {e}" for e in d["other_story_examples"]]
        lines += [f"        {e}" for e in d["judge_examples"]]
    if "design" in res:
        lines += [
            "",
            f"Test design as kept (after the Gate 2 decisions): boundary values found {res['design']['boundary_coverage']}",
        ]
        if "judge" in res["design"]:
            j = res["design"]["judge"]
            lines += [
                f"  judge average {j['average']} over {j['cases']} kept cases; Gate 2 passed {j['gate2_passed']}; "
                f"capped by code checks {j['capped']}; techniques the model called not applicable and code skipped: "
                f"{j['skipped_techniques']}"
            ]
        lines += [
            f"  {x['story']}: expected {x['expected']}, found {x['found']}" for x in res["design"]["stories"]
        ]
        lines += [
            "  Gate 2 per story (cases kept, judge average, open conditions, removed duplicates, other story):"
        ]
        lines += [
            f"  {g['story']:5} {g['title'][:26]:26} {'pass' if g['passed'] else 'FAIL'}  {g.get('cases', 0)} cases, "
            f"avg {g.get('judge_avg', 0)}, open {g.get('uncovered_conditions', []) or '-'}, "
            f"dup {g['removed_duplicates']}, other {g['other_story']}"
            for g in res.get("gate2_rows", [])
        ]
    if "analysis" in res:
        a = res["analysis"]
        lines += [
            "",
            f"Test analysis: {a['conditions']} test conditions ({a['shared_by_several_stories']} shared by "
            f"several stories), priority {a['priority']}",
            f"  acceptance criteria covered by a condition: {a['criteria_in_conditions']}",
            f"  conditions covered by a test case: {a['conditions_with_cases']}"
            + (f" (open: {', '.join(a['uncovered_conditions'])})" if a["uncovered_conditions"] else ""),
        ]
    if "impact" in res:
        i = res["impact"]
        lines += [
            "",
            f"Impact analysis v2: {i['correct']} stories classified as expected, "
            f"added {i['added_actual']} (expected {i['added_expected']}), suspect test cases {i['suspect_cases']}, "
            f"suspect test conditions {i.get('suspect_conditions', 0)}",
        ]
        lines += [
            f"  {x['story']} {x['title'][:26]}: expected {x['expected']}, actual {x['actual']}"
            for x in i["rows"]
        ]
    return "\n".join(lines)
