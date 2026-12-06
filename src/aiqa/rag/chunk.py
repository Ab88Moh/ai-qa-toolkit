"""Chunking: one chunk per story; documents by section, ~400 tokens with 15% overlap."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..lang import detect
from ..schemas import Requirement


@dataclass
class Chunk:
    id: str
    text: str
    meta: dict[str, Any] = field(default_factory=dict)


def chunk_requirement(r: Requirement) -> Chunk:
    return Chunk(
        id=f"req:{r.id}:v{r.source.version}",
        text=r.text(),
        meta={
            "story_id": r.id,
            "title": r.title,
            "version": r.source.version,
            "source": r.source.file,
            "pages": r.source.pages,
            "lang": r.lang,
            "priority": r.priority,
            "doc_type": "requirement",
            "current": True,
        },
    )


SECTION = re.compile(r"^(#{1,4}\s+.+|\d+(\.\d+)*\.?\s+[A-ZÄÖÜ].{0,80})$", re.M)


def chunk_document(
    text: str,
    source: str,
    doc_type: str,
    page: int | None = None,
    max_tokens: int = 400,
    overlap: float = 0.15,
    extra: dict[str, Any] | None = None,
) -> list[Chunk]:
    parts, last = [], 0
    for m in SECTION.finditer(text):
        if m.start() > last:
            parts.append(text[last : m.start()])
        last = m.start()
    parts.append(text[last:])
    max_words = int(max_tokens / 1.3)
    step = max(1, int(max_words * (1 - overlap)))
    chunks: list[Chunk] = []
    for part in (p.strip() for p in parts):
        if not part:
            continue
        words = part.split()
        heading = part.splitlines()[0][:80]
        for k, start in enumerate(range(0, max(1, len(words) - max_words + step), step)):
            piece = " ".join(words[start : start + max_words])
            cid = f"{doc_type}:{source}:{page or 0}:{len(chunks)}"
            meta = {
                "source": source,
                "doc_type": doc_type,
                "page": page,
                "section": heading,
                "part": k,
                "lang": detect(piece),
                "current": True,
                **(extra or {}),
            }
            chunks.append(Chunk(cid, piece, meta))
    return chunks
