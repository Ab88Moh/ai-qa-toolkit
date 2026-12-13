"""Impact analysis between two requirements versions.

1 match stories (same document ID, else content similarity) · 2 classify unchanged / editorial / changed /
added / deleted · 3 carry over approved work for unchanged and editorial stories · 4 mark tests of changed
stories 'suspect' and of deleted stories 'obsolete' via the traceability links (the same for test conditions:
story → condition → case) · 5 re-index the changes.
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Callable
from typing import Any

from .. import checks
from ..llm import LLM
from ..rag.chunk import chunk_requirement
from ..schemas import Requirement
from ..state import RunState

Similarity = Callable[[str, str], float]


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", t.lower()).strip()


def match_stories(
    old: list[Requirement], new: list[Requirement], sim: Similarity, threshold: float
) -> dict[int, str]:
    """Return {index in new: old id}."""
    out: dict[int, str] = {}
    old_by_id = {r.id: r for r in old}
    used: set[str] = set()
    for i, r in enumerate(new):
        if not r.generated_id and r.id in old_by_id:
            out[i] = r.id
            used.add(r.id)
    pairs = []
    for i, r in enumerate(new):
        if i in out:
            continue
        for o in old:
            if o.id in used:
                continue
            title = difflib.SequenceMatcher(None, _norm(r.title), _norm(o.title)).ratio()
            dense = sim(r.text(), o.text())
            if dense >= threshold or title >= 0.85:
                pairs.append((0.6 * dense + 0.4 * title, i, o.id))
    for _, i, oid in sorted(pairs, reverse=True):
        if i not in out and oid not in used:
            out[i] = oid
            used.add(oid)
    return out


def analyze(
    old: RunState,
    new_reqs: list[Requirement],
    llm: LLM,
    sim: Similarity,
    threshold: float = 0.85,
    source_file: str = "",
    store: Any = None,
) -> RunState:
    version = old.version + 1
    for r in new_reqs:
        r.source.version = version
    matches = match_stories(old.requirements, new_reqs, sim, threshold)
    old_by_id = {r.id: r for r in old.requirements}
    numbers = [int(m.group(1)) for r in old.requirements if (m := re.match(r"REQ-(\d+)$", r.id))]
    next_no = max(numbers, default=0) + 1
    rep: dict[str, Any] = {
        "from_version": old.version,
        "to_version": version,
        "added": [],
        "changed": [],
        "editorial": [],
        "unchanged": [],
        "deleted": [],
        "id_map": {},
        "suspect_cases": [],
        "obsolete_cases": [],
        "suspect_conditions": [],
        "obsolete_conditions": [],
    }
    s = RunState(source_file=source_file or old.source_file, version=version, previous_run=old.run_id)
    for i, r in enumerate(new_reqs):
        extracted = r.id
        if i in matches:
            r.id = matches[i]
            o = old_by_id[r.id]
            old_src = (
                o.source.section_text or o.text()
            )  # compare the document's words, not a model's paraphrase
            new_src = r.source.section_text or r.text()
            same = (
                _norm(old_src) == _norm(new_src)  # the document's words decide when both versions have them
                if o.source.section_text and r.source.section_text
                else _norm(o.text()) == _norm(r.text())
            )
            if same:
                kind, reason = "unchanged", ""
            elif checks.numbers(old_src) != checks.numbers(new_src) or bool(
                checks.PLACEHOLDER.search(old_src)
            ) != bool(checks.PLACEHOLDER.search(new_src)):
                kind, reason = "changed", "code check: numbers or open points (TBD) differ"
            elif checks.wording_only(old_src, new_src):
                kind, reason = "editorial", "code check: same numbers and negations, wording differs slightly"
            else:
                c = llm.complete_json("impact.classify", {"old": old_src, "new": new_src}, temperature=0.0)
                kind, reason = (
                    (c.get("kind") if c.get("kind") in ("editorial", "changed") else "changed"),
                    c.get("reason", ""),
                )
            rep[kind].append({"id": r.id, "reason": reason} if kind != "unchanged" else r.id)
        else:
            if r.generated_id or r.id in old_by_id:
                r.id = f"REQ-{next_no:03d}"
                next_no += 1
            kind = "added"
            rep["added"].append(r.id)
        rep["id_map"][extracted] = r.id
        r.adapter_notes.append(f"v{version}: {kind}")
        s.requirements.append(r)
        if kind in ("unchanged", "editorial") and r.id in old.approved_ids:
            if r.id in old.reviews:
                s.reviews[r.id] = old.reviews[r.id]
            s.approved_ids.append(r.id)
            if r.id in old.overrides:
                s.overrides[r.id] = old.overrides[r.id]
            if r.id in old.analyzed_ids:
                s.analyzed_ids.append(r.id)
            if r.id in old.designed_ids:
                s.designed_ids.append(r.id)
                s.design_rationale[r.id] = old.design_rationale.get(r.id, [])
            s.cases += [
                c.model_copy() for c in old.cases if c.req_id == r.id and c.status in ("kept", "edited")
            ]
        elif kind == "changed":
            for c in old.cases:
                if c.req_id == r.id and c.status in ("kept", "edited"):
                    cc = c.model_copy(update={"status": "suspect"})
                    cc.judge_notes = [*c.judge_notes, f"Story changed in v{version}"]
                    s.cases.append(cc)
                    rep["suspect_cases"].append(c.id)
    new_ids = {r.id for r in s.requirements}
    for o in old.requirements:
        if o.id not in new_ids and o.status != "excluded":
            rep["deleted"].append(o.id)
            d = o.model_copy(update={"status": "excluded"})
            d.adapter_notes = [*o.adapter_notes, f"v{version}: deleted"]
            s.requirements.append(d)
            for c in old.cases:
                if c.req_id == o.id and c.status in ("kept", "edited"):
                    s.cases.append(c.model_copy(update={"status": "obsolete"}))
                    rep["obsolete_cases"].append(c.id)
    _carry_conditions(old, s, rep, version)
    s.change_report = rep
    if store is not None:
        changed_ids = [x["id"] for x in rep["changed"] + rep["editorial"]] + rep["deleted"]
        for rid in changed_ids:
            store.set_current("requirements", {"story_id": rid}, False)
        store.upsert(
            "requirements",
            [
                chunk_requirement(r)
                for r in s.requirements
                if r.id in set(rep["added"]) | {x["id"] for x in rep["changed"] + rep["editorial"]}
            ],
        )
    return s


def _carry_conditions(old: RunState, s: RunState, rep: dict[str, Any], version: int) -> None:
    """Test conditions follow their stories: kept if all stories are unchanged or editorial, 'suspect' if one
    of them changed (the tester re-checks it; test analysis runs again for that story), 'obsolete' if all were
    deleted. Numbering of new conditions continues after the highest old number."""
    changed = {x["id"] for x in rep["changed"]}
    deleted = set(rep["deleted"])
    kept_stories = set(rep["unchanged"]) | {x["id"] for x in rep["editorial"]}
    for c in old.conditions:
        if c.status not in ("approved", "edited"):
            continue
        cc = c.model_copy(deep=True)
        if all(r in deleted for r in c.req_ids):
            cc.status = "obsolete"
            rep["obsolete_conditions"].append(c.id)
        elif any(r in changed for r in c.req_ids):
            cc.status = "suspect"
            cc.notes.append(f"story changed in v{version}")
            rep["suspect_conditions"].append(c.id)
        elif any(r in kept_stories for r in c.req_ids):
            gone = [r for r in c.req_ids if r in deleted]
            if gone:
                cc.req_ids = [r for r in c.req_ids if r not in deleted]
                cc.notes.append(f"v{version}: story {', '.join(gone)} deleted")
        else:
            continue
        s.conditions.append(cc)
    s.conditions_approved = True  # carried-over conditions were approved; new analysis resets this
