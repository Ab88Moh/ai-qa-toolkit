"""Qdrant knowledge store: local folder mode (no Docker) on a laptop, server mode in Codespaces/CI."""

from __future__ import annotations

import uuid
from typing import Any

from qdrant_client import QdrantClient
from qdrant_client import models as m

from ..config import Settings
from . import sparse
from .chunk import Chunk
from .embed import Embedder, make_embedder

COLLECTIONS = {
    "requirements": "Confirmed stories of every requirements version",
    "domain_docs": "Specs, business rules, glossary, regulations",
    "test_history": "Approved test cases and past defect reports",
    "tool_knowledge": "Tool documentation and earlier benchmark results",
}
NS = uuid.UUID("6f2b1a52-6c1e-4a59-9a5e-1c3f1f1d2a10")


class KnowledgeStore:
    def __init__(
        self, settings: Settings, client: QdrantClient | None = None, embedder: Embedder | None = None
    ):
        self.settings = settings
        q = settings.qdrant
        if client is not None:
            self.client = client
        elif q.mode == "server":
            self.client = QdrantClient(url=q.url)
        elif q.path == ":memory:":
            self.client = QdrantClient(":memory:")
        else:
            self.client = QdrantClient(path=q.path)
        self._embedder = embedder

    @property
    def embedder(self) -> Embedder:
        if self._embedder is None:
            self._embedder = make_embedder(self.settings)
        return self._embedder

    def ensure(self, name: str) -> None:
        if not self.client.collection_exists(name):
            self.client.create_collection(
                name,
                vectors_config={"dense": m.VectorParams(size=self.embedder.dim, distance=m.Distance.COSINE)},
                sparse_vectors_config={"kw": m.SparseVectorParams(modifier=m.Modifier.IDF)},
            )

    def upsert(self, collection: str, chunks: list[Chunk]) -> int:
        if not chunks:
            return 0
        self.ensure(collection)
        dense = self.embedder.embed([c.text for c in chunks])
        points = []
        for c, v in zip(chunks, dense, strict=True):
            idx, val = sparse.encode(c.text, c.meta.get("lang", "en"))
            points.append(
                m.PointStruct(
                    id=str(uuid.uuid5(NS, c.id)),
                    vector={"dense": v, "kw": m.SparseVector(indices=idx, values=val)},
                    payload={"chunk_id": c.id, "text": c.text, **c.meta},
                )
            )
        self.client.upsert(collection, points)
        return len(points)

    @staticmethod
    def _filter(filters: dict[str, Any] | None) -> m.Filter | None:
        if not filters:
            return None
        must = []
        for k, v in filters.items():
            if v is None or v == "" or v == []:
                continue
            if isinstance(v, list):
                must.append(m.FieldCondition(key=k, match=m.MatchAny(any=v)))
            else:
                must.append(m.FieldCondition(key=k, match=m.MatchValue(value=v)))
        return m.Filter(must=must) if must else None

    def search(
        self,
        collection: str,
        query: str,
        k: int | None = None,
        filters: dict[str, Any] | None = None,
        mode: str = "hybrid",
    ) -> list[dict[str, Any]]:
        """Hybrid search: dense (meaning) and keyword (exact words) results fused with RRF."""
        if not query.strip() or not self.client.collection_exists(collection):
            return []
        k = k or self.settings.rag.top_k
        flt = self._filter(filters)
        dense = self.embedder.embed([query])[0]
        idx, val = sparse.encode_query(query)
        kw = m.SparseVector(indices=idx, values=val)
        if mode == "dense":
            res = self.client.query_points(collection, query=dense, using="dense", limit=k, query_filter=flt)
        elif mode == "keyword":
            res = self.client.query_points(collection, query=kw, using="kw", limit=k, query_filter=flt)
        else:
            res = self.client.query_points(
                collection,
                prefetch=[
                    m.Prefetch(query=dense, using="dense", limit=k * 4, filter=flt),
                    m.Prefetch(query=kw, using="kw", limit=k * 4, filter=flt),
                ],
                query=m.FusionQuery(fusion=m.Fusion.RRF),
                limit=k,
                query_filter=flt,
            )
        return [{"id": p.payload["chunk_id"], "score": round(p.score, 4), **p.payload} for p in res.points]

    def set_current(self, collection: str, filters: dict[str, Any], current: bool) -> None:
        if self.client.collection_exists(collection):
            self.client.set_payload(collection, {"current": current}, points=self._filter(filters))

    def delete(self, collection: str, filters: dict[str, Any]) -> None:
        if self.client.collection_exists(collection):
            self.client.delete(collection, points_selector=m.FilterSelector(filter=self._filter(filters)))

    def stats(self) -> dict[str, int]:
        return {
            c: (self.client.count(c).count if self.client.collection_exists(c) else 0) for c in COLLECTIONS
        }

    def dense_similarity(self, a: str, b: str) -> float:
        va, vb = self.embedder.embed([a, b])
        return sum(x * y for x, y in zip(va, vb, strict=True))
