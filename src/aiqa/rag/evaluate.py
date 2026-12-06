"""Golden-set evaluation of retrieval: recall@5 and MRR, per language and overall."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from ..adapters import read_pdf
from ..llm.mock import MockLLM
from ..rag.ingest import index_requirements


def evaluate(ws: Any, golden: str | Path, sample: str | Path, k: int = 5) -> dict[str, Any]:
    """Index the sample stories (extracted with the deterministic mock), then run every golden query.
    Expected results are story titles, so the test does not depend on generated IDs."""
    cases = yaml.safe_load(Path(golden).read_text(encoding="utf-8"))["queries"]
    reqs = read_pdf(sample, MockLLM(), label="golden-" + Path(sample).name)
    ws.store.delete("requirements", {"source": "golden-" + Path(sample).name})
    index_requirements(ws.store, reqs)
    hits_at_k, rr, rows = 0, 0.0, []
    by_kind: dict[str, list[int]] = {}
    for c in cases:
        res = ws.store.search("requirements", c["q"], k=k, filters={"source": "golden-" + Path(sample).name})
        titles = [h["title"] for h in res]
        rank = next((i + 1 for i, t in enumerate(titles) if t == c["expect"]), None)
        hit = rank is not None
        hits_at_k += hit
        rr += 1 / rank if rank else 0.0
        by_kind.setdefault(c.get("kind", "en"), []).append(int(hit))
        rows.append({"q": c["q"], "expect": c["expect"], "rank": rank})
    n = len(cases)
    return {
        "queries": n,
        "recall_at_5": round(hits_at_k / n, 3),
        "mrr": round(rr / n, 3),
        "recall_by_kind": {kd: round(sum(v) / len(v), 3) for kd, v in by_kind.items()},
        "misses": [r for r in rows if r["rank"] is None],
    }
