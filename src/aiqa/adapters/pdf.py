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
from ..textparse import parse_items, story_starts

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


CID = re.compile(r"\(cid:\d+\)")
PAGE_FOOTER = re.compile(r"\b(page|seite)\s+\d+(\s*(of|von)\s*\d+)?\s*$", re.I)
STORY_LABELS = {"story", "user story", "requirement", "anforderung", "beschreibung", "description"}


def _table_lines(rows: list[list[str | None]]) -> list[str]:
    """A table as text lines: label/value rows become 'Label:' plus the value lines, other rows '- a | b'."""
    out: list[str] = []
    for row in rows:
        cells = [str(c).strip() for c in row if c is not None and str(c).strip()]
        if len(cells) == 2 and len(cells[0]) <= 30:
            label, value = cells
            if label.lower() not in STORY_LABELS:
                out.append(f"{label}:")
            out += value.splitlines()
        elif cells:
            out.append("- " + " | ".join(cells))
    return out


def _clean(line: str) -> str:
    """Unmapped glyphs such as '(cid:127)' are usually bullets: make them a normal bullet."""
    if CID.match(line.strip()):
        return "• " + CID.sub("", line).strip()
    return CID.sub("", line)


def read_pages(path: str | Path) -> list[str]:
    """Text of each page in reading order. Tables are read once (as label/value lines, at their position),
    unmapped glyphs are repaired, and repeated headers/footers (e.g. 'Page 3') are removed."""
    raw: list[list[str]] = []
    with pdfplumber.open(str(path)) as pdf:
        for page in pdf.pages:
            tables = page.find_tables()
            boxes = [t.bbox for t in tables]

            def outside(obj, boxes=boxes):
                return not any(
                    b[0] <= obj.get("x0", 0) <= b[2] and b[1] <= obj.get("top", 0) <= b[3] for b in boxes
                )

            items: list[tuple[float, str]] = [
                (ln["top"], _clean(ln["text"])) for ln in page.filter(outside).extract_text_lines()
            ]
            for t in tables:
                items += [(t.bbox[1] + k * 0.001, _clean(x)) for k, x in enumerate(_table_lines(t.extract()))]
            raw.append([text for _, text in sorted(items, key=lambda x: x[0])])
    # header/footer: a first or last line of a page that repeats (ignoring digits) on at least half of the pages,
    # or a 'Page N' line. Only the edges of a page are considered, so repeated content such as
    # "Acceptance criteria:" is never removed.
    key = lambda ln: re.sub(r"\d+", "#", ln.strip())  # noqa: E731
    counts: dict[str, int] = {}
    for lines in raw:
        for k in {key(ln) for ln in lines[:2] + lines[-2:]}:
            counts[k] = counts.get(k, 0) + 1
    repeated = {k for k, n in counts.items() if len(raw) >= 3 and n >= max(2, len(raw) // 2)}
    pages = []
    for lines in raw:
        edges = set(range(min(2, len(lines)))) | set(range(max(0, len(lines) - 2), len(lines)))
        pages.append(
            "\n".join(
                ln
                for i, ln in enumerate(lines)
                if not (i in edges and (key(ln) in repeated or PAGE_FOOTER.search(ln)))
            )
        )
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


GENERIC_TITLE = re.compile(r"shall/must|\b(the system|das system|user story|requirement)\b", re.I)
BENEFIT_CLAUSE = re.compile(
    r"\b(so that|in order to|so dass|sodass|damit|um\s+\w+(\s+\w+){0,4}\s+zu)\b", re.I
)
ROLE_CLAUSE = re.compile(r"\b(as an?|als\s+(ein|eine|einer)?\s*\w+)\b", re.I)
REQ_HINT = re.compile(
    r"\b(as an?|i want|shall|must|should|needs? to|can|acceptance|als|möchte|muss|soll|sollte|kann|akzeptanz|"
    r"requirement|anforderung)\b",
    re.I,
)


NUMBERING = re.compile(r"^\s*((\d+(\.\d+)*\.?|[A-Z]{2,6}-\d+:?)\s*)+")


def section_key(heading: str, text: str) -> str:
    """Identity of a section's content: heading without its number (a section may move) plus its text."""
    return re.sub(r"\s+", " ", f"{NUMBERING.sub('', heading)}\n{text}".lower()).strip()


def _verbatim(section_text: str, stories: list[dict]) -> bool:
    """Replace the model's criteria with the document's own bullet points, word for word.
    Works when the code finds as many story starts as the model returned stories (or the section has one story)."""
    text = section_text + "\n"
    starts = story_starts(text)
    if len(starts) == len(stories) and starts:
        bounds = [m.start() for m in starts] + [len(text)]
        segments = [text[bounds[k] : bounds[k + 1]] for k in range(len(starts))]
    elif len(stories) == 1:
        segments = [text]
    else:
        return False
    changed = False
    for st, seg in zip(stories, segments, strict=True):
        crit, rules = parse_items(seg)
        if crit or rules:
            st["acceptance_criteria"], st["business_rules"] = crit, rules
            changed = True
    return changed


def read_pdf(
    path: str | Path,
    llm: LLM,
    version: int = 1,
    label: str | None = None,
    progress: Callable[[str], None] | None = None,
    reuse: dict[str, list[Requirement]] | None = None,
) -> list[Requirement]:
    """reuse: {section_key: stories of the previous version}. Sections whose text did not change are not sent to
    the model again; their stories are taken over unchanged, so version comparisons see no invented changes."""
    name = label or Path(path).name
    reqs: list[Requirement] = []
    seq = 0
    say = progress or (lambda msg: None)
    for sec in split_sections(read_pages(path)):
        lang = detect(sec.heading + " " + sec.text)
        key = section_key(sec.heading, sec.text)
        if reuse and key in reuse:
            for old in reuse[key]:
                r = old.model_copy(deep=True)
                r.generated_id = False  # keeps its ID, so the version comparison matches it directly
                r.source = r.source.model_copy(update={"file": name, "version": version, "pages": sec.pages})
                r.adapter_notes = [*old.adapter_notes, f"v{version}: section text unchanged, taken over"]
                reqs.append(r)
            say(f"section '{sec.heading}': text unchanged, {len(reuse[key])} stories taken over")
            continue
        if not REQ_HINT.search(sec.text):  # no requirement wording at all: skip the LLM call
            say(f"skip section '{sec.heading or '(start)'}': no requirement wording")
            continue
        out = llm.complete_json(
            "extract.stories",
            {"heading": sec.heading, "section_text": sec.text, "pages": sec.pages, "lang": lang},
        )
        stories = [st for st in out.get("stories", []) if isinstance(st, dict)]
        split_note = ""
        if len(stories) > 1 and len(story_starts(sec.text + "\n")) == 1:
            # the document has ONE story here; splitting it is the author's decision, not the extraction's
            first = dict(stories[0])
            first["goal"] = "; ".join(dict.fromkeys(st.get("goal", "") for st in stories if st.get("goal")))
            first["acceptance_criteria"] = [c for st in stories for c in st.get("acceptance_criteria", [])]
            first["business_rules"] = [c for st in stories for c in st.get("business_rules", [])]
            split_note = (
                f"The model split this story into {len(stories)}; kept as one story as in the document"
            )
            stories = [first]
        verbatim = _verbatim(sec.text, stories)
        say(f"section '{sec.heading or '(start)'}' (pages {sec.pages}): {len(stories)} stories")
        for st in stories:
            seq += 1
            m = EXPLICIT_ID.search(sec.heading)
            rid = m.group(1) if m else f"REQ-{seq:03d}"
            heading = NUMBERING.sub("", sec.heading).strip()
            title = NUMBERING.sub("", st.get("title") or sec.heading).strip()
            if heading and (len(stories) == 1 or GENERIC_TITLE.search(title) or len(title) < 4):
                title = heading  # the document's own heading beats a title the model made up
            elif len(title) > 60:
                title = (st.get("goal") or title)[:60]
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
                source=Source(
                    file=name,
                    version=version,
                    pages=sec.pages,
                    text=st.get("source_text", ""),
                    section=sec.heading,
                    section_text=sec.text,
                ),
                adapter_notes=[f"Extracted from section '{sec.heading or '(no heading)'}', pages {sec.pages}"]
                + (["Criteria copied word for word from the document"] if verbatim else [])
                + ([split_note] if split_note else []),
            )
            # the model must not invent a role or a benefit: keep them only if the document has such a clause
            if req.benefit and not BENEFIT_CLAUSE.search(sec.text):
                req.adapter_notes.append(f"Benefit '{req.benefit[:60]}' is not in the document: removed")
                req.benefit = ""
            if req.role and not ROLE_CLAUSE.search(sec.text):
                req.adapter_notes.append(f"Role '{req.role[:40]}' is not in the document: removed")
                req.role = ""
            if not req.goal or not req.acceptance_criteria:
                req.status = "incomplete"
                req.adapter_notes.append("Missing goal or acceptance criteria")
            reqs.append(req)
    return reqs
