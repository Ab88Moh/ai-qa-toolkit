"""Dense embeddings. fastembed runs the multilingual model on CPU without PyTorch (~220 MB).
HashEmbedder needs no download; it is for unit tests and offline CI only (no real semantics)."""

from __future__ import annotations

import math
import re
import zlib
from typing import Protocol

from ..config import Settings


class Embedder(Protocol):
    dim: int
    name: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class FastEmbedder:
    def __init__(self, model: str):
        from fastembed import TextEmbedding

        self.name = model
        self._m = TextEmbedding(model)
        self.dim = len(next(iter(self._m.embed(["probe"]))))

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for v in self._m.embed(texts):
            n = math.sqrt(float((v * v).sum())) or 1.0
            out.append((v / n).tolist())  # unit length, so a dot product is the cosine
        return out


class HashEmbedder:
    """Bag of word stems and character trigrams hashed into a fixed vector."""

    def __init__(self, dim: int = 384):
        self.dim = dim
        self.name = f"hash-{dim}"

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for t in texts:
            v = [0.0] * self.dim
            for w in re.findall(r"[a-zäöüß0-9]+", t.lower()):
                feats = [w[:6]] + [w[i : i + 3] for i in range(max(1, len(w) - 2))]
                for f in feats:
                    h = zlib.crc32(f.encode())
                    v[h % self.dim] += 1.0 if (h >> 16) & 1 else -1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


_cache: dict[str, Embedder] = {}


def make_embedder(settings: Settings) -> Embedder:
    key = settings.embedding.provider + ":" + settings.embedding.dense_model
    if key not in _cache:
        if settings.embedding.provider == "hash":
            _cache[key] = HashEmbedder()
        else:
            _cache[key] = FastEmbedder(settings.embedding.dense_model)
    return _cache[key]
