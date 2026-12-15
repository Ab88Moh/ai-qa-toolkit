"""Mock LLM: deterministic, rule-based answers for every task.

It needs no model, no network and little memory, so the whole pipeline, the GUI and
the tests run on a 4 GB laptop and in CI. Answers follow the same JSON format as the
prompts in aiqa/prompts/, so a real model can replace the mock without code changes.
The rules are simple heuristics, good enough for demos and tests, not for real work.
"""

from __future__ import annotations

import difflib
import itertools
import json
import re
from collections.abc import Callable
from typing import Any

from ..checks import VAGUE
from ..textparse import (  # noqa: F401
    AC_HEAD,
    BULLET,
    GWT,
    PRIO,
    RULE_HEAD,
    SHALL,
    STORY_DE,
    STORY_EN,
    parse_items,
    story_starts,
)
from .base import LLM

Handler = Callable[[dict[str, Any]], dict[str, Any]]

STATE_WORDS = [
    "locked",
    "unlocked",
    "active",
    "inactive",
    "blocked",
    "draft",
    "submitted",
    "approved",
    "rejected",
    "open",
    "closed",
    "pending",
    "cancelled",
    "paid",
    "shipped",
    "gesperrt",
    "entsperrt",
    "aktiv",
    "inaktiv",
    "entwurf",
    "eingereicht",
    "genehmigt",
    "abgelehnt",
    "offen",
    "geschlossen",
    "bezahlt",
]
SEV_PENALTY = {"critical": 35, "major": 15, "minor": 5}


def _lang(payload: dict[str, Any]) -> str:
    return payload.get("lang") or (payload.get("story") or {}).get("lang") or "en"


def _numbers(text: str) -> list[int]:
    return [int(n) for n in re.findall(r"(?<![\w.])(\d{1,6})(?![\w.])", text)]


def _tok(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-zäöüß0-9]{3,}", text.lower())}


# --------------------------------------------------------------------------- extraction
def extract_stories(p: dict[str, Any]) -> dict[str, Any]:
    """Every 'As a … I want …' (or 'Als … möchte ich …') starts a story; without one, each 'The system shall …'
    at the start of a line does. The text up to the next story start belongs to that story."""
    text: str = p.get("section_text", "") + "\n"
    heading = p.get("heading") or ""
    starts = story_starts(text)
    stories: list[dict[str, Any]] = []
    for k, m in enumerate(starts):
        end = starts[k + 1].start() if k + 1 < len(starts) else len(text)
        segment = text[m.start() : end]
        crit, rules = parse_items(segment)
        g = m.groupdict()
        role, goal, benefit = (
            (g.get("role") or "").strip(),
            g["goal"].strip(),
            (g.get("benefit") or "").strip(),
        )
        prio = PRIO.search(segment)
        stories.append(
            {
                "title": heading if len(starts) == 1 and heading else goal[:60],
                "role": role,
                "goal": goal,
                "benefit": benefit,
                "acceptance_criteria": crit,
                "business_rules": rules,
                "priority": prio.group(2).capitalize() if prio else "",
                "source_text": m.group(0).strip(),
            }
        )
    return {"stories": stories}


def map_column(p: dict[str, Any]) -> dict[str, Any]:
    from ..adapters.excel import SYNONYMS

    col = str(p.get("column", "")).lower().strip()
    best, score = None, 0.0
    for field, names in SYNONYMS.items():
        for n in names:
            r = difflib.SequenceMatcher(None, col, n).ratio()
            if r > score:
                best, score = field, r
    return {"field": best if score >= 0.6 else None, "confidence": round(score, 2)}


# --------------------------------------------------------------------------- review / rewrite
def review_story(p: dict[str, Any]) -> dict[str, Any]:
    s = p["story"]
    lang = s.get("lang", "en")
    text = " ".join(
        [
            s.get("title", ""),
            s.get("goal", ""),
            *s.get("acceptance_criteria", []),
            *s.get("business_rules", []),
        ]
    )
    low = text.lower()
    f: list[dict[str, Any]] = []
    for w in VAGUE["en"] + VAGUE["de"]:
        if re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", low):
            f.append(
                {
                    "type": "ambiguity",
                    "severity": "major" if w not in ("etc", "usw") else "minor",
                    "text": f"Vague term '{w}' cannot be tested objectively.",
                    "evidence": w,
                }
            )
    if not s.get("acceptance_criteria"):
        f.append(
            {
                "type": "completeness",
                "severity": "critical",
                "text": "No acceptance criteria.",
                "evidence": "",
            }
        )
    if not s.get("goal"):
        f.append(
            {
                "type": "completeness",
                "severity": "major",
                "text": "Goal (I want …) is missing.",
                "evidence": "",
            }
        )
    if s.get("goal") and not s.get("role"):
        f.append(
            {"type": "completeness", "severity": "minor", "text": "Role (As a …) is missing.", "evidence": ""}
        )
    if s.get("goal") and not s.get("benefit"):
        f.append(
            {
                "type": "completeness",
                "severity": "minor",
                "text": "Benefit (so that …) is missing.",
                "evidence": "",
            }
        )
    if re.search(r"\b(tbd|tbc|todo|klären)\b|\?\?", low):
        f.append(
            {
                "type": "completeness",
                "severity": "critical",
                "text": "Open point (TBD) in the story.",
                "evidence": "TBD",
            }
        )
    if re.search(r"\band/or\b|\bund/oder\b", low):
        f.append(
            {
                "type": "ambiguity",
                "severity": "minor",
                "text": "'and/or' leaves the logic open.",
                "evidence": "and/or",
            }
        )
    if re.search(r"\[(measurable value|messbarer wert)\]", low):
        f.append(
            {
                "type": "completeness",
                "severity": "critical",
                "text": "Placeholder must be replaced by a measurable value.",
                "evidence": "[measurable value]",
            }
        )
    observable = (
        r"\b(then|dann|shown|displayed|angezeigt|error|fehler|status|state|wechselt|changes|executed|"
        r"ausgeführt|rejected|abgelehnt|locked|gesperrt|logged in|exported|exportiert)\b"
    )
    unmeasurable = [
        c
        for c in s.get("acceptance_criteria", [])
        if not _numbers(c) and not GWT.match(c) and not re.search(observable, c, re.I)
    ]
    for c in unmeasurable[:3]:
        f.append(
            {
                "type": "testability",
                "severity": "major",
                "text": "Criterion has no observable or measurable result.",
                "evidence": c,
            }
        )
    nums = _numbers(" ".join(s.get("acceptance_criteria", []) + s.get("business_rules", [])))
    if len(set(nums)) > 1 and p.get("check_consistency"):
        pass  # consistency with other documents is checked by the review agent's second tool
    return {"findings": f, "lang": lang}


def check_consistency(p: dict[str, Any]) -> dict[str, Any]:
    """Conflicting numbers are found by the rule check (checks.number_conflicts); the rule-based mock adds nothing
    here. A real model reports other contradictions with the domain documents."""
    return {"findings": []}


def rewrite_story(p: dict[str, Any]) -> dict[str, Any]:
    s, findings = p["story"], p.get("findings", [])
    de = s.get("lang") == "de"
    role = s.get("role") or ("Benutzer" if de else "user")
    goal = s.get("goal") or ("die Funktion nutzen" if de else "use the feature")
    out, qs = [], []
    for c in s.get("acceptance_criteria") or [goal]:
        if GWT.match(c):
            out.append(c)
            continue
        c2 = c
        for w in VAGUE["de" if de else "en"]:
            c2 = re.sub(
                rf"\b{re.escape(w)}\b", "[messbarer Wert]" if de else "[measurable value]", c2, flags=re.I
            )
        c2 = c2[0].lower() + c2[1:] if c2 else c2
        out.append(
            f"Gegeben ein {role} (Ziel: {goal}), dann {c2}"
            if de
            else f"Given a {role} (goal: {goal}), then {c2}"
        )
    for fd in findings:
        if fd["type"] == "ambiguity" and fd.get("evidence"):
            qs.append(
                f"Was genau bedeutet '{fd['evidence']}'? Bitte einen messbaren Wert angeben."
                if de
                else f"What exactly does '{fd['evidence']}' mean? Please give a measurable value."
            )
        elif fd["type"] == "completeness":
            qs.append(("Bitte ergänzen: " if de else "Please add: ") + fd["text"])
    return {"proposed_criteria": out, "questions": list(dict.fromkeys(qs))}


# --------------------------------------------------------------------------- test design
def analyse_story(s: dict[str, Any]) -> dict[str, Any]:
    text = " ".join([s.get("goal", ""), *s.get("acceptance_criteria", []), *s.get("business_rules", [])])
    low = text.lower()
    found = {w: m.start() for w in STATE_WORDS if (m := re.search(rf"\b{w}\b", low))}
    states = sorted(found, key=found.get)  # order of first mention, e.g. offen → genehmigt → bezahlt
    conds = [
        c
        for c in s.get("acceptance_criteria", []) + s.get("business_rules", [])
        if re.search(r"\b(if|when|and|or|unless|wenn|falls|und|oder)\b", c, re.I)
    ]
    return {
        "has_numbers": bool(_numbers(text)),
        "states": states,
        "conditions": len(conds),
        "gwt": sum(bool(GWT.match(c)) for c in s.get("acceptance_criteria", [])),
        "criteria": len(s.get("acceptance_criteria", [])),
    }


def choose_techniques(a: dict[str, Any], allowed: list[str]) -> list[str]:
    t = []
    if a["has_numbers"]:
        t += ["equivalence_partitioning", "boundary_value_analysis"]
    if a["conditions"] >= 2:
        t.append("decision_table")
    if len(a["states"]) >= 2:
        t.append("state_transition")
    if a["criteria"]:
        t.append("atdd")
    if not t:
        t = ["equivalence_partitioning"]
    return [x for x in t if x in allowed]


def design_decide(p: dict[str, Any]) -> dict[str, Any]:
    """Policy of the test design agent: analyse, retrieve, generate per technique, check coverage."""
    done = [h["action"] for h in p.get("history", [])]
    results = {h["action"]: h.get("result") for h in p.get("history", [])}
    if "analyse_story" not in done:
        return {"action": "analyse_story", "args": {}, "why": "Find numbers, rules and states first."}
    if "retrieve_domain_rules" not in done:
        return {"action": "retrieve_domain_rules", "args": {}, "why": "Business rules may define boundaries."}
    if "retrieve_similar_tests" not in done:
        return {"action": "retrieve_similar_tests", "args": {}, "why": "Reuse proven tests as examples."}
    plan = choose_techniques(results["analyse_story"], p.get("techniques", []))
    for t in plan:
        if f"gen_{t}" not in done:
            return {"action": f"gen_{t}", "args": {}, "why": _why(t, results["analyse_story"])}
    if "check_coverage" not in done:
        return {"action": "check_coverage", "args": {}, "why": "Every criterion needs at least one test."}
    gaps = (results.get("check_coverage") or {}).get("uncovered", [])
    if gaps and done.count("gen_atdd") < 2 and "atdd" in p.get("techniques", []):
        return {
            "action": "gen_atdd",
            "args": {"only": gaps},
            "why": "Close coverage gaps with acceptance tests.",
        }
    return {"action": "finish", "args": {}, "why": "All planned techniques applied and coverage checked."}


def _why(t: str, a: dict[str, Any]) -> str:
    return {
        "equivalence_partitioning": "The story contains numeric inputs that split into valid and invalid classes.",
        "boundary_value_analysis": "Numeric limits exist; defects cluster at boundaries.",
        "decision_table": f"{a['conditions']} conditions combine; a decision table covers their combinations.",
        "state_transition": f"States found: {', '.join(a['states'])}.",
        "atdd": "Acceptance criteria can be turned directly into acceptance tests.",
    }[t]


def _bounds(text: str) -> list[tuple[str, int]]:
    """Find numeric limits: ('min', n) means n is the smallest valid value, ('max', n) the largest."""
    low = text.lower()
    out: list[tuple[str, int]] = []
    for a, b in re.findall(r"(?:between|zwischen)\s+(\d+)\s+(?:and|und)\s+(\d+)", low):
        out += [("min", int(a)), ("max", int(b))]
    for n in re.findall(r"(?:at least|minimum|min\.?|mindestens|≥|>=)\s*(\d+)", low):
        out.append(("min", int(n)))
    for n in re.findall(r"(?:at most|maximum|max\.?|up to|höchstens|bis zu|≤|<=)\s*(\d+)", low):
        out.append(("max", int(n)))
    for n in re.findall(r"(\d+)\s+(?:failed|incorrect|wrong|invalid|fehlgeschlagene|falsche|ungültige)", low):
        out.append(("lock", int(n)))
    if not out:
        out = [("max", n) for n in _numbers(text)[:2]]
    return list(dict.fromkeys(out))


def _crit_for(s: dict[str, Any], n: int) -> str:
    for c in s.get("acceptance_criteria", []) + s.get("business_rules", []):
        if str(n) in c:
            return c
    return (s.get("acceptance_criteria") or [s.get("goal", "")])[0]


def _case(s, technique, title, inputs, action, expected, rationale, ctx_ids, pre=None, prio="medium"):
    from ..checks import test_type

    de = s.get("lang") == "de"
    kind = test_type(title, expected)
    who = s.get("role") or ("Nutzer" if de else "user")
    base = (
        [f"{who} ist angemeldet; Testdaten sind zurückgesetzt"]
        if de
        else [f"The {who} is logged in and the test data is reset"]
    )
    post = (
        (
            ["Eingabe wird nicht gespeichert; Zustand unverändert"]
            if de
            else ["The input is not stored; the state is unchanged"]
        )
        if kind == "negative"
        else (
            [f"Ergebnis bleibt erhalten: {expected[:60]}"]
            if de
            else [f"The result persists: {expected[:60]}"]
        )
    )
    return {
        "technique": technique,
        "title": title,
        "objective": (f"Prüft: {title}" if de else f"Checks: {title}") + f" ({technique.replace('_', ' ')})",
        "test_type": kind,
        "postconditions": post,
        "preconditions": (pre or []) + base,
        "inputs": inputs,
        "steps": [{"action": action, "expected": expected}],
        "expected_result": expected,
        "priority": prio,
        "rationale": rationale,
        "sources": ctx_ids,
    }


def design_generate(p: dict[str, Any]) -> dict[str, Any]:
    s, t = p["story"], p["technique"]
    de = s.get("lang") == "de"
    ctx_ids = [c["id"] for c in p.get("context", [])[:2]]
    negative = [o for o in p.get("only") or [] if str(o).startswith("negative case for")]
    if negative:  # one negative case per requested condition: the rule is violated
        cases = []
        for o in negative:
            key, _, text = str(o)[len("negative case for ") :].partition(": ")
            title = ("Verletzung: " if de else "Violation: ") + text[:70]
            exp = (
                f"Wird mit Fehlermeldung abgelehnt (Regel verletzt: {text[:60]})"
                if de
                else f"Rejected with an error message (rule violated: {text[:60]})"
            )
            cases.append(
                _case(
                    s,
                    t,
                    title,
                    {"violates": text[:60]},
                    "Enter input that violates the rule",
                    exp,
                    "Negative case: the condition is violated",
                    ctx_ids,
                )
            )
            if key.startswith("TCO-"):  # the request names the condition: link the case to it
                cases[-1]["condition_ids"] = [key]
        return {"cases": cases}
    goal = s.get("goal", "")
    text = " ".join([goal, *s.get("acceptance_criteria", []), *s.get("business_rules", [])])
    cases: list[dict[str, Any]] = []
    act = (
        (lambda v: f"Ausführen: {goal} mit Wert {v}") if de else (lambda v: f"Perform: {goal} with value {v}")
    )
    if t in ("equivalence_partitioning", "boundary_value_analysis"):
        for kind, n in _bounds(text):
            crit = _crit_for(s, n)
            if kind == "lock":
                vals = (
                    [(n - 1, False), (n, True)]
                    if t == "boundary_value_analysis"
                    else [(max(1, n // 2), False), (n + 2, True)]
                )
            elif kind == "min":
                vals = (
                    [(n - 1, False), (n, True)]
                    if t == "boundary_value_analysis"
                    else [(max(0, n - 5), False), (n + 5, True)]
                )
            else:
                vals = (
                    [(n, True), (n + 1, False)]
                    if t == "boundary_value_analysis"
                    else [(max(0, n - 5), True), (n + 10, False)]
                )
            for v, valid in vals:
                if kind == "lock":
                    exp = (
                        crit
                        if valid
                        else (
                            f"Kein Sperren nach {v} Versuchen" if de else f"Not triggered after {v} attempts"
                        )
                    )
                else:
                    exp = (
                        crit
                        if valid
                        else (
                            "Wert wird mit Fehlermeldung abgelehnt"
                            if de
                            else "Value is rejected with an error message"
                        )
                    )
                label = ("gültig" if valid else "ungültig") if de else ("valid" if valid else "invalid")
                name = (
                    "Grenzwert"
                    if (de and t == "boundary_value_analysis")
                    else ("Boundary" if t == "boundary_value_analysis" else ("Klasse" if de else "Partition"))
                )
                cases.append(
                    _case(
                        s,
                        t,
                        f"{name} {v} ({label})",
                        {"value": v},
                        act(v),
                        exp,
                        f"{'Boundary' if t == 'boundary_value_analysis' else 'Partition'} around {n} from: {crit}",
                        ctx_ids,
                        prio="high" if t == "boundary_value_analysis" else "medium",
                    )
                )
        if not cases:
            cases.append(
                _case(
                    s,
                    t,
                    "Valid input" if not de else "Gültige Eingabe",
                    {"input": "valid"},
                    act("valid"),
                    (s.get("acceptance_criteria") or [goal])[0],
                    "One valid class",
                    ctx_ids,
                )
            )
            cases.append(
                _case(
                    s,
                    t,
                    "Empty input" if not de else "Leere Eingabe",
                    {"input": ""},
                    act("''"),
                    "Rejected with an error message" if not de else "Mit Fehlermeldung abgelehnt",
                    "Invalid class: empty",
                    ctx_ids,
                )
            )
    elif t == "decision_table":
        conds = [
            c
            for c in s.get("acceptance_criteria", []) + s.get("business_rules", [])
            if re.search(r"\b(if|when|and|or|unless|wenn|falls|und|oder)\b", c, re.I)
        ][:3]
        for i, combo in enumerate(itertools.product([True, False], repeat=len(conds)), 1):
            inputs = {f"C{j + 1}": v for j, v in enumerate(combo)}
            hits = [cond for cond, v in zip(conds, combo, strict=True) if v]
            exp = (
                "; ".join(hits)
                if hits
                else (
                    "Keine Regel greift: Eingabe wird akzeptiert"
                    if de
                    else "No rule applies: input is accepted"
                )
            )
            cases.append(
                _case(
                    s,
                    t,
                    f"{'Regel' if de else 'Rule'} R{i}: "
                    + ", ".join(f"C{j + 1}={'T' if v else 'F'}" for j, v in enumerate(combo)),
                    inputs,
                    "; ".join(conds),
                    exp,
                    "Full decision table over: " + " | ".join(conds),
                    ctx_ids,
                )
            )
    elif t == "state_transition":
        a = analyse_story(s)
        st = a["states"] or ["initial", "final"]
        for x, y in zip(st, st[1:], strict=False):
            cases.append(
                _case(
                    s,
                    t,
                    f"{x} → {y}",
                    {"from": x, "to": y},
                    act(f"{x}->{y}"),
                    f"{'Status ist' if de else 'State is'} '{y}'",
                    f"Valid transition {x}→{y}",
                    ctx_ids,
                )
            )
        cases.append(
            _case(
                s,
                t,
                f"{st[-1]} → {st[0]} ({'ungültig' if de else 'invalid'})",
                {"from": st[-1], "to": st[0]},
                act(f"{st[-1]}->{st[0]}"),
                "Transition is not allowed" if not de else "Übergang ist nicht erlaubt",
                "Invalid transition (0-switch coverage plus one invalid)",
                ctx_ids,
            )
        )
    elif t == "atdd":
        only = set(p.get("only") or [])
        items = s.get("acceptance_criteria", []) + (s.get("business_rules", []) if only else [])
        for c in items:
            if only and c not in only:
                continue
            g = re.match(
                r"(?:given|gegeben(?: sei)?)\s+(.*?),?\s+(?:when|wenn)\s+(.*?),?\s+(?:then|dann)\s+(.*)",
                c,
                re.I,
            )
            pre, action, exp = (g.group(1), g.group(2), g.group(3)) if g else ("", goal, c)
            cases.append(
                _case(
                    s,
                    t,
                    c[:70],
                    {},
                    action,
                    exp,
                    "Acceptance test from criterion",
                    ctx_ids,
                    pre=[pre] if pre else [],
                    prio="high",
                )
            )
    return {"cases": cases}


# --------------------------------------------------------------------------- judge
def judge_score(p: dict[str, Any]) -> dict[str, Any]:
    c, s = p["case"], p["story"]
    notes, score = [], 5.0
    if not c.get("expected_result"):
        score -= 2
        notes.append("No expected result.")
    if not c.get("steps"):
        score -= 1
        notes.append("No steps.")
    low = c.get("expected_result", "").lower()
    if any(re.search(rf"\b{re.escape(w)}\b", low) for w in VAGUE["en"] + VAGUE["de"]):
        score -= 1
        notes.append("Expected result contains a vague term.")
    support = " ".join(
        [s.get("goal", ""), *s.get("acceptance_criteria", []), *s.get("business_rules", [])]
        + [x["text"] for x in p.get("context", [])]
    )
    exp_t = _tok(c.get("expected_result", ""))
    generic = {
        "rejected",
        "error",
        "message",
        "abgelehnt",
        "fehlermeldung",
        "state",
        "status",
        "rule",
        "regel",
        "does",
        "not",
        "apply",
        "action",
        "triggered",
        "after",
        "attempts",
        "transition",
        "allowed",
        "nicht",
        "erlaubt",
        "kein",
        "sperren",
        "versuchen",
        "greift",
        "with",
        "mit",
        "wird",
        "value",
        "wert",
        "keine",
        "eingabe",
        "akzeptiert",
        "input",
        "accepted",
        "applies",
    }
    specific = exp_t - generic
    grounded = not specific or len(specific & _tok(support)) / len(specific) >= 0.5
    if not grounded:
        score -= 1.5
        notes.append("Expected result is not supported by the story or a source document.")
    return {"score": max(1.0, min(5.0, score)), "notes": notes, "grounded": grounded}


# --------------------------------------------------------------------------- orchestrator, impact, report, tools
def orchestrator_decide(p: dict[str, Any]) -> dict[str, Any]:
    allowed = p.get("allowed", [])
    return {"action": allowed[0] if allowed else "finish", "why": "Next step in the standard order."}


def impact_classify(p: dict[str, Any]) -> dict[str, Any]:
    old, new = p["old"], p["new"]
    r = difflib.SequenceMatcher(None, old.lower(), new.lower()).ratio()
    same_numbers = sorted(_numbers(old)) == sorted(_numbers(new))
    neg = lambda t: len(re.findall(r"\b(not|no|never|nicht|kein|keine|nie)\b", t.lower()))  # noqa: E731
    if r >= 0.9 and same_numbers and neg(old) == neg(new):
        return {
            "kind": "editorial",
            "reason": f"Wording only (similarity {r:.2f}), numbers and negations unchanged.",
        }
    why = (
        "numbers changed"
        if not same_numbers
        else ("negation changed" if neg(old) != neg(new) else f"similarity {r:.2f}")
    )
    return {"kind": "changed", "reason": f"Meaning differs: {why}."}


def report_summary(p: dict[str, Any]) -> dict[str, Any]:
    m = p["metrics"]
    summary = (
        f"{m['stories']} stories from {m['source']} were reviewed; {m['gate1_passed']} passed Gate 1 "
        f"({m['overrides']} by override). {m['cases_kept']} test cases were kept using {m['techniques']} techniques, "
        f"covering {m['coverage']:.0%} of the approved stories with an average judge score of {m['judge_avg']:.1f}/5. "
        f"Ready for test execution: {'yes' if m['ready'] else 'no'}."
    )
    risks = []
    if m["overrides"]:
        risks.append(f"{m['overrides']} stories passed Gate 1 only by override.")
    if m["coverage"] < 1:
        risks.append("Some approved stories have no kept test case.")
    if m.get("ungrounded"):
        risks.append(f"{m['ungrounded']} test cases have expected results without a source.")
    risks.append(
        "Test cases were generated by an AI model and reviewed by a person; they have not been executed."
    )
    lessons = [f"Most frequent requirement finding: {m['top_finding']}."] if m.get("top_finding") else []
    return {"summary": summary, "risks": risks, "lessons": lessons}


def tool_explain(p: dict[str, Any]) -> dict[str, Any]:
    r = p["ranking"]
    if not r:
        return {"explanation": "No tool could be measured.", "doc_notes": {}}
    top = r[0]
    lines = [f"{top['tool']} ranks first with {top['total']:.0f}/100."]
    for x in r[1:]:
        weakest = min(("quality", "speed", "cost", "effort"), key=lambda k: x["scores"][k])
        lines.append(f"{x['tool']}: {x['total']:.0f}/100, weakest on {weakest}.")
    names = {x["tool"] for x in r}
    notes = {
        d["tool"]: f"{d['text'][:160]} (source: {d.get('source', '')})"
        for d in p.get("docs", [])
        if d.get("tool") in names
    }
    return {"explanation": " ".join(lines), "doc_notes": notes}


def agent_decide(p: dict[str, Any]) -> dict[str, Any]:
    """Generic policy: follow the suggested order, skip tools already called, then finish."""
    done = {h["action"] for h in p.get("history", [])}
    for t in p.get("suggested_order", []):
        if t not in done and t in p.get("tools", []):
            return {"action": t, "args": {}, "why": f"Next step of the {p.get('agent')} agent."}
    return {"action": "finish", "args": {}, "why": "All steps done."}


def tool_selection_decide(p: dict[str, Any]) -> dict[str, Any]:
    """Benchmark, re-run once with more repetitions if results are noisy, then rank and explain."""
    hist = p.get("history", [])
    done = [h["action"] for h in hist]
    if "retrieve_tool_docs" not in done:
        return {
            "action": "retrieve_tool_docs",
            "args": {},
            "why": "Read documentation and earlier results first.",
        }
    if "run_benchmark" not in done:
        return {"action": "run_benchmark", "args": {}, "why": "Measure every candidate on the same task."}
    last = [h for h in hist if h["action"] == "run_benchmark"][-1]["result"]
    noisy = isinstance(last, dict) and last.get("max_cv", 0) > 0.15
    if noisy and done.count("run_benchmark") < 2:
        return {
            "action": "run_benchmark",
            "args": {"extra_repetitions": 2},
            "why": "Results are noisy (CV > 15%).",
        }
    for t in ("rank", "explain"):
        if t not in done:
            return {"action": t, "args": {}, "why": f"{t.capitalize()} the measured results."}
    return {"action": "finish", "args": {}, "why": "Ranking and explanation ready."}


def design_plan(p: dict[str, Any]) -> dict[str, Any]:
    """One decision per story: which techniques fit, and why."""
    a = p["analysis"]
    return {
        "techniques": [
            {"technique": t, "why": _why(t, a)} for t in choose_techniques(a, p.get("techniques", []))
        ]
    }


def judge_batch(p: dict[str, Any]) -> dict[str, Any]:
    """Score all cases of one story in one answer."""
    out = []
    for c in p.get("cases", []):
        r = judge_score({"case": c, "story": p["story"], "context": p.get("context", [])})
        out.append({"id": c["id"], **r})
    return {"scores": out}


def _condition_title(c: str) -> str:
    """The whole criterion (shortened), so the condition keeps its 'if' or 'given' part."""
    t = re.sub(r"^\s*(given|gegeben(?: sei)?)\s+", "", c.strip(), flags=re.I).rstrip(".")
    t = t[0].upper() + t[1:] if t else c
    return t if len(t) <= 90 else t[:87] + "…"


def analysis_conditions(p: dict[str, Any]) -> dict[str, Any]:
    """One condition per acceptance criterion and per business rule, with fitting technique hints."""
    out = []
    for s in p.get("stories", []):
        story = analyse_story(s)
        for kind, items in (
            ("criterion", s.get("acceptance_criteria", [])),
            ("rule", s.get("business_rules", [])),
        ):
            for c in items:
                a = analyse_story({"goal": "", "acceptance_criteria": [c], "business_rules": []})
                hints = choose_techniques(a, ["equivalence_partitioning", "boundary_value_analysis", "atdd"])
                if story["conditions"] >= 2 and re.search(
                    r"\b(if|when|and|or|wenn|falls|und|oder)\b", c, re.I
                ):
                    hints.append("decision_table")
                if len(story["states"]) >= 2 and any(
                    re.search(rf"\b{w}\b", c.lower()) for w in story["states"]
                ):
                    hints.append("state_transition")
                out.append(
                    {
                        "title": _condition_title(c),
                        "description": f"{s.get('title', '')}: {c}"
                        if kind == "criterion"
                        else f"Business rule: {c}",
                        "req_ids": [s["id"]],
                        "criteria": [c],
                        "technique_hints": list(dict.fromkeys(hints)),
                    }
                )
    return {"conditions": out}


def review_duplicate(p: dict[str, Any]) -> dict[str, Any]:
    """Same requirement if most specific words of each story occur in the other (EN and DE stems)."""
    from .. import checks

    a, b = p.get("story", ""), p.get("other", "")
    share = min(checks.overlap(a, b), checks.overlap(b, a))
    return {
        "duplicate": share >= 0.5,
        "reason": f"{share:.0%} of the specific words are shared"
        + ("" if share >= 0.5 else ": related, not the same"),
    }


HANDLERS: dict[str, Handler] = {
    "review.duplicate": review_duplicate,
    "analysis.conditions": analysis_conditions,
    "design.plan": design_plan,
    "judge.batch": judge_batch,
    "agent.decide": agent_decide,
    "tool_selection.decide": tool_selection_decide,
    "extract.stories": extract_stories,
    "excel.map_column": map_column,
    "review.story": review_story,
    "review.consistency": check_consistency,
    "rewrite.story": rewrite_story,
    "design.decide": design_decide,
    "design.generate": design_generate,
    "judge.score": judge_score,
    "orchestrator.decide": orchestrator_decide,
    "impact.classify": impact_classify,
    "report.summary": report_summary,
    "tool_selection.explain": tool_explain,
}


class MockLLM(LLM):
    name = "mock"

    def __init__(self) -> None:
        super().__init__("rules", 0.0)

    def _call(self, task, system, user, payload, temperature):
        if task not in HANDLERS:
            raise KeyError(f"mock has no handler for task {task}")
        out = HANDLERS[task](payload)
        return out, len(user) // 4, len(json.dumps(out, ensure_ascii=False)) // 4
