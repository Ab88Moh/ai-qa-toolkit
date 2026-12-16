"""Agent 4 · Test design: decides which ISTQB techniques fit a story, retrieves business rules and
similar past tests (RAG), generates test cases per technique for the story's approved test conditions,
links every case to the conditions it covers, checks coverage and closes gaps."""

from __future__ import annotations

import re
from typing import Any

from .. import checks
from ..llm.mock import analyse_story, choose_techniques
from ..schemas import AgentStep, Requirement, TestCase, TestCondition, TestStep
from .base import ToolAgent
from .review import STORY_FIELDS

TECHNIQUES = [
    "equivalence_partitioning",
    "boundary_value_analysis",
    "decision_table",
    "state_transition",
    "atdd",
]


NOT_APPLICABLE = re.compile(
    r"not applicable|does not (provide|involve|describe|have|mention) any|no (numeric|basis|states?\b)"
    r"|there are no multiple|nicht anwendbar|keine (zahlen|zustände)",
    re.I,
)


LIMIT = re.compile(
    r"\b(at least|at most|up to|more than|less than|fewer than|between|maximum|minimum|exactly|within"
    r"|mindestens|höchstens|bis zu|mehr als|weniger als|zwischen|genau|innerhalb)\b[^.;]{0,25}?\d",
    re.I,
)


def _tokens(t: str) -> set[str]:
    return set(re.findall(r"[a-zäöüß0-9]{3,}", t.lower()))


class TestDesignAgent(ToolAgent):
    __test__ = False
    name = "test_design"
    decide_task = "design.decide"
    max_steps = 14
    code_policy = None  # the technique choice is always made by the LLM

    def __init__(
        self,
        llm,
        store=None,
        techniques: list[str] | None = None,
        max_gen_calls: int = 6,
        log=None,
        lang_out: str = "auto",
        mode: str = "efficient",
    ):
        super().__init__(llm, log, mode)
        self.store = store
        self.techniques = techniques or TECHNIQUES
        self.max_gen = max_gen_calls
        self.lang_out = lang_out

    def tools(self):
        story = self.req.model_dump(include=STORY_FIELDS)
        if self.lang_out in ("en", "de"):
            story["lang"] = self.lang_out
        tools: dict[str, Any] = {}

        tools["analyse_story"] = lambda: analyse_story(story)

        def retrieve_domain_rules() -> list[dict[str, Any]]:
            if self.store is None:
                return []
            hits = self.store.search(
                "domain_docs",
                f"{self.req.title} {self.req.goal} " + " ".join(self.req.acceptance_criteria),
                k=3,
            )
            return [{"id": h["id"], "source": h["source"], "text": h["text"]} for h in hits]

        def retrieve_similar_tests() -> list[dict[str, Any]]:
            if self.store is None:
                return []
            hits = self.store.search("test_history", f"{self.req.title} {self.req.goal}", k=5)
            own = self.req.text()
            # a past test of another story is a bad example: the model copies it (lockout tests for passwords)
            return [
                {"id": h["id"], "doc_type": h.get("doc_type"), "text": h["text"]}
                for h in hits
                if checks.overlap(_record_topic(h["text"]), own) >= 0.5
            ]

        tools["retrieve_domain_rules"] = retrieve_domain_rules
        tools["retrieve_similar_tests"] = retrieve_similar_tests

        def make_gen(t: str):
            def gen(only: list[str] | None = None) -> dict[str, Any]:
                if self._gen_calls >= self.max_gen:
                    self.log(  # log only: shows in the evaluation when a repair request was not sent
                        AgentStep(
                            agent=self.name,
                            action="generation_blocked",
                            summary=f"{self.req.id}: gen_{t} not sent, limit of {self.max_gen} calls"
                            + (f" (asked for: {'; '.join(only)[:150]})" if only else ""),
                        )
                    )
                    return {"error": f"limit of {self.max_gen} generation calls reached", "cases": []}
                self._gen_calls += 1
                ctx = self.last("retrieve_domain_rules", []) + [
                    {"id": x["id"], "text": x["text"]} for x in self.last("retrieve_similar_tests", [])
                ]
                out = self.ask(
                    "design.generate",
                    {
                        "story": story,
                        "technique": t,
                        "context": ctx,
                        "only": only or [],
                        "conditions": [
                            {"id": c.id, "title": c.title, "criteria": c.criteria} for c in self.conditions
                        ],
                        "already_written": [
                            f"{c.title} → {c.expected_result}"[:160]
                            for c in [*self.cases, *(x for x in self.all_cases if x.req_id == self.req.id)]
                            if c.status not in ("rejected", "obsolete")
                        ][:30],
                        "examples": [
                            x["text"]
                            for x in self.last("retrieve_similar_tests", [])
                            if x.get("doc_type") == "test"
                        ][:3],
                        "feedback": self.feedback,
                    },
                    {"cases": []},
                )
                self._add(t, out.get("cases", []))
                return out

            return gen

        for t in self.techniques:
            tools[f"gen_{t}"] = make_gen(t)

        def check_coverage() -> dict[str, Any]:
            linked = {cid for x in self.cases for cid in x.condition_ids}
            uncovered = []
            for c in self.req.acceptance_criteria:
                ct = _tokens(c)
                hit = any(
                    len(ct & _tokens(x.expected_result + " " + x.rationale + " " + x.title)) / max(1, len(ct))
                    >= 0.5
                    for x in self.cases
                )
                if not hit:
                    uncovered.append(c)
            open_conditions = [c for c in self.conditions if c.id not in linked]
            for c in open_conditions:  # a condition without a case: its criteria are gaps too
                uncovered += [k for k in (c.criteria or [c.title]) if k not in uncovered]
            return {
                "criteria": len(self.req.acceptance_criteria),
                "uncovered": uncovered,
                "uncovered_conditions": [c.id for c in open_conditions],
                "n_cases": len(self.cases),
            }

        tools["check_coverage"] = check_coverage

        def check_boundaries(log: bool = True) -> dict[str, Any]:
            """2-value boundary value analysis (ISTQB 4.2.2): every numeric limit in the criteria needs the boundary
            value and its nearest neighbour on the other side. Lists the values no case uses yet."""
            missing = self._missing_boundaries()
            if missing and log:  # log only: the evaluation shows what was requested
                self.log(
                    AgentStep(
                        agent=self.name,
                        action="boundaries_missing",
                        summary=f"{self.req.id}: " + ", ".join(_fmt(m["value"]) for m in missing),
                    )
                )
            return {"missing": missing}

        tools["check_boundaries"] = check_boundaries

        def check_negative() -> dict[str, Any]:
            """Every test condition that can be violated needs at least one negative case (invalid input, violated
            rule, invalid transition). Without conditions, every criterion that can be violated counts."""
            items = (
                [(c.id, " ".join([c.title, *c.criteria])) for c in self.conditions]
                if self.conditions
                else [(k, k) for k in self.req.acceptance_criteria + self.req.business_rules]
            )
            missing = []
            for key, text in items:
                if not checks.has_invalid_side(text):
                    continue
                linked = [
                    x
                    for x in self.cases
                    if (key in x.condition_ids) or (not self.conditions and _covers_text(x, text))
                ]
                if not any(x.test_type == "negative" for x in linked):
                    missing.append({"key": key, "text": text})
            return {"missing": missing}

        tools["check_negative"] = check_negative
        return tools

    def _add(self, technique: str, raw: list[dict[str, Any]]) -> None:
        seen = {(c.technique, c.title.lower(), c.expected_result.lower()) for c in self.cases}
        for x in raw:
            if not isinstance(x, dict):
                continue
            x = normalise_case(
                x
            )  # models answer in many shapes: text instead of lists, lists instead of objects
            key = (technique, x["title"].lower(), x["expected_result"].lower())
            if key in seen or not x["expected_result"]:
                continue
            seen.add(key)
            n = len([c for c in self.all_cases if c.req_id == self.req.id]) + len(self.cases) + 1
            self.cases.append(
                TestCase(
                    id=f"TC-{self.req.id}-{n:02d}",
                    req_id=self.req.id,
                    technique=technique,
                    title=x["title"][:120],
                    preconditions=x["preconditions"],
                    postconditions=x["postconditions"],
                    objective=x["objective"][:300],
                    test_type=x["test_type"] or checks.test_type(x["title"], x["expected_result"]),
                    inputs=x["inputs"],
                    steps=[TestStep(**st) for st in x["steps"]],
                    expected_result=x["expected_result"],
                    priority=x["priority"],
                    lang=self.req.lang if self.lang_out == "auto" else self.lang_out,
                    rationale=x["rationale"],
                    sources=x["sources"],
                    condition_ids=self._link(x),
                )
            )

    def _ensure_negative(self, tools: dict[str, Any]) -> None:
        """Ask once for a negative case per condition that has none; what is still missing is reported."""
        missing = self.call(
            tools, "check_negative", why="Each condition that can be violated needs a negative case."
        )["missing"]
        if not missing:
            return
        tech = "equivalence_partitioning" if "equivalence_partitioning" in self.techniques else "atdd"
        if tech not in self.techniques:
            return
        only = [f"negative case for {m['key']}: {m['text'][:160]}" for m in missing]
        self.call(
            tools, f"gen_{tech}", {"only": only}, "Add negative cases (invalid input or violated rule)."
        )
        still = tools["check_negative"]()["missing"]
        if still:  # log only: the report and the evaluation show conditions without a negative case
            self.log(
                AgentStep(
                    agent=self.name,
                    action="negative_missing",
                    summary=f"{self.req.id}: " + ", ".join(m["key"] for m in still)[:200],
                )
            )

    def _ensure_boundaries(self, tools: dict[str, Any]) -> None:
        """2-value BVA for every numeric limit: ask the model once for missing values, then code adds the rest."""
        bva = "boundary_value_analysis"
        if bva in self.techniques:
            missing = self.call(tools, "check_boundaries", why="Each limit needs both boundary values.")[
                "missing"
            ]
            if missing:
                only = [
                    f"boundary value {_fmt(m['value'])} ({m['label']}) for: {m['criterion']}" for m in missing
                ]
                self.call(
                    tools, f"gen_{bva}", {"only": only}, "Add the missing boundary values (2-value BVA)."
                )
                still = self._missing_boundaries()
                if still:  # the model wrote general cases without values: code adds the exact boundary cases
                    self._code_boundaries(still)

    def _missing_boundaries(self) -> list[dict[str, Any]]:
        seen: set[float] = set()
        for x in self.cases:
            seen |= _values(f"{x.title} {x.inputs}")
        missing: list[dict[str, Any]] = []
        for k in self.req.acceptance_criteria + self.req.business_rules:
            for p in boundary_points(k):
                if p["value"] not in seen and not any(m["value"] == p["value"] for m in missing):
                    missing.append({**p, "criterion": k})
        return missing

    def _code_boundaries(self, missing: list[dict[str, Any]]) -> None:
        """Boundary values the model did not write: code creates them from the limit (the judge scores them)."""
        raw = []
        for m in missing:
            v, crit = _fmt(m["value"]), m["criterion"]
            if m["inside"]:
                expected = f"For {v}: {crit}"
            elif m["label"].startswith("outside"):
                expected = f"{v} is outside the limit in '{crit}': the value is not accepted"
            else:
                expected = f"For {v} the rule does not apply ({m['label']}): {crit}"
            raw.append(
                {
                    "title": f"Boundary {v} ({m['label']})"[:120],
                    "inputs": {"value": m["value"]},
                    "steps": [{"action": f"Use the value {v}", "expected": expected}],
                    "expected_result": expected,
                    "priority": "high",
                    "rationale": "created by code (2-value BVA): the model did not write this boundary value",
                    "test_type": "positive" if m["inside"] else "negative",
                    "objective": f"Checks the boundary value {v} ({m['label']}) of: {crit}"[:300],
                    "preconditions": [
                        f"The story '{self.req.title}' is implemented and the test data is reset"
                    ],
                    "postconditions": (
                        ["The input is processed as in the expected result"]
                        if m["inside"]
                        else ["The input is not stored or processed; the state is unchanged"]
                    ),
                }
            )
        self._add("boundary_value_analysis", raw)
        self.log(
            AgentStep(
                agent=self.name,
                action="boundaries_by_code",
                summary=f"{self.req.id}: " + ", ".join(_fmt(m["value"]) for m in missing),
            )
        )

    def _link(self, x: dict[str, Any]) -> list[str]:
        """The conditions a case covers: the model's choice if valid, otherwise the closest condition (code)."""
        if not self.conditions:
            return []
        valid = {c.id for c in self.conditions}
        given = [str(c) for c in x.get("condition_ids", []) or [] if str(c) in valid]
        if given:
            return list(dict.fromkeys(given))
        # what the case tests: title, steps and expected result (preconditions are often generic setup such as
        # "customer is logged in", which would pull every case to the condition that mentions the customer)
        text = " ".join(
            [str(x.get("title", "")), str(x.get("expected_result", "")), str(x.get("rationale", ""))]
            + [str(s.get("action", "")) for s in x.get("steps", []) if isinstance(s, dict)]
        )
        best = max(self.conditions, key=lambda c: checks.overlap(" ".join([c.title, *c.criteria]), text))
        return [best.id]

    def design(
        self,
        req: Requirement,
        existing: list[TestCase] | None = None,
        feedback: list[str] | None = None,
        conditions: list[TestCondition] | None = None,
    ) -> tuple[list[TestCase], list[dict[str, str]]]:
        """Return (new test cases, technique decisions with reasons). Cases link to the given test conditions."""
        self.req, self.cases, self.all_cases, self._gen_calls = req, [], existing or [], 0
        self.conditions = conditions or []
        self.feedback = feedback or []
        if self.mode == "efficient":
            hist = self._efficient()
        else:
            hist = self.loop(
                {"story_id": req.id, "task": "design test cases"},
                extra={"story": req.model_dump(include=STORY_FIELDS), "techniques": self.techniques},
            )
            tools = self.tools()
            self._ensure_boundaries(
                tools
            )  # guardrails: boundary values and negative cases also when the model decides
            self._ensure_negative(tools)
        why = [{"tool": h["action"], "why": h.get("why", "")} for h in hist if h["action"].startswith("gen_")]
        return self.cases, why

    def _efficient(self) -> list[dict[str, Any]]:
        """Code runs the fixed steps; one LLM call ('design.plan') chooses the techniques and says why."""
        tools = self.tools()
        self.history = []
        analysis = self.call(tools, "analyse_story", why="Find numbers, rules and states first.")
        self.call(tools, "retrieve_domain_rules", why="Business rules may define boundaries.")
        self.call(tools, "retrieve_similar_tests", why="Reuse proven tests as examples.")
        before = self.llm.usage.tokens
        plan = self.ask(
            "design.plan",
            {
                "story": self.req.model_dump(include=STORY_FIELDS),
                "analysis": analysis,
                "techniques": self.techniques,
                "domain_rules": [x["text"][:300] for x in self.last("retrieve_domain_rules", [])],
                "conditions": [
                    {"id": c.id, "title": c.title, "technique_hints": c.technique_hints}
                    for c in self.conditions
                ],
            },
            {},
            temperature=0.0,
        )
        chosen = [
            p
            for p in plan.get("techniques", [])
            if isinstance(p, dict) and p.get("technique") in self.techniques
        ]
        for p in [p for p in chosen if NOT_APPLICABLE.search(str(p.get("why", "")))]:
            chosen.remove(p)  # the model chose a technique and said in the same breath that it does not fit
            self.log(
                AgentStep(
                    agent=self.name,
                    action="skip_technique",
                    summary=f"{p['technique']}: skipped by code, the model's own reason says it does not apply",
                )
            )
        if not chosen:  # the model gave nothing usable: fall back to the rule-based choice
            chosen = [
                {"technique": t, "why": "fallback rule"} for t in choose_techniques(analysis, self.techniques)
            ]
        bva = "boundary_value_analysis"
        if bva in self.techniques and not any(p["technique"] == bva for p in chosen):
            limits = [c for c in self.req.acceptance_criteria + self.req.business_rules if LIMIT.search(c)]
            if limits:  # ISTQB 4.2.2: a numeric limit has boundaries, and defects cluster there
                chosen.append({"technique": bva, "why": f"code rule: numeric limit in '{limits[0][:60]}'"})
        first = True
        for p in chosen:
            self.call(
                tools, f"gen_{p['technique']}", why=p.get("why", ""), tokens_before=before if first else None
            )
            first = False
        cov = self.call(tools, "check_coverage", why="Every criterion needs at least one test.")
        gaps = cov.get("uncovered", [])
        if gaps and "atdd" in self.techniques:
            self.call(tools, "gen_atdd", {"only": gaps}, "Close coverage gaps with acceptance tests.")
            self.call(tools, "check_coverage", why="Re-check after closing gaps.")
        self._ensure_boundaries(tools)
        self._ensure_negative(tools)
        return self.history


def _record_topic(text: str) -> str:
    """The words of a past test or defect that say what it is about (title, expected result, summary)."""
    parts = re.findall(r"(?:title|expected_result|summary):\s*([^;]+)", text)
    return " ".join(parts) or text


def _values(text: str) -> set[float]:
    return {round(float(n.replace(",", ".")), 2) for n in re.findall(r"-?\d+(?:[.,]\d+)?", text)}


def _fmt(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:g}"


_NUM = r"(\d+(?:[.,]\d+)?)"
_LOWER = re.compile(
    rf"\b(?:at least|minimum(?: of)?|min\.?|mindestens|ab)\s+{_NUM}", re.I
)  # N is valid, N-1 not
_UPPER = re.compile(rf"\b(?:at most|up to|maximum(?: of)?|max\.?|höchstens|bis zu)\s+{_NUM}", re.I)  # N valid
_ABOVE = re.compile(rf"\b(?:more than|over|exceeds?|above|mehr als|über)\s+{_NUM}", re.I)  # N not, N+step yes
_BELOW = re.compile(
    rf"\b(?:less than|fewer than|below|under|weniger als|unter)\s+{_NUM}", re.I
)  # N not, N-step
_COUNT = re.compile(
    rf"\b{_NUM}\s+(?:[a-zäöüß-]+\s+){{0,2}}(?:attempts?|tries|retries|versuche?n?|fehlversuche?n?|anmeldeversuche?n?)\b",
    re.I,
)
_RANGE = re.compile(
    rf"\b(?:between|from|zwischen|von)\s+{_NUM}\s*\S{{0,4}}\s+(?:and|to|und|bis)\s+{_NUM}", re.I
)


def boundary_points(criterion: str) -> list[dict[str, Any]]:
    """2-value BVA points of the limits in one criterion: value, whether it is inside the limit (or meets the
    condition), and a label for the request. The step is the precision of the number (0.01 for 0,01 or EUR, else 1)."""

    def num(s: str) -> float:
        return float(s.replace(",", "."))

    def step(s: str) -> float:
        if "," in s or "." in s:
            return 10 ** -len(re.split(r"[.,]", s)[1])
        return 0.01 if re.search(rf"{re.escape(s)}\s*(EUR|€)", criterion) else 1.0

    out: list[dict[str, Any]] = []

    def add(v: float, inside: bool, label: str) -> None:
        v = round(v, 2)
        if v >= 0 and not any(p["value"] == v for p in out):
            out.append({"value": v, "inside": inside, "label": label})

    for m in _RANGE.finditer(criterion):
        a, b = m.group(1), m.group(2)
        lim = m.group(0).strip()
        add(num(a) - step(a), False, f"outside, below '{lim}'")
        add(num(a), True, f"inside '{lim}'")
        add(num(b), True, f"inside '{lim}'")
        add(num(b) + step(b), False, f"outside, above '{lim}'")
    rest = _RANGE.sub(" ", criterion)
    for m in _LOWER.finditer(rest):
        n, lim = m.group(1), m.group(0).strip()
        add(num(n) - step(n), False, f"outside, below '{lim}'")
        add(num(n), True, f"inside '{lim}'")
    for m in _UPPER.finditer(rest):
        n, lim = m.group(1), m.group(0).strip()
        add(num(n), True, f"inside '{lim}'")
        add(num(n) + step(n), False, f"outside, above '{lim}'")
    for m in _ABOVE.finditer(rest):
        n, lim = m.group(1), m.group(0).strip()
        add(num(n), False, f"condition '{lim}' not met")
        add(num(n) + step(n), True, f"condition '{lim}' met")
    for m in _BELOW.finditer(rest):
        n, lim = m.group(1), m.group(0).strip()
        add(num(n) - step(n), True, f"condition '{lim}' met")
        add(num(n), False, f"condition '{lim}' not met")
    for m in _COUNT.finditer(rest):  # "after 3 failed attempts": 2 does not trigger the rule, 3 does
        n, lim = m.group(1), m.group(0).strip()
        add(num(n) - 1, False, f"threshold '{lim}' not reached")
        add(num(n), True, f"threshold '{lim}' reached")
    return out


def boundary_values(criterion: str) -> list[float]:
    return [p["value"] for p in boundary_points(criterion)]


def _covers_text(case: TestCase, text: str) -> bool:
    return checks.overlap(text, f"{case.title} {case.expected_result} {case.rationale}") >= 0.5


def _text(v: Any) -> str:
    if isinstance(v, list):
        return "; ".join(_text(x) for x in v if _text(x))
    if isinstance(v, dict):
        return "; ".join(f"{k}: {_text(x)}" for k, x in v.items())
    return "" if v is None else str(v).strip()


def _lines(v: Any) -> list[str]:
    """A list of texts from a list, or from one text with one item per line (also '1. …' or '- …')."""
    if isinstance(v, list):
        return [t for t in (_text(x) for x in v) if t]
    out = []
    for line in re.split(r"\n|;\s+(?=\S)", _text(v)):
        line = re.sub(r"^\s*(?:\d+[.)]|[-•*])\s*", "", line).strip()
        if line:
            out.append(line)
    return out


def _inputs(v: Any) -> dict[str, Any]:
    if isinstance(v, dict):
        return v
    if isinstance(v, list):  # [{"name": "length", "value": 7}] or [["length", 7]] or ["length=7"]
        out: dict[str, Any] = {}
        for k, x in enumerate(v):
            if isinstance(x, dict) and {"name", "value"} <= set(x):
                out[str(x["name"])] = x["value"]
            elif isinstance(x, dict):
                out.update(x)
            elif isinstance(x, list | tuple) and len(x) == 2:
                out[str(x[0])] = x[1]
            else:
                out[f"input{k + 1}"] = x
        return out
    t = _text(v)
    if not t:
        return {}
    pairs = re.findall(r"([\w ]+?)\s*[=:]\s*([^,;]+)", t)
    return {a.strip(): b.strip() for a, b in pairs} if pairs else {"data": t}


def _steps(v: Any, expected: str) -> list[dict[str, str]]:
    if isinstance(v, list) and all(isinstance(st, dict) for st in v):
        steps = [
            {
                "action": _text(st.get("action") or st.get("step") or st.get("description")),
                "expected": _text(st.get("expected") or st.get("expected_result")),
            }
            for st in v
        ]
    else:
        steps = [{"action": a, "expected": ""} for a in _lines(v)]
    steps = [st for st in steps if st["action"]]
    if steps and not any(st["expected"] for st in steps):
        steps[-1]["expected"] = expected  # the overall expected result belongs to the last step
    return steps


def normalise_case(x: dict[str, Any]) -> dict[str, Any]:
    """One generated test case in the shape the toolkit stores, whatever shape the model used."""
    expected = _text(x.get("expected_result") or x.get("expected"))
    title = _text(x.get("title")) or expected[:80]
    kind = _text(x.get("test_type") or x.get("type")).lower()
    prio = _text(x.get("priority")).lower()
    prio = {
        "p1": "high",
        "p2": "medium",
        "p3": "low",
        "hoch": "high",
        "mittel": "medium",
        "niedrig": "low",
    }.get(prio, prio)
    ids = x.get("condition_ids")
    return {
        **x,
        "title": title,
        "expected_result": expected,
        "objective": _text(x.get("objective") or x.get("description")),
        "test_type": kind if kind in ("positive", "negative") else "",
        "preconditions": _lines(x.get("preconditions") or x.get("precondition")),
        "postconditions": _lines(x.get("postconditions") or x.get("postcondition")),
        "inputs": _inputs(x.get("inputs") or x.get("test_data")),
        "steps": _steps(x.get("steps") or x.get("actions") or x.get("action"), expected),
        "priority": prio if prio in ("high", "medium", "low") else "medium",
        "rationale": _text(x.get("rationale")),
        "sources": _lines(x.get("sources")),
        "condition_ids": _lines(ids) if not isinstance(ids, list) else [_text(v) for v in ids],
    }
