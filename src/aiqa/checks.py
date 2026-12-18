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


def _f(type_: str, severity: str, text: str, evidence: str = "") -> dict:
    return {"type": type_, "severity": severity, "text": f"{text} (rule check)", "evidence": evidence}


def requirement_findings(
    title: str,
    goal: str,
    criteria: list[str],
    rules: list[str],
    benefit: str = "",
    role: str | None = None,
) -> list[dict]:
    """Rule-based review findings, independent of any model.
    major: vague words · critical: no acceptance criteria, placeholders such as TBD
    minor: 'and/or', no role (As a …), no benefit (so that …), story and criteria in different languages"""
    from .lang import detect

    text = " ".join([title, goal, benefit, *criteria, *rules])
    out = [
        _f(
            "ambiguity",
            "minor" if w in MINOR_VAGUE else "major",
            f"Vague term '{w}' cannot be tested objectively",
            w,
        )
        for w in vague_terms(text)
    ]
    if not criteria:
        out.append(_f("completeness", "critical", "No acceptance criteria"))
    m = PLACEHOLDER.search(text)
    if m:
        out.append(_f("completeness", "critical", "Open point or placeholder must be replaced", m.group(0)))
    m = re.search(r"\band/or\b|\bund/oder\b", text, re.I)
    if m:
        out.append(_f("ambiguity", "minor", "'and/or' leaves the rule open", m.group(0)))
    if role is not None and goal and not role.strip():
        out.append(_f("completeness", "minor", "No role: who needs this? (As a …)"))
    if goal and not benefit.strip():
        out.append(_f("completeness", "minor", "No benefit: why is it needed? (so that …)"))
    if goal and criteria:
        story_lang, crit_lang = detect(f"{goal} {benefit}"), detect(" ".join(criteria))
        if story_lang != crit_lang:
            out.append(
                _f(
                    "consistency",
                    "minor",
                    f"Story ({story_lang}) and acceptance criteria ({crit_lang}) are in different languages",
                    criteria[0][:80],
                )
            )
    return out


UNITS = {
    "eur": "eur",
    "euro": "eur",
    "€": "eur",
    "minute": "minute",
    "minutes": "minute",
    "minuten": "minute",
    "min": "minute",
    "hour": "hour",
    "hours": "hour",
    "stunde": "hour",
    "stunden": "hour",
    "second": "second",
    "seconds": "second",
    "sekunden": "second",
    "day": "day",
    "days": "day",
    "tag": "day",
    "tage": "day",
    "tagen": "day",
    "month": "month",
    "months": "month",
    "monat": "month",
    "monate": "month",
    "monaten": "month",
    "attempt": "attempt",
    "attempts": "attempt",
    "login": "attempt",
    "logins": "attempt",
    "versuch": "attempt",
    "versuche": "attempt",
    "versuchen": "attempt",
    "fehlversuche": "attempt",
    "character": "character",
    "characters": "character",
    "zeichen": "character",
    "digit": "digit",
    "digits": "digit",
    "stellen": "digit",
    "ziffern": "digit",
    "password": "password",
    "passwords": "password",
}


_QSTOP = _words(
    "least most more than less fewer up to at after within before maximum minimum exactly about per every each "
    "mindestens höchstens mehr weniger als bis nach innerhalb vor genau pro jede jeder jeden alle "
    "has have had hat haben is are ist sind be being the a an of in on for with und oder and or without ohne"
)


def _content(words: list[str]) -> set[str]:
    return {
        w
        for w in words
        if len(w) >= 4 and w not in _STOP | _QSTOP | _GENERIC and w not in UNITS and not w[0].isdigit()
    }


def _related(a: set[str], b: set[str]) -> bool:
    """Shared topic word. German compounds count ('betrag' and 'mindestbetrag'), English negations do not
    ('inactivity' is the opposite of 'activity')."""
    stem = lambda w: _STEM["en"].stemWord(_STEM["de"].stemWord(w))  # noqa: E731
    sa, sb = {stem(w) for w in a}, {stem(w) for w in b}
    if sa & sb:
        return True
    for x in sa:
        for y in sb:
            long, short = (x, y) if len(x) >= len(y) else (y, x)
            prefix = long[: len(long) - len(short)]
            if (
                len(short) >= 5
                and long.endswith(short)
                and prefix not in ("in", "un", "non", "dis", "im", "ir", "il")
            ):
                return True
    return False


def quantities(text: str) -> list[tuple[str, float, set[str]]]:
    """(unit, number, topic words around it). The unit is the first known unit word after a number, up to 6 words
    ahead ('at least 8 and at most 64 characters' gives 8 and 64 characters). Section numbers such as
    '## 1 Login protection' are ignored."""
    text = re.sub(r"#+\s*\d+(\.\d+)*", " ", text.lower())
    out = []
    # topic words come from the same sentence only ('0.01' and '0,01' are not sentence ends)
    for sentence in re.split(r"\n|[.;!?](?=\s|$)", text):
        tokens = re.findall(r"\d+(?:[.,]\d+)?|[\w€äöüß]+", sentence)
        for k, tok in enumerate(tokens):
            if not re.fullmatch(r"\d+(?:[.,]\d+)?", tok):
                continue
            for d, w in enumerate(tokens[k + 1 : k + 7]):
                if w in UNITS:
                    topic = _content(tokens[max(0, k - 5) : k] + tokens[k + 1 : k + 2 + d + 3])
                    out.append((UNITS[w], float(tok.replace(",", ".")), topic))
                    break
    return out


def number_conflicts(story: str, passages: list[dict], min_topic: float = 0.15) -> list[dict]:
    """Possible contradictions with domain documents: the document states a different number for the same unit
    AND the same topic (e.g. 5 failed logins in the story, 3 failed logins in the security policy), and never
    the story's number. Reported as 'possible conflict' for a person to check.
    "Never" means in none of the retrieved passages of the same document: a loan term of 12 months is no conflict
    with a deposit term of 3-60 months when the loan passage of the same policy states 12 months."""
    mine = quantities(story)
    if not mine:
        return []
    stated: dict[tuple[str, str], list[tuple[float, set[str]]]] = {}  # (document, unit) -> values with topic
    for p in passages:
        for u, v, t in quantities(p["text"]):
            stated.setdefault((p.get("source", ""), u), []).append((v, t))
    out = []
    for p in passages:
        if overlap(story, p["text"]) < min_topic:
            continue
        theirs = quantities(p["text"])
        for unit, value, topic in mine:
            related = [(v, t) for u, v, t in theirs if u == unit and _related(topic, t)]
            elsewhere = {v for v, t in stated.get((p.get("source", ""), unit), []) if _related(topic, t)}
            if related and value not in elsewhere:
                other = ", ".join(f"{v:g}" for v in sorted({v for v, _ in related}))
                out.append(
                    _f(
                        "consistency",
                        "major",
                        f"Possible conflict with {p.get('source', 'a domain document')}: story says "
                        f"{value:g} {unit}, document says {other} {unit}",
                        p["text"][:120],
                    )
                )
                break
    return out[:2]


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


_NEGATION = re.compile(r"\b(not|no|never|without|nicht|kein|keine|keinen|nie|ohne)\b", re.I)


def wording_only(old: str, new: str, threshold: float = 0.9) -> bool:
    """Editorial change: same numbers, same negations, and nearly the same text. Anything else goes to the model."""
    return (
        numbers(old) == numbers(new)
        and len(_NEGATION.findall(old)) == len(_NEGATION.findall(new))
        and difflib.SequenceMatcher(None, norm(old), norm(new)).ratio() >= threshold
    )


NEGATIVE = re.compile(
    r"\b(invalid|ungültig\w*|reject\w*|denied|declined|refused|error|fehler\w*|abgelehnt|gesperrt wird nicht"
    r"|not (accepted|allowed|possible|executed|saved|stored|sent|shown|performed|triggered)"
    r"|nicht (erlaubt|möglich|ausgeführt|akzeptiert|gespeichert|angezeigt|gesendet)|outside|unzulässig)",
    re.I,
)
INVALID_SIDE = re.compile(
    r"\b(if|when|only|must|shall|not|cannot|can't|no|at least|at most|more than|less than|exceed\w*|between|error"
    r"|reject\w*|wenn|falls|nur|muss|nicht|kein\w*|mindestens|höchstens|mehr als|weniger als|überschreit\w*"
    r"|zwischen|fehler\w*|abgelehnt|\d+)\b",
    re.I,
)


def test_type(title: str, expected: str) -> str:
    """'negative' if the case checks invalid input, a violated rule or an invalid transition, else 'positive'."""
    return "negative" if NEGATIVE.search(f"{title} {expected}") else "positive"


def has_invalid_side(text: str) -> bool:
    """A criterion or condition that can be violated (a limit, a rule, an if/then, a must): needs a negative test."""
    return bool(INVALID_SIDE.search(text))
