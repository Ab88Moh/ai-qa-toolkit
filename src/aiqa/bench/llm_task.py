"""Benchmark task for one Ollama model: extract, review and design on the sample requirements.
Prints one JSON line: valid_json_rate, judge_avg (scored by the deterministic mock judge, the same for every
model), issues_found_rate (planted vague words in story 'Session timeout' that the review reports)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ..adapters import read_pdf
from ..agents.review import ReviewAgent
from ..agents.test_design import TestDesignAgent
from ..llm.base import LLMError
from ..llm.mock import judge_score
from ..llm.ollama import OllamaLLM

PLANTED = {"quickly", "reasonable", "user-friendly"}
SAMPLE = Path(__file__).resolve().parents[3] / "samples" / "banking_requirements_v1.pdf"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--url", default="http://localhost:11434")
    a = ap.parse_args()
    llm = OllamaLLM(a.model, a.url, temperature=0.0)
    ok = fail = 0
    try:
        reqs = read_pdf(SAMPLE, llm)
        ok += 1
    except LLMError:
        print(json.dumps({"valid_json_rate": 0.0, "judge_avg": 0.0, "issues_found_rate": 0.0}))
        return
    found: set[str] = set()
    scores: list[float] = []
    for r in reqs[:4]:
        try:
            rv = ReviewAgent(llm).review(r)
            ok += 1
            found |= {w for w in PLANTED for f in rv.findings if w in (f.evidence + f.text).lower()}
            cases, _ = TestDesignAgent(llm, max_gen_calls=2).design(r)
            ok += 1
            scores += [
                judge_score({"case": c.model_dump(mode="json"), "story": r.model_dump()})["score"]
                for c in cases
            ]
        except LLMError:
            fail += 1
    print(
        json.dumps(
            {
                "valid_json_rate": round(ok / (ok + fail), 3),
                "judge_avg": round(sum(scores) / len(scores), 2) if scores else 0.0,
                "issues_found_rate": round(len(found) / len(PLANTED), 3),
                "tokens": llm.usage.tokens,
            }
        )
    )


if __name__ == "__main__":
    main()
