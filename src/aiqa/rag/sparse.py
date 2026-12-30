"""Keyword (sparse) vectors with English/German stemming. Qdrant applies IDF, which makes this BM25-like.
German compounds: long words also index their 5-8 letter endings, so 'Sperre' finds 'Kontosperre'."""

from __future__ import annotations

import math
import re
import zlib
from collections import Counter

import snowballstemmer

_STEM = {"en": snowballstemmer.stemmer("english"), "de": snowballstemmer.stemmer("german")}
STOP = {
    "en": set(
        [
            "a",
            "an",
            "the",
            "and",
            "or",
            "of",
            "to",
            "in",
            "on",
            "for",
            "with",
            "as",
            "is",
            "are",
            "be",
            "been",
            "by",
            "at",
            "it",
            "this",
            "that",
            "i",
            "my",
            "me",
            "we",
            "our",
            "you",
            "your",
            "when",
            "then",
            "given",
            "so",
            "can",
            "will",
            "shall",
            "must",
            "should",
            "not",
            "no",
            "from",
            "after",
            "before",
        ]
    ),
    "de": set(
        [
            "der",
            "die",
            "das",
            "den",
            "dem",
            "des",
            "ein",
            "eine",
            "einen",
            "einem",
            "und",
            "oder",
            "zu",
            "im",
            "in",
            "am",
            "an",
            "auf",
            "für",
            "mit",
            "als",
            "ist",
            "sind",
            "wird",
            "werden",
            "ich",
            "mein",
            "meine",
            "wir",
            "sie",
            "es",
            "wenn",
            "dann",
            "damit",
            "nicht",
            "kein",
            "keine",
            "von",
            "nach",
            "vor",
            "bei",
            "soll",
            "muss",
            "kann",
        ]
    ),
}


def _features(text: str, lang: str) -> Counter[str]:
    c: Counter[str] = Counter()
    for w in re.findall(r"[a-zäöüß0-9-]+", text.lower()):
        w = w.strip("-")
        if not w or w in STOP[lang]:
            continue
        c[_STEM[lang].stemWord(w)] += 1.0
        if lang == "de" and len(w) >= 9:
            for k in range(5, 9):
                c["~" + _STEM[lang].stemWord(w[-k:])] += 0.5
        if lang == "de" and len(w) <= 8 and w.isalpha():
            c["~" + _STEM[lang].stemWord(w)] += 0.5  # lets a short query word match a compound ending
    return c


def keyword_terms(query: str, text: str) -> list[str]:
    """Query words found in the text with the same stemming as the keyword search (English or German, including
    German compound endings: 'Limit' finds 'Tageslimit'). Empty if no query word occurs."""
    found = []
    for w in re.findall(r"[a-zäöüß0-9-]+", query.lower()):
        if w in STOP["en"] or w in STOP["de"]:  # 'nach', 'the' … are no keyword match
            continue
        for lang in ("en", "de"):
            q = {f for f in _features(w, lang) if not f.startswith("~")}
            t = _features(text, lang)
            if q & set(t) or {"~" + f for f in q} & set(t):
                found.append(w)
                break
    return found


def encode(text: str, lang: str = "en") -> tuple[list[int], list[float]]:
    feats = _features(text, lang if lang in _STEM else "en")
    idx: dict[int, float] = {}
    for f, tf in feats.items():
        i = zlib.crc32(f.encode()) & 0x7FFFFFFF
        idx[i] = idx.get(i, 0.0) + 1.0 + math.log(tf) if tf >= 1 else idx.get(i, 0.0) + tf
    return list(idx), list(idx.values())


def encode_query(text: str) -> tuple[list[int], list[float]]:
    """The query language is unknown, so encode with both stemmers and keep the maximum weight."""
    merged: dict[int, float] = {}
    for lang in ("en", "de"):
        for i, v in zip(*encode(text, lang), strict=True):
            merged[i] = max(merged.get(i, 0.0), v)
    return list(merged), list(merged.values())
