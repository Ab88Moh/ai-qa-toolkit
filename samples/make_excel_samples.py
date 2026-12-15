"""Create Excel versions of the PDF samples, as a backlog export would look (one row per story).

Run:  python samples/make_excel_samples.py      (needs reportlab, openpyxl and pyyaml)

Writes, next to the PDFs:
  requirements_v1.xlsx / _v2.xlsx           small sample (6 stories)
  banking_requirements_v1.xlsx / _v2.xlsx   development sample (32 stories), answer key banking_catalog.yaml
  body_requirements_v1.xlsx / _v2.xlsx      hold-out sample (25 stories), answer key body_catalog.yaml

The stories, the planted requirement defects and the version-2 changes are the same as in the PDFs; the answer
keys apply unchanged. PDF pitfalls (tables, page breaks, headers and footers) do not exist in Excel. Every row has
an ID, as in a real backlog; IDs stay the same from version 1 to version 2, so a changed story keeps its ID.
"""

from __future__ import annotations

import re
from pathlib import Path

import make_banking_samples as banking
import make_body_samples as body
import make_samples as small
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font

HERE = Path(__file__).parent
HEAD = [
    "Story ID",
    "Title",
    "As a (role)",
    "I want (goal)",
    "So that (benefit)",
    "Acceptance criteria",
    "Business rules / notes",
    "Priority",
]
EN = re.compile(
    r"^(?:As an? (?P<role>[^,]+?),\s*)?I want (?P<goal>.+?)(?:,?\s*so that (?P<benefit>.+?))?\.?$", re.I
)
DE = re.compile(
    r"^Als (?P<role>\S+(?: \S+)?) möchte ich,?\s*(?:dass )?(?P<goal>.+?)(?:,?\s*damit (?P<benefit>.+?))?\.?$",
    re.I,
)


def split_sentence(sentence: str) -> tuple[str, str, str]:
    """'As a driver, I want X, so that Y.' → (driver, X, Y). A 'shall' requirement goes to the goal column."""
    s = sentence.strip()
    for rx in (EN, DE):
        m = rx.match(s)
        if m:
            return (
                (m.group("role") or "").strip(),
                m.group("goal").strip(),
                (m.group("benefit") or "").strip(),
            )
    return "", s.rstrip("."), ""


def write(rows: list[list[str]], path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Backlog"
    ws.append(HEAD)
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in rows:
        ws.append(r)
    for col, width in zip("ABCDEFGH", (12, 32, 18, 50, 40, 70, 40, 10), strict=True):
        ws.column_dimensions[col].width = width
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    wb.save(path)


# ------------------------------------------------------------------ banking and body (structured stories)
def story_rows(stories: list[dict], prefix: str) -> list[list[str]]:
    rows = []
    for st in sorted(stories, key=banking.section_key):
        role, goal, benefit = split_sentence(st["sentence"])
        sid = st.get("heading_id") or f"{prefix}-{st['key'][1:].upper()}"
        rows.append(
            [
                sid,
                st["title"],
                role,
                goal,
                benefit,
                "\n".join(st["ac"]),
                "\n".join(st["rules"]),
                st["priority"],
            ]
        )
    return rows


# ------------------------------------------------------------------ small sample (free-text blocks)
def small_rows(version: int, ids: dict[str, str]) -> list[list[str]]:
    rows: list[list[str]] = []
    heading, cur, mode = "", None, None
    for kind, text in small.build(version):
        if kind in ("h1", "h2"):
            heading = re.sub(r"^\d+(\.\d+)*\s+", "", text)
            cur = None
            continue
        m = re.search(r"(As an? .+|Als .+|The system shall .+)", text) if kind == "p" else None
        if m:
            role, goal, benefit = split_sentence(m.group(1))
            title = heading
            sid = ids.setdefault(title, f"REQ-{len(ids) + 1:03d}")
            cur = [sid, title, role, goal, benefit, [], [], ""]
            rows.append(cur)
            mode = None
        elif cur is not None and kind == "p":
            if re.match(r"(Acceptance criteria|Akzeptanzkriterien)", text):
                mode = 5
            elif re.match(r"Business rules", text):
                mode = 6
            elif re.match(r"(Priority|Priorität):", text):
                cur[7] = text.split(":", 1)[1].strip()
        elif cur is not None and kind == "li" and mode:
            cur[mode].append(text)
    return [[*r[:5], "\n".join(r[5]), "\n".join(r[6]), r[7]] for r in rows]


if __name__ == "__main__":
    ids: dict[str, str] = {}
    write(small_rows(1, ids), HERE / "requirements_v1.xlsx")
    write(small_rows(2, ids), HERE / "requirements_v2.xlsx")
    write(story_rows(banking.STORIES, "BNK"), HERE / "banking_requirements_v1.xlsx")
    write(story_rows(banking.v2_stories(), "BNK"), HERE / "banking_requirements_v2.xlsx")
    write(story_rows(body.STORIES, "BCM"), HERE / "body_requirements_v1.xlsx")
    write(story_rows(body.v2_stories(), "BCM"), HERE / "body_requirements_v2.xlsx")
    print("6 Excel files written")
