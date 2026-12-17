"""Create Excel versions of the banking samples, as a backlog export would look (one row per story).

Run:  python samples/make_excel_samples.py      (needs reportlab, openpyxl and pyyaml)

Writes, next to the PDFs:
  banking_requirements_v1.xlsx / _v2.xlsx   development sample (32 stories), answer key banking_catalog.yaml
  banking_unseen_requirements_v1.xlsx       unseen sample (24 stories), answer key banking_unseen_catalog.yaml

The stories, the planted requirement defects and the version-2 changes are the same as in the PDFs; the answer
keys apply unchanged. PDF pitfalls (tables, page breaks, headers and footers) do not exist in Excel. Every row has
an ID, as in a real backlog; IDs stay the same from version 1 to version 2, so a changed story keeps its ID.
"""

from __future__ import annotations

import re
from pathlib import Path

import make_banking_samples as banking
import make_banking_unseen_samples as unseen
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


if __name__ == "__main__":
    write(story_rows(banking.STORIES, "BNK"), HERE / "banking_requirements_v1.xlsx")
    write(story_rows(banking.v2_stories(), "BNK"), HERE / "banking_requirements_v2.xlsx")
    write(story_rows(unseen.STORIES, "BKU"), HERE / "banking_unseen_requirements_v1.xlsx")
    print("3 Excel files written")
