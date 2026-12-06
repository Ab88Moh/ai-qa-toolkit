"""Tiny English/German language detector (stopword counts), no extra dependency."""

import re

_EN = set(
    [
        "the",
        "and",
        "to",
        "of",
        "a",
        "in",
        "is",
        "that",
        "for",
        "with",
        "as",
        "i",
        "want",
        "so",
        "be",
        "when",
        "then",
        "given",
        "should",
        "user",
        "can",
        "not",
        "on",
    ]
)
_DE = set(
    [
        "der",
        "die",
        "das",
        "und",
        "zu",
        "ist",
        "nicht",
        "ein",
        "eine",
        "als",
        "ich",
        "möchte",
        "damit",
        "wenn",
        "dann",
        "soll",
        "sollen",
        "mit",
        "für",
        "auf",
        "den",
        "dem",
        "des",
        "wird",
        "werden",
        "kann",
        "benutzer",
        "gegeben",
    ]
)


def detect(text: str) -> str:
    words = re.findall(r"[a-zäöüß]+", text.lower())
    en = sum(w in _EN for w in words)
    de = sum(w in _DE for w in words) + 2 * sum(ch in "äöüß" for ch in text.lower())
    return "de" if de > en else "en"
