"""Excel adapter: plain code with a synonym table; one LLM call only for a column it cannot match."""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from ..lang import detect
from ..llm import LLM
from ..schemas import Requirement, Source

SYNONYMS: dict[str, list[str]] = {
    "id": ["story id", "id", "key", "ticket", "schlüssel"],
    "title": ["title", "name", "summary", "story", "titel", "zusammenfassung"],
    "role": ["as a", "as a (role)", "role", "persona", "user", "rolle", "als"],
    "goal": [
        "i want",
        "i want (goal)",
        "goal",
        "description",
        "requirement",
        "ziel",
        "beschreibung",
        "anforderung",
    ],
    "benefit": ["so that", "so that (benefit)", "benefit", "value", "reason", "nutzen", "damit"],
    "acceptance_criteria": [
        "acceptance criteria",
        "ac",
        "criteria",
        "conditions of satisfaction",
        "akzeptanzkriterien",
    ],
    "business_rules": [
        "business rules",
        "business rules / notes",
        "rules",
        "notes",
        "constraints",
        "regeln",
        "hinweise",
    ],
    "priority": ["priority", "prio", "importance", "moscow", "priorität"],
}
# the same as the PDF import: a missing role or benefit is a review finding (minor), not an incomplete story
REQUIRED = ["goal", "acceptance_criteria"]


def _split(cell: object) -> list[str]:
    if cell is None or (isinstance(cell, float) and pd.isna(cell)):
        return []
    text = str(cell)
    # one criterion per line or bullet; a semicolon separates criteria only in a one-line cell
    # ("A; B; C"), otherwise it belongs to the sentence ("mindestens 0,01 EUR; mehr als 2 Nachkommastellen ...")
    multi = "\n" in text.strip() or re.search(r"(?:^|\s)[•\-*]\s+", text)
    parts = re.split(r"\n|(?:^|\s)[•\-*]\s+" if multi else r";", text)
    return [p.strip(" -•*\t") for p in parts if p and p.strip(" -•*\t")]


def map_columns(
    columns: list[str], llm: LLM | None, samples: dict[str, list[str]] | None = None
) -> tuple[dict[str, str], list[str]]:
    """Return ({column: field}, notes). Known names via synonyms, unknown names via one LLM call each."""
    mapping, notes = {}, []
    for col in columns:
        key = str(col).strip().lower()
        field = next((f for f, names in SYNONYMS.items() if key in names), None)
        if field is None and llm is not None:
            ans = llm.complete_json(
                "excel.map_column",
                {
                    "column": str(col),
                    "sample_values": (samples or {}).get(col, [])[:3],
                    "fields": list(SYNONYMS),
                },
            )
            field = ans.get("field")
            if field:
                notes.append(
                    f"Column '{col}' mapped to '{field}' by LLM (confidence {ans.get('confidence', '?')})"
                )
        elif field and key != field.replace("_", " "):
            notes.append(f"Column '{col}' mapped to '{field}'")
        if field and field not in mapping.values():
            mapping[str(col)] = field
    return mapping, notes


def read_excel(
    path: str | Path,
    llm: LLM | None,
    version: int = 1,
    mapping: dict[str, str] | None = None,
    label: str | None = None,
) -> tuple[list[Requirement], dict[str, str]]:
    """Read the first sheet. Pass `mapping` to use a mapping the tester confirmed in the GUI."""
    df = pd.read_excel(path, sheet_name=0, dtype=str)
    sheet = pd.ExcelFile(path).sheet_names[0]
    samples = {c: df[c].dropna().astype(str).tolist() for c in df.columns}
    notes: list[str] = []
    if mapping is None:
        mapping, notes = map_columns([str(c) for c in df.columns], llm, samples)
    inv = {f: c for c, f in mapping.items()}
    reqs: list[Requirement] = []
    for i, row in df.iterrows():

        def get(f: str, row=row) -> str:
            return str(row[inv[f]]).strip() if f in inv and pd.notna(row[inv[f]]) else ""

        if not any(get(f) for f in ("title", "goal", "acceptance_criteria")):
            continue
        rid = get("id") or f"REQ-{len(reqs) + 1:03d}"
        crit = _split(row[inv["acceptance_criteria"]]) if "acceptance_criteria" in inv else []
        rules = _split(row[inv["business_rules"]]) if "business_rules" in inv else []
        text = " ".join([get("title"), get("goal"), *crit])
        req = Requirement(
            id=rid,
            title=get("title") or get("goal")[:60],
            role=get("role"),
            goal=get("goal"),
            benefit=get("benefit"),
            acceptance_criteria=crit,
            business_rules=rules,
            priority=get("priority"),
            lang=detect(text),
            generated_id=not get("id"),
            source=Source(
                file=label or Path(path).name, version=version, sheet=sheet, row=int(i) + 2, text=text
            ),
            adapter_notes=list(notes),
        )
        missing = [
            f
            for f in REQUIRED
            if f not in inv
            or (f != "acceptance_criteria" and not get(f))
            or (f == "acceptance_criteria" and not crit)
        ]
        if missing:
            req.status = "incomplete"
            req.adapter_notes.append("Missing: " + ", ".join(missing))
        reqs.append(req)
    return reqs, mapping
