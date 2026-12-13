"""Text patterns for user stories, shared by the PDF adapter (verbatim criteria) and the mock LLM."""

from __future__ import annotations

import re

STORY_EN = re.compile(
    r"As an? (?P<role>[^,.\n]+?),? I (?:want|need|would like) (?:to )?(?P<goal>[^.\n]+?)"
    r"(?:,? so that (?P<benefit>[^.\n]+))?[.\n]",
    re.I,
)
STORY_DE = re.compile(
    r"Als (?P<role>[^,.\n]+?),? (?:möchte|will|muss) ich (?P<goal>[^.\n]+?)"
    r"(?:,? (?:damit|um) (?P<benefit>[^.\n]+))?[.\n]",
    re.I,
)
SHALL = re.compile(
    r"(?:The|Das|Die|Der)\s+(?:system|application|portal|app|website|service|anwendung|portal|system|app)\s+"
    r"(?:shall|must|should|muss|soll)\s+(?P<goal>[^.\n]+)[.\n]",
    re.I,
)
BULLET = re.compile(r"^\s*(?:[-•*–]|\d+[.)]|[a-z][.)])\s+(?P<t>.+)$")
AC_HEAD = re.compile(r"^\s*(acceptance criteria|akzeptanzkriterien|criteria|kriterien)\s*:?\s*$", re.I)
RULE_HEAD = re.compile(r"^\s*(business rules?|rules?|geschäftsregeln?|regeln?)\s*:?\s*$", re.I)
GWT = re.compile(r"^\s*(given|gegeben)", re.I)
PRIO = re.compile(
    r"(priority|priorität)\s*:?\s*(high|medium|low|hoch|mittel|niedrig|must|should|could)", re.I
)


def story_starts(text: str) -> list[re.Match[str]]:
    """Every 'As a … I want …' / 'Als … möchte ich …' starts a story; without one, each 'The system shall …'
    at the start of a line does."""
    starts = sorted([*STORY_EN.finditer(text), *STORY_DE.finditer(text)], key=lambda m: m.start())
    if not starts:
        starts = [m for m in SHALL.finditer(text) if m.start() == 0 or text[m.start() - 1] == "\n"]
    return starts


def parse_items(text: str) -> tuple[list[str], list[str]]:
    crit, rules, mode = [], [], None
    for line in text.splitlines():
        if AC_HEAD.match(line):
            mode = "ac"
            continue
        if RULE_HEAD.match(line):
            mode = "rule"
            continue
        b = BULLET.match(line)
        if b or GWT.match(line):
            item = (b.group("t") if b else line).strip()
            if mode == "rule" or re.match(r"(rule|regel)\s*:", item, re.I):
                rules.append(re.sub(r"^(rule|regel)\s*:\s*", "", item, flags=re.I))
            else:
                crit.append(item)
    return crit, rules
