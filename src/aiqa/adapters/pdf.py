"""PDF adapter: plain code extracts text and tables page by page and splits them into sections.
One LLM call per section pulls out the stories (free text cannot be parsed with fixed rules).
Every story keeps its page numbers and the original sentences, so the tester can confirm it."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber

from ..lang import detect
from ..llm import LLM
from ..schemas import Requirement, Source

HEADING = re.compile(
    r"^\s*(?:(?P<num>\d+(?:\.\d+){0,3})\.?\s+\S.{0,80}"
    r"|(?:user story|story|requirement|anforderung|us|req)[\s-]*\d+.{0,80}"
    r"|[A-Z]{2,6}-\d+\b.{0,80})$",
    re.I,
)
EXPLICIT_ID = re.compile(r"\b([A-Z]{2,6}-\d{1,5})\b")


@dataclass
class Section:
    heading: str
    lines: list[str] = field(default_factory=list)
    pages: list[int] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def read_pages(path: str | Path) -> list[str]:
    """Text of each page; tables are appended as '- cell | cell' lines."""
    pages: list[str] = []
    with pdfplumber.open(str(path)) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            for table in page.extract_tables() or []:
                for row in table:
                    cells = [str(c).strip() for c in row if c and str(c).strip()]
                    if cells:
                        text += "\n- " + " | ".join(cells)
            pages.append(text)
    return pages


def split_sections(pages: list[str]) -> list[Section]:
    sections: list[Section] = [Section(heading="")]
    for no, text in enumerate(pages, start=1):
        for line in text.splitlines():
            if not line.strip():
                continue
            if HEADING.match(line) and len(line) < 90 and not line.strip().endswith("."):
                sections.append(Section(heading=line.strip(), pages=[no]))
                continue
            cur = sections[-1]
            starts_item = re.match(
                r"^\s*([-•*–]|\d+[.)]\s|(given|gegeben|rule|regel|acceptance criteria|akzeptanzkriterien|"
                r"business rules?|geschäftsregeln|priority|priorität|as an?|als)\b)",
                line,
                re.I,
            )
            if cur.lines and not starts_item and not re.search(r"[.:!?]\s*$", cur.lines[-1]):
                cur.lines[-1] += " " + line.strip()  # undo line wrapping inside a sentence or bullet
            else:
                cur.lines.append(line)
            if no not in cur.pages:
                cur.pages.append(no)
    return [s for s in sections if s.lines]


REQ_HINT = re.compile(
    r"\b(as an?|i want|shall|must|should|needs? to|can|acceptance|als|möchte|muss|soll|sollte|kann|akzeptanz|"
    r"requirement|anforderung)\b",
    re.I,
)


def read_pdf(
    path: str | Path,
    llm: LLM,
    version: int = 1,
    label: str | None = None,
    progress: Callable[[str], None] | None = None,
) -> list[Requirement]:
    name = label or Path(path).name
    reqs: list[Requirement] = []
    seq = 0
    say = progress or (lambda msg: None)
    for sec in split_sections(read_pages(path)):
        lang = detect(sec.heading + " " + sec.text)
        if not REQ_HINT.search(sec.text):  # no requirement wording at all: skip the LLM call
            say(f"skip section '{sec.heading or '(start)'}': no requirement wording")
            continue
        out = llm.complete_json(
            "extract.stories",
            {"heading": sec.heading, "section_text": sec.text, "pages": sec.pages, "lang": lang},
        )
        say(
            f"section '{sec.heading or '(start)'}' (pages {sec.pages}): {len(out.get('stories', []))} stories"
        )
        for st in out.get("stories", []):
            seq += 1
            m = EXPLICIT_ID.search(sec.heading)
            rid = m.group(1) if m else f"REQ-{seq:03d}"
            title = re.sub(
                r"^\s*(\d+(\.\d+)*\.?|[A-Z]{2,6}-\d+:?)\s*", "", st.get("title") or sec.heading
            ).strip()
            req = Requirement(
                id=rid,
                title=title or st.get("goal", "")[:60],
                role=st.get("role", ""),
                goal=st.get("goal", ""),
                benefit=st.get("benefit", ""),
                acceptance_criteria=[c for c in st.get("acceptance_criteria", []) if c],
                business_rules=[c for c in st.get("business_rules", []) if c],
                priority=st.get("priority", ""),
                lang=lang,
                generated_id=m is None,
                source=Source(file=name, version=version, pages=sec.pages, text=st.get("source_text", "")),
                adapter_notes=[
                    f"Extracted from section '{sec.heading or '(no heading)'}', pages {sec.pages}"
                ],
            )
            if not req.goal or not req.acceptance_criteria:
                req.status = "incomplete"
                req.adapter_notes.append("Missing goal or acceptance criteria")
            reqs.append(req)
    return reqs
