"""Command line:  aiqa index | search | run | bench | rag-eval | runs"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import typer

from . import decisions
from .config import load_settings
from .workspace import Workspace

app = typer.Typer(add_completion=False, help="AI QA Toolkit: ISTQB requirements review and test design.")


def ws() -> Workspace:
    return Workspace(load_settings())


@app.command()
def index() -> None:
    """Index knowledge/ (samples and private) into Qdrant. Only changed files are re-indexed."""
    typer.echo(json.dumps(ws().ingest(), indent=1))


@app.command()
def search(query: str, k: int = 10, lang: str = typer.Option("", help="en or de")) -> None:
    """Find stories related to a keyword (hybrid search, English and German)."""
    for h in ws().search(query, k=k, lang=lang or None):
        typer.echo(f"{h['story_id']:9} v{h['version']}  p.{h['pages']}  {h['score']:.3f}  {h['title']}")


@app.command()
def run(
    file: Path,
    new_version: bool = typer.Option(False, "--new-version", help="Compare with the last signed-off run"),
    auto: bool = typer.Option(False, help="CI mode: no overrides; failed stories stay unapproved"),
) -> None:
    """Import a requirements PDF/XLSX and run the pipeline. Exit 0 = ready for test execution,
    2 = Gate 1 failures, 3 = Gate 2 failures, 4 = waiting for a person (without --auto)."""
    w = ws()
    prev = w.latest_signed_run() if new_version else None
    st = w.import_file(file, previous=prev)
    typer.echo(f"run {st.run_id}: {len(st.requirements)} stories from {file.name} (v{st.version})")
    if not auto:
        typer.echo("Confirm the extracted stories in the GUI (streamlit run gui/app.py).")
        raise typer.Exit(4)
    user = "ci-auto"
    w.confirm(st, user)
    point = w.run(st)
    while point != "sign_off":
        if point == "approve_changes":
            decisions.approve_changes(st, user)
        elif point == "gate1_review":
            decisions.gate1_done(st, user)
        elif point == "gate2_review":
            decisions.gate2_done(st, w.settings.gates.gate2_min_judge, user)
        elif point == "finish":
            break
        point = w.run(st)
    files = w.export(st)
    m = st.report["metrics"] if st.report else {}
    typer.echo(
        json.dumps(
            {
                "run_id": st.run_id,
                "gate1_failed": st.gate1.failed_ids if st.gate1 else [],
                "gate2_failed": st.gate2.failed_ids if st.gate2 else [],
                "ready": m.get("ready"),
                "cases": m.get("cases_kept"),
                "report": str(files.get("html", "")),
            },
            indent=1,
        )
    )
    if st.change_report:
        typer.echo(
            "changes: " + json.dumps({k: st.change_report[k] for k in ("added", "changed", "deleted")})
        )
    if st.gate1 and st.gate1.failed_ids:
        raise typer.Exit(2)
    if st.gate2 and st.gate2.failed_ids:
        raise typer.Exit(3)


@app.command()
def bench(
    group: str = typer.Argument(..., help="static_analysis | test_automation | llm_models | ci_cd"),
    experimental: bool = False,
) -> None:
    """Benchmark the tools of one group and print the ranking."""
    r = ws().benchmark(group, experimental)
    for x in r["ranking"]:
        typer.echo(
            f"{x['tool']:16} {x['total']:5.1f}  " + "  ".join(f"{k} {v:5.1f}" for k, v in x["scores"].items())
        )
    for s in r["skipped"]:
        typer.echo(f"skipped {s['tool']}: {s['reason']}")
    typer.echo(r["explanation"])


@app.command("rag-eval")
def rag_eval(
    golden: Path = Path("tests/golden/rag_queries.yaml"), file: Path = Path("samples/requirements_v1.pdf")
) -> None:
    """Golden-set retrieval test: recall@5 and MRR. Fails (exit 1) below the thresholds in aiqa.yaml."""
    from .rag.evaluate import evaluate

    w = ws()
    res = evaluate(w, golden, file)
    typer.echo(json.dumps(res, indent=1, ensure_ascii=False))
    rag = w.settings.rag
    if res["recall_at_5"] < rag.min_recall_at_5 or res["mrr"] < rag.min_mrr:
        sys.exit(1)


@app.command()
def runs() -> None:
    """List runs."""
    from .state import RunState

    for r in RunState.list_runs(ws().data):
        typer.echo(
            f"{r['run_id']}  v{r['version']}  {r['created']}  {'signed off' if r['signed_off'] else 'open'}  {r['source']}"
        )


if __name__ == "__main__":
    app()
