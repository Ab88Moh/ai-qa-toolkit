"""Deterministic checks that always run next to the LLM (tool-supported static analysis, ISTQB FL v4.0 ch. 3).

They catch mistakes that rules can find reliably, so the result does not depend on how strict a (small) model is:
vague words in requirements, vague or generic expected results, test cases that belong to another story,
and duplicates across design rounds. The LLM still makes the judgments; these checks are a safety net.
"""

from __future__ import annotations

import difflib
import re

import snowballstemmer

VAGUE = {
    "en": [
        "fast",
        "quickly",
        "quick",
        "user-friendly",
        "easy",
        "easily",
        "appropriate",
        "some",
        "several",
        "as soon as possible",
        "flexible",
        "efficient",
        "reasonable",
        "adequate",
        "normally",
        "etc",
        "intuitive",
        "sufficient",
        "many",
        "large",
        "simple",
    ],
    "de": [
        "schnell",
        "benutzerfreundlich",
        "einfach",
        "angemessen",
        "einige",
        "usw",
        "möglichst",
        "flexibel",
        "effizient",
        "normalerweise",
        "zeitnah",
        "intuitiv",
        "ausreichend",
        "viele",
        "groß",
    ],
}
ALL_VAGUE = VAGUE["en"] + VAGUE["de"]
MINOR_VAGUE = {"etc", "usw"}

# Expected results that do not say what to observe
GENERIC_EXPECTED = re.compile(
    r"\b(as per the (acceptance )?criteria|according to the (acceptance criteria|requirements?)|as expected|"
    r"works? (correctly|as expected|properly)|correctly handles?|adheres to|behaves correctly|meets the requirements?|"
    r"gemäß (den )?(anforderungen|akzeptanzkriterien)|wie erwartet|funktioniert (korrekt|richtig))\b",
    re.I,
)
PLACEHOLDER = re.compile(r"\[(measurable value|messbarer wert)\]|\b(tbd|tbc|todo)\b|\?\?", re.I)

_STEM = {"en": snowballstemmer.stemmer("english"), "de": snowballstemmer.stemmer("german")}


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


_STOP = _words(
    "the and for with that this when then given are was were will shall must should can not from after into "
    "der die das und mit für wenn dann wird werden kann nicht eine einer einem einen ist sind von nach"
)
# General test vocabulary: it appears in test cases of every story, so it says nothing about which story fits
_GENERIC = _words(
    "value values valid invalid partition partitions boundary boundaries rule rules input inputs accepted rejected "
    "error message messages shown displayed applies apply case test tests check system user result results "
    "wert werte gültig ungültig klasse grenzwert regel regeln eingabe akzeptiert abgelehnt fehlermeldung "
    "angezeigt greift keine prüfung"
)


def vague_terms(text: str) -> list[str]:
    """Vague words found in the text, English and German, in order of the word list."""
    low = text.lower()
    return [w for w in ALL_VAGUE if re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", low)]


def requirement_findings(
    title: str, goal: str, criteria: list[str], rules: list[str], benefit: str = ""
) -> list[dict]:
    """Rule-based review findings: vague words are major (minor for etc/usw), placeholders critical,
    a story and its criteria in different languages minor."""
    from .lang import detect

    text = " ".join([title, goal, benefit, *criteria, *rules])
    out = [
        {
            "type": "ambiguity",
            "severity": "minor" if w in MINOR_VAGUE else "major",
            "text": f"Vague term '{w}' cannot be tested objectively (rule check).",
            "evidence": w,
        }
        for w in vague_terms(text)
    ]
    if not criteria:
        out.append(
            {
                "type": "completeness",
                "severity": "critical",
                "text": "No acceptance criteria (rule check).",
                "evidence": "",
            }
        )
    m = PLACEHOLDER.search(text)
    if m:
        out.append(
            {
                "type": "completeness",
                "severity": "critical",
                "text": "Open point or placeholder must be replaced (rule check).",
                "evidence": m.group(0),
            }
        )
    if goal and criteria:
        story_lang, crit_lang = detect(f"{goal} {benefit}"), detect(" ".join(criteria))
        if story_lang != crit_lang:
            out.append(
                {
                    "type": "consistency",
                    "severity": "minor",
                    "text": f"Story ({story_lang}) and acceptance criteria ({crit_lang}) are in different "
                    "languages (rule check).",
                    "evidence": criteria[0][:80],
                }
            )
    return out


def vague_expected(expected: str) -> str | None:
    """Reason if an expected result is not checkable, else None."""
    if not expected.strip():
        return "empty expected result"
    terms = vague_terms(expected)
    if terms:
        return f"vague expected result ('{terms[0]}')"
    m = GENERIC_EXPECTED.search(expected)
    if m:
        return f"generic expected result ('{m.group(0)}')"
    return None


def stems(text: str, drop_generic: bool = False) -> set[str]:
    skip = _STOP | _GENERIC if drop_generic else _STOP
    words = [w for w in re.findall(r"[a-zäöüß]{3,}", text.lower()) if w not in skip]
    return {_STEM["en"].stemWord(w) for w in words} | {_STEM["de"].stemWord(w) for w in words}


def overlap(part: str, whole: str) -> float:
    """Share of the specific (non-generic) words of `part` whose English or German stem occurs in `whole`."""
    words = {w for w in re.findall(r"[a-zäöüß]{3,}", part.lower()) if w not in _STOP | _GENERIC}
    if not words:
        return 0.0
    target = stems(whole)
    hits = sum(1 for w in words if {_STEM["en"].stemWord(w), _STEM["de"].stemWord(w)} & target)
    return hits / len(words)


def other_story(
    case_text: str,
    expected: str,
    own: str,
    others: dict[str, str],
    margin: float = 0.25,
    minimum: float = 0.5,
    min_words: int = 2,
) -> str | None:
    """ID of another story that fits the case (or its expected result) clearly better than its own story.
    Parts with fewer than `min_words` specific words (e.g. 'Value is rejected with an error message') are skipped."""
    for part in (case_text, expected):
        specific = {w for w in re.findall(r"[a-zäöüß]{3,}", part.lower()) if w not in _STOP | _GENERIC}
        if len(specific) < min_words:
            continue
        mine = overlap(part, own)
        best = max(((overlap(part, t), rid) for rid, t in others.items()), default=(0.0, ""))
        if best[0] >= minimum and best[0] >= mine + margin:
            return best[1]
    return None


def norm(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower()).strip()


def numbers(text: str) -> list[str]:
    return sorted(re.findall(r"\d+(?:[.,]\d+)?", text))


def is_duplicate(a: str, b: str, threshold: float = 0.85) -> bool:
    """Near-identical text AND the same numbers: 'Boundary 7' and 'Partition 74' are different test cases."""
    return numbers(a) == numbers(b) and difflib.SequenceMatcher(None, norm(a), norm(b)).ratio() >= threshold
