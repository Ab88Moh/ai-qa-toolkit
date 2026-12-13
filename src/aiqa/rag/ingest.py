"""Ingestion: knowledge/ folders and GUI uploads → chunks → Qdrant. Only changed files are re-indexed."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pandas as pd

from ..schemas import Requirement
from .chunk import Chunk, chunk_document, chunk_requirement
from .store import KnowledgeStore

FOLDER_COLLECTION = {
    "domain": "domain_docs",
    "tests": "test_history",
    "defects": "test_history",
    "tools": "tool_knowledge",
}
TEXT_EXT = {".md", ".txt", ".pdf", ".docx"}
TABLE_EXT = {".csv", ".xlsx", ".json"}


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def read_text(path: Path) -> list[tuple[str, int | None]]:
    """(text, page) pieces of a text document."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        from ..adapters.pdf import read_pages

        return [(t, i) for i, t in enumerate(read_pages(path), start=1)]
    if ext == ".docx":
        import docx

        return [("\n".join(p.text for p in docx.Document(str(path)).paragraphs), None)]
    return [(path.read_text(encoding="utf-8"), None)]


def read_rows(path: Path) -> list[dict[str, Any]]:
    ext = path.suffix.lower()
    if ext == ".csv":
        return pd.read_csv(path, dtype=str).fillna("").to_dict("records")
    if ext == ".xlsx":
        return pd.read_excel(path, dtype=str).fillna("").to_dict("records")
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, list) else data.get("items", [data])


def chunks_for_file(
    path: Path, doc_type: str, settings_tokens: int = 400, overlap: float = 0.15
) -> list[Chunk]:
    name = path.name
    if path.suffix.lower() in TABLE_EXT:
        out = []
        for i, row in enumerate(read_rows(path)):
            text = "; ".join(f"{k}: {v}" for k, v in row.items() if str(v).strip())
            tool = row.get("tool") or row.get("Tool") or ""
            meta = {
                "source": name,
                "doc_type": doc_type,
                "row": i + 2,
                "current": True,
                "story_id": row.get("req_id") or row.get("story_id") or "",
                "tool": tool,
            }
            from ..lang import detect

            meta["lang"] = detect(text)
            out.append(Chunk(f"{doc_type}:{name}:row{i}", text, meta))
        return out
    chunks = []
    for text, page in read_text(path):
        extra = {"tool": path.stem.split("_")[0]} if doc_type == "tool" else None
        chunks += chunk_document(text, name, doc_type, page, settings_tokens, overlap, extra)
    return chunks


def ingest_knowledge(store: KnowledgeStore, root: str | Path, manifest_path: str | Path) -> dict[str, Any]:
    """Index every file under knowledge/<samples|private>/<domain|tests|defects|tools>/ whose hash changed."""
    root, manifest_path = Path(root), Path(manifest_path)
    manifest: dict[str, str] = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    stats = store.stats()
    for key in list(
        manifest
    ):  # the index was lost (deleted folder, in-memory store): index these files again
        coll = FOLDER_COLLECTION.get(Path(key).parent.name)
        if coll and stats.get(coll, 0) == 0:
            del manifest[key]
    seen, added, skipped = set(), 0, 0
    for path in sorted(root.glob("*/*/*")):
        folder = path.parent.name
        if folder not in FOLDER_COLLECTION or path.suffix.lower() not in TEXT_EXT | TABLE_EXT:
            continue
        key = str(path.relative_to(root))
        seen.add(key)
        h = file_hash(path)
        if manifest.get(key) == h:
            skipped += 1
            continue
        coll = FOLDER_COLLECTION[folder]
        doc_type = {"domain": "domain", "tests": "test", "defects": "defect", "tools": "tool"}[folder]
        store.delete(coll, {"source": path.name})
        added += store.upsert(
            coll, chunks_for_file(path, doc_type, store.settings.rag.chunk_tokens, store.settings.rag.overlap)
        )
        manifest[key] = h
    removed = [k for k in manifest if k not in seen]
    for k in removed:
        coll = FOLDER_COLLECTION.get(Path(k).parent.name)
        if coll:
            store.delete(coll, {"source": Path(k).name})
        manifest.pop(k)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=1))
    return {
        "chunks_added": added,
        "files_unchanged": skipped,
        "files_removed": len(removed),
        "stats": store.stats(),
    }


def index_requirements(store: KnowledgeStore, reqs: list[Requirement]) -> int:
    return store.upsert("requirements", [chunk_requirement(r) for r in reqs])
