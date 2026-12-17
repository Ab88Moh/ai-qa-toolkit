"""Command line:  aiqa index | search | run | bench | rag-eval | runs"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import typer

from . import decisions
from .config import load_settings
from .schemas import AgentStep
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
    max_stories: int = typer.Option(
        0, "--max-stories", help="Use only the first N stories (quick demo); 0 = all"
    ),
    quiet: bool = typer.Option(False, help="No progress lines"),
) -> None:
    """Import a requirements PDF/XLSX and run the pipeline. Exit 0 = ready for test execution,
    2 = Gate 1 failures, 3 = Gate 2 failures, 4 = waiting for a person (without --auto)."""
    w = ws()
    t0 = time.perf_counter()

    def say(msg: str) -> None:
        if not quiet:
            m, s = divmod(int(time.perf_counter() - t0), 60)
            typer.echo(f"[{m:3d}:{s:02d}] {msg}")  # click.echo flushes, so CI logs show progress live

    def step(st_: AgentStep) -> None:
        say(f"{st_.agent:13} {st_.action:30} {st_.summary}"[:200])

    prev = w.latest_signed_run() if new_version else None
    st = w.import_file(
        file, previous=prev, progress=lambda m: say(f"{'extract':13} {m}"), max_stories=max_stories or None
    )
    typer.echo(
        f"run {st.run_id}: {len(st.active_reqs())} of {len(st.requirements)} stories from {file.name} "
        f"(v{st.version})"
    )
    if not auto:
        typer.echo("Confirm the extracted stories in the GUI (streamlit run gui/app.py).")
        raise typer.Exit(4)
    user = "ci-auto"
    w.confirm(st, user)
    point = w.run(st, step)
    while point != "sign_off":
        if point == "approve_changes":
            decisions.approve_changes(st, user)
        elif point == "gate1_review":
            decisions.gate1_done(st, user)
        elif point == "conditions_review":
            decisions.conditions_done(st, user)
        elif point == "gate2_review":
            decisions.gate2_done(st, w.settings.gates.gate2_min_judge, user)
        elif point == "finish":
            break
        say(f"{'person (CI)':13} {point:30} recorded as ci-auto")
        point = w.run(st, step)
    files = w.export(st)
    u = w.llm.usage
    say(f"LLM: {u.calls} calls, {u.tokens} tokens, {u.seconds:.0f} s ({w.llm.name}:{w.llm.model})")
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
    if not r["comparison"]:
        for m in r["measured"]:
            x = m["raw"]
            typer.echo(
                f"{m['tool']:16} measured: {x['seconds']} s, CPU {x['cpu_seconds']} s, "
                f"{x['peak_mb']} MB, quality {x['quality']}"
            )
    for x in r["ranking"]:
        typer.echo(
            f"{x['tool']:16} {x['total']:5.1f}  " + "  ".join(f"{k} {v:5.1f}" for k, v in x["scores"].items())
        )
    for s in r["skipped"]:
        typer.echo(f"skipped {s['tool']}: {s['reason']}")
    typer.echo(r["explanation"])


@app.command("evaluate")
def evaluate_cmd(
    file: Path = typer.Argument(Path("samples/banking_requirements_v1.pdf")),
    catalog: Path = typer.Option(Path("samples/banking_catalog.yaml"), help="Answer key"),
    stage: str = typer.Option("review", help="review (extraction, review, Gate 1) or full (whole pipeline)"),
    v2: Path = typer.Option(None, help="Version 2 of the document: also evaluate the impact analysis"),
    json_out: Path = typer.Option(None, "--json", help="Also write the result as JSON"),
    min_detection: float = typer.Option(0.0, help="Exit 1 if the defect detection percentage is lower"),
    design_limit: int = typer.Option(
        0, help="Stage full: design tests for the first N approved stories only (0 = all)"
    ),
    max_retries: int = typer.Option(
        -1, help="Gate 2 design retries (-1 = as in aiqa.yaml, 0 = first design only)"
    ),
    time_budget: float = typer.Option(
        0, help="Minutes; after them no further story is designed or judged (0 = none)"
    ),
) -> None:
    """Run the pipeline on a sample with planted errors and compare the result with its answer key."""
    from .evaluate import evaluate, render

    res = evaluate(
        ws(),
        file,
        catalog,
        stage,
        v2,
        progress=lambda m: typer.echo(f"  {m}"),
        design_limit=design_limit,
        max_retries=None if max_retries < 0 else max_retries,
        time_budget_min=time_budget,
    )
    typer.echo(render(res))
    if json_out:
        json_out.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    if res["defects"]["detection_percentage"] < min_detection:
        raise typer.Exit(1)


@app.command("rag-eval")
def rag_eval(
    golden: Path = Path("tests/golden/rag_queries.yaml"),
    file: Path = Path("samples/banking_requirements_v1.pdf"),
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
