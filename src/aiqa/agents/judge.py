"""Agent 4 · Quality judge: schema check, duplicates, per-case score, grounding check, coverage gaps."""

from __future__ import annotations

import re
from typing import Any

from .. import checks
from ..schemas import Requirement, TestCase
from .base import ToolAgent
from .review import STORY_FIELDS


class JudgeAgent(ToolAgent):
    name = "judge"
    plan = ["validate_schema", "find_duplicates", "score_cases", "find_gaps"]
    max_steps = 8

    def __init__(self, llm, store=None, log=None, mode: str = "efficient"):
        super().__init__(llm, log, mode)
        self.store = store

    def tools(self):
        story = self.req.model_dump(include=STORY_FIELDS)

        def validate_schema() -> dict[str, Any]:
            bad = []
            for c in self.cases:
                try:
                    TestCase.model_validate(c.model_dump())
                    if not c.steps:
                        bad.append(c.id)
                except Exception:  # noqa: BLE001
                    bad.append(c.id)
            return {"invalid": bad}

        def find_duplicates() -> dict[str, Any]:
            seen, dups = {}, []
            for c in self.cases:
                key = re.sub(r"\W+", " ", f"{c.inputs} {c.expected_result}".lower()).strip()
                if key in seen:
                    dups.append(c.id)
                    c.judge_notes.append(f"Duplicate of {seen[key]}.")
                else:
                    seen[key] = c.id
            return {"duplicates": dups}

        def apply(c: TestCase, out: dict[str, Any]) -> None:
            c.judge_score = score_value(out.get("score"))
            notes = out.get("notes", [])
            notes = [notes] if isinstance(notes, str) else [str(n) for n in notes or []]
            c.judge_notes += [n for n in notes if n and n not in c.judge_notes]
            grounded = out.get("grounded", True)
            if isinstance(grounded, str):
                grounded = grounded.strip().lower() not in ("false", "no", "nein", "0")
            if not grounded and "ungrounded" not in c.judge_notes:
                c.judge_notes.append("ungrounded")
            if c.id in (self.last("find_duplicates") or {}).get("duplicates", []):
                c.judge_score = min(c.judge_score, 2.0)

        def score_cases() -> dict[str, Any]:
            """The cases of the story are scored in portions of JUDGE_PORTION cases per call (a long answer would be
            cut off by the answer length limit); cases missing from an answer are scored one by one."""
            ctx: list[dict[str, Any]] = []
            if self.store is not None:
                query = f"{self.req.title} {self.req.goal} " + " ".join(self.req.acceptance_criteria)
                ctx = [
                    {"id": h["id"], "text": h["text"]} for h in self.store.search("domain_docs", query, k=3)
                ]
            compact = [
                {
                    "id": c.id,
                    "technique": c.technique,
                    "title": c.title,
                    "test_type": c.test_type,
                    "preconditions": c.preconditions,
                    "postconditions": c.postconditions,
                    "inputs": c.inputs,
                    "steps": [s.model_dump() for s in c.steps],
                    "expected_result": c.expected_result,
                }
                for c in self.cases
            ]
            by_id: dict[str, Any] = {}
            for k in range(0, len(compact), JUDGE_PORTION):
                out = self.ask(
                    "judge.batch",
                    {"cases": compact[k : k + JUDGE_PORTION], "story": story, "context": ctx},
                    {"scores": []},
                    temperature=0.0,
                )
                by_id |= {str(x.get("id")): x for x in out.get("scores", []) if isinstance(x, dict)}
            for c in self.cases:
                if c.id in by_id:
                    apply(c, by_id[c.id])
                else:
                    one = self.ask(
                        "judge.score",
                        {"case": c.model_dump(mode="json"), "story": story, "context": ctx},
                        {},
                        temperature=0.0,
                    )
                    if one:
                        apply(c, one)
                    elif "not scored: the model call failed" not in c.judge_notes:
                        c.judge_notes.append("not scored: the model call failed")
            capped = code_checks()
            scores = [
                c.judge_score for c in self.cases if c.judge_score is not None and c.status != "rejected"
            ]
            return {"avg": round(sum(scores) / len(scores), 2) if scores else 0.0, "capped_by_code": capped}

        def cap(c: TestCase, limit: float, reason: str) -> None:
            if c.judge_score is None or c.judge_score > limit:
                c.judge_score = limit
            note = f"code check: {reason} (max {limit:g})"
            if note not in c.judge_notes:
                c.judge_notes.append(note)

        def code_checks() -> dict[str, int]:
            """Safety net after the LLM: rules that reliably detect weak cases lower the score."""
            own = self.req.text()
            counts = {"vague": 0, "other_story": 0, "duplicate": 0, "incomplete": 0}
            earlier = [(x.id, f"{x.title} {x.inputs} {x.expected_result}") for x in self.existing]
            for c in self.cases:
                gaps = [
                    n
                    for n, v in (("precondition", c.preconditions), ("postcondition", c.postconditions))
                    if not v
                ]
                if gaps:  # an ISTQB test case has both; without them it cannot be executed or checked
                    cap(c, 4.0, f"no {' and no '.join(gaps)}")
                    counts["incomplete"] += 1
                reason = checks.vague_expected(c.expected_result)
                if reason:
                    cap(c, 3.0, reason)
                    counts["vague"] += 1
                # title and expected result say what a case tests; preconditions are often generic setup
                # ("customer is logged in") that would point to unrelated stories
                case_text = f"{c.title} {c.expected_result}"
                rid = checks.other_story(case_text, c.expected_result, own, self.others)
                if rid:
                    cap(c, 2.0, f"belongs to another story? ({rid})")
                    counts["other_story"] += 1
                key = f"{c.title} {c.inputs} {c.expected_result}"
                dup = next((cid for cid, e in earlier if checks.is_duplicate(key, e)), None)
                if dup:
                    kept = next((x for x in [*self.existing, *self.cases] if x.id == dup), None)
                    if (
                        kept is not None
                    ):  # the kept case tests the same thing: it also covers these conditions
                        kept.condition_ids = list(dict.fromkeys(kept.condition_ids + c.condition_ids))
                    cap(c, 2.0, f"duplicate of {dup}")
                    c.status = (
                        "rejected"  # a duplicate adds nothing: removed, not counted in the story's average
                    )
                    counts["duplicate"] += 1
                    continue
                earlier.append((c.id, key))
            # the judge model recognised a repeat that the text comparison missed (other wording or technique):
            # remove it like a code-found duplicate, so it does not lower the story's Gate 2 average
            ids = {x.id: x for x in [*self.existing, *self.cases]}
            for c in self.cases:
                if c.status == "rejected":
                    continue
                for n in c.judge_notes:
                    m = re.search(r"duplicate of\s+(TC-[\w-]+?)\b[.)]?$|duplicate of\s+(TC-[\w-]+)", n, re.I)
                    ref = (m.group(1) or m.group(2)).rstrip(".") if m else None
                    if not ref or n.startswith("code check:") or ref == c.id:
                        continue
                    kept = ids.get(ref)
                    if kept is None or kept.status == "rejected" or kept.req_id != c.req_id:
                        continue
                    kept.condition_ids = list(dict.fromkeys(kept.condition_ids + c.condition_ids))
                    cap(c, 2.0, f"duplicate of {ref} (found by the judge)")
                    c.status = "rejected"
                    counts["duplicate"] += 1
                    break
            return counts

        def find_gaps() -> dict[str, Any]:
            have = {c.technique for c in self.cases}
            return {"techniques_used": sorted(have), "cases": len(self.cases)}

        return {
            "validate_schema": validate_schema,
            "find_duplicates": find_duplicates,
            "score_cases": score_cases,
            "find_gaps": find_gaps,
        }

    def judge(
        self,
        req: Requirement,
        cases: list[TestCase],
        others: dict[str, str] | None = None,
        existing: list[TestCase] | None = None,
    ) -> dict[str, Any]:
        """others: {story id: text} of the other stories; existing: earlier live cases of this story."""
        self.req, self.cases = req, cases
        self.others, self.existing = others or {}, existing or []
        self.loop({"story_id": req.id, "task": "judge test cases"})
        if self.last("score_cases") is None:  # guardrail: scoring and code checks always run
            self.call(self.tools(), "score_cases", why="Scoring always runs.")
        return {
            "avg": (self.last("score_cases") or {}).get("avg", 0.0),
            "capped_by_code": (self.last("score_cases") or {}).get("capped_by_code", {}),
            "invalid": (self.last("validate_schema") or {}).get("invalid", []),
            "duplicates": (self.last("find_duplicates") or {}).get("duplicates", []),
        }


JUDGE_PORTION = 8  # cases per judge call: keeps the answer well within the answer length limit


def score_value(v: object) -> float:
    """A judge score 1-5 from a number or a text such as '4', '4/5' or '4 of 5'; unreadable counts as 1."""
    if isinstance(v, int | float) and not isinstance(v, bool):
        return float(min(5.0, max(1.0, v)))
    m = re.search(r"\d+(?:[.,]\d+)?", str(v or ""))
    return float(min(5.0, max(1.0, float(m.group(0).replace(",", "."))))) if m else 1.0
