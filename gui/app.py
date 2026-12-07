"""AI QA Toolkit GUI.   Start:  streamlit run gui/app.py

Pages follow the process: Upload → (Change report) → Gate 1 → Gate 2 → Sign off, plus Search,
Knowledge base, Run monitor and Tool benchmark. Every human decision is stored in the run's audit trail.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pandas as pd
import streamlit as st

from aiqa import decisions as D
from aiqa.config import load_settings
from aiqa.rag.ingest import FOLDER_COLLECTION
from aiqa.state import RunState
from aiqa.workspace import Workspace

st.set_page_config(page_title="AI QA Toolkit", layout="wide")

WAIT_LABEL = {
    "confirm_upload": "Upload: confirm the extracted stories",
    "approve_changes": "Change report: approve the impact analysis",
    "gate1_review": "Gate 1: decide on the stories that failed review",
    "gate2_review": "Gate 2: keep, edit or reject the test cases",
    "sign_off": "Sign off: approve the completion report",
    "finish": "Finished",
}


@st.cache_resource
def workspace() -> Workspace:
    return Workspace(load_settings())


W = workspace()
S = W.settings


def current() -> RunState | None:
    rid = st.session_state.get("run_id")
    if not rid:
        return None
    try:
        return W.load(rid)
    except FileNotFoundError:
        return None


def advance(state: RunState) -> None:
    with st.spinner("Agents are working…"):
        st.session_state["wait"] = W.run(state)
    st.rerun()


def wait_point(state: RunState) -> str:
    from aiqa.agents.orchestrator import allowed_steps

    return allowed_steps(state, S.gates.max_retries)[0]


# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.title("AI QA Toolkit")
    st.caption(
        f"LLM: {S.llm.provider} · {S.llm.model if S.llm.provider != 'mock' else 'rule-based mock'}  \n"
        f"Embeddings: {S.embedding.provider} · Qdrant: {S.qdrant.mode}"
    )
    runs = RunState.list_runs(W.data)
    if runs:
        labels = {
            r["run_id"]: f"{r['run_id']} · v{r['version']} · {r['source']}{' ✓' if r['signed_off'] else ''}"
            for r in runs
        }
        ids = list(labels)
        cur = st.session_state.get("run_id")
        sel = st.selectbox("Run", ids, index=ids.index(cur) if cur in ids else 0, format_func=labels.get)
        st.session_state["run_id"] = sel
    page = st.radio(
        "Page",
        [
            "Upload",
            "Search",
            "Knowledge base",
            "Run monitor",
            "Change report",
            "Gate 1 review",
            "Gate 2 review",
            "Tool benchmark",
            "Sign off",
        ],
        key="page",
    )
    state = current()
    if state:
        wp = wait_point(state)
        st.info(f"Next: {WAIT_LABEL.get(wp, wp)}")

state = current()


# ------------------------------------------------------------------ pages
def page_upload() -> None:
    st.header("Upload requirements")
    st.write(
        "Upload a requirements PDF (free text, English or German) or an Excel sheet. "
        "The stories are extracted and shown next to their source so you can check them before anything runs."
    )
    prev = W.latest_signed_run()
    f = st.file_uploader("Requirements file", type=["pdf", "xlsx"])
    as_version = (
        st.checkbox(
            f"Import as new version of run {prev.run_id} (v{prev.version}) and run impact analysis",
            value=False,
            disabled=prev is None,
        )
        if prev
        else False
    )
    if f and st.button("Extract stories", type="primary"):
        up = W.data / "uploads"
        up.mkdir(parents=True, exist_ok=True)
        path = up / f.name
        path.write_bytes(f.getvalue())
        with st.spinner("Reading the document…"):
            s = W.import_file(path, previous=prev if as_version else None)
        st.session_state["run_id"] = s.run_id
        st.rerun()
    s = current()
    if not s or s.confirmed:
        if s:
            st.success(f"Run {s.run_id}: stories confirmed. Continue on the page shown in the sidebar.")
        return
    st.subheader(f"{len(s.requirements)} stories extracted from {s.source_file}")
    if s.usage.get("excel_mapping"):
        st.write("Column mapping:", s.usage["excel_mapping"])
    for r in s.requirements:
        if r.status == "excluded":
            continue
        with st.expander(
            f"{r.id} · {r.title}  ({r.lang}, pages {r.source.pages or r.source.row}) — {r.status}"
        ):
            c1, c2 = st.columns(2)
            c1.markdown(
                f"**As a** {r.role or '—'}  \n**I want** {r.goal or '—'}  \n**so that** {r.benefit or '—'}"
            )
            c1.markdown("**Acceptance criteria**\n" + "\n".join(f"- {c}" for c in r.acceptance_criteria))
            if r.business_rules:
                c1.markdown("**Business rules**\n" + "\n".join(f"- {c}" for c in r.business_rules))
            c2.caption("Source text")
            c2.write(r.source.text or "—")
            c2.caption("; ".join(r.adapter_notes))
            crit = st.text_area(
                "Edit acceptance criteria (one per line)", "\n".join(r.acceptance_criteria), key=f"ac_{r.id}"
            )
            b1, b2 = st.columns(2)
            if b1.button("Save criteria", key=f"save_{r.id}"):
                r.acceptance_criteria = [x.strip() for x in crit.splitlines() if x.strip()]
                r.status = "complete" if r.goal and r.acceptance_criteria else r.status
                s.decide("upload", r.id, "edited", "criteria corrected")
                s.save(W.data)
                st.rerun()
            reason = b2.text_input("Reason to exclude", key=f"exr_{r.id}")
            if b2.button("Exclude story", key=f"ex_{r.id}", disabled=not reason):
                D.exclude_story(s, r.id, reason)
                s.save(W.data)
                st.rerun()
    if st.button("Confirm stories and start", type="primary"):
        W.confirm(s)
        advance(s)


def highlight(text: str, query: str) -> str:
    for w in sorted({w for w in re.findall(r"\w{3,}", query)}, key=len, reverse=True):
        text = re.sub(rf"({re.escape(w)})", r"**\1**", text, flags=re.I)
    return text


def page_search() -> None:
    st.header("Search stories")
    c1, c2, c3 = st.columns([4, 1, 1])
    q = c1.text_input("Keyword or question (English or German)", placeholder="e.g. Kontosperre, daily limit")
    lang = c2.selectbox("Language", ["any", "en", "de"])
    coll = c3.selectbox("Search in", ["requirements", "domain_docs", "test_history", "tool_knowledge"])
    old = st.checkbox("Include older versions", value=False)
    if q:
        hits = W.search(q, k=15, lang=None if lang == "any" else lang, current_only=not old, collection=coll)
        if not hits:
            st.warning("No results. Is the knowledge base indexed? (page Knowledge base)")
        for h in hits:
            if coll == "requirements":
                st.markdown(
                    f"**{h.get('story_id')} · {h.get('title')}** · v{h.get('version')} · pages {h.get('pages')} · "
                    f"{h.get('lang')} · score {h['score']:.3f}"
                )
            else:
                st.markdown(
                    f"**{h.get('source')}** · {h.get('section') or h.get('row', '')} · score {h['score']:.3f}"
                )
            st.markdown(highlight(h["text"][:600], q))
            st.divider()


def page_knowledge() -> None:
    st.header("Knowledge base")
    st.write(
        "Files in knowledge/samples are part of the repository. Your own files go to knowledge/private, "
        "which is excluded from Git."
    )
    stats = W.store.stats()
    st.dataframe(pd.DataFrame([{"collection": k, "chunks": v} for k, v in stats.items()]), hide_index=True)
    folder = st.selectbox("Type of document", list(FOLDER_COLLECTION))
    files = st.file_uploader(
        "Add documents", type=["pdf", "md", "txt", "docx", "csv", "xlsx", "json"], accept_multiple_files=True
    )
    if files and st.button("Save to knowledge/private"):
        d = Path(S.paths.knowledge) / "private" / folder
        d.mkdir(parents=True, exist_ok=True)
        for f in files:
            (d / f.name).write_bytes(f.getvalue())
        st.success(f"Saved {len(files)} file(s). Click Re-index.")
    if st.button("Re-index changed files", type="primary"):
        with st.spinner("Indexing…"):
            st.json(W.ingest())
    rows = [
        {"file": str(p.relative_to(S.paths.knowledge)), "kB": round(p.stat().st_size / 1024, 1)}
        for p in sorted(Path(S.paths.knowledge).glob("*/*/*"))
        if p.is_file() and p.name != ".gitkeep"
    ]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def page_monitor() -> None:
    st.header("Run monitor")
    s = current()
    if not s:
        st.info("No run yet. Start on the Upload page.")
        return
    st.write(f"Run **{s.run_id}** · {s.source_file} v{s.version} · next: **{WAIT_LABEL.get(wait_point(s))}**")
    c = st.columns(5)
    c[0].metric("Stories", len(s.active_reqs()))
    c[1].metric("Reviewed", len(s.reviews))
    c[2].metric("Approved", len(s.approved_ids))
    c[3].metric("Test cases", len([x for x in s.cases if x.status not in ("rejected", "obsolete")]))
    c[4].metric("LLM tokens", s.usage.get("tokens", 0))
    log = pd.DataFrame([x.model_dump() for x in s.log])
    if not log.empty:
        st.dataframe(
            log[["time", "agent", "action", "summary", "ms", "tokens"]].iloc[::-1],
            hide_index=True,
            width="stretch",
        )
    if s.decisions:
        st.subheader("Decisions")
        st.dataframe(pd.DataFrame([d.model_dump() for d in s.decisions]), hide_index=True, width="stretch")


def page_changes() -> None:
    st.header("Change report")
    s = current()
    if not s or not s.change_report:
        st.info("Shown when a requirements file is imported as a new version.")
        return
    r = s.change_report
    st.write(f"Version {r['from_version']} → {r['to_version']}")
    c = st.columns(5)
    for i, k in enumerate(["added", "changed", "editorial", "unchanged", "deleted"]):
        c[i].metric(k.capitalize(), len(r[k]))
    for x in r["changed"]:
        st.markdown(f"**Changed {x['id']}** · {x['reason']}")
    for x in r["editorial"]:
        st.markdown(f"Editorial {x['id']} · {x['reason']}")
    st.write("Suspect test cases:", ", ".join(r["suspect_cases"]) or "none")
    st.write("Obsolete test cases:", ", ".join(r["obsolete_cases"]) or "none")
    if s.change_approved:
        st.success("Approved.")
        return
    overrides = {}
    for x in r["changed"]:
        reason = st.text_input(
            f"{x['id']}: reason to treat as editorial (keeps its tests valid)", key=f"ed_{x['id']}"
        )
        if reason:
            overrides[x["id"]] = reason
    if st.button("Approve impact analysis", type="primary"):
        D.approve_changes(s, editorial_overrides=overrides)
        s.save(W.data)
        advance(s)


def page_gate1() -> None:
    st.header("Gate 1 review")
    s = current()
    if not s or not s.gate1:
        st.info("Gate 1 runs after the review agent.")
        return
    st.write(f"Threshold: testability score ≥ {S.gates.gate1_min_score}, no critical finding.")
    rows = [
        {
            "story": rid,
            "title": s.req(rid).title,
            "score": d["score"],
            "passed": rid in s.gate1.passed_ids,
            "override": rid in s.overrides,
        }
        for rid, d in s.gate1.details["stories"].items()
    ]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    open_ids = [
        rid for rid in s.gate1.failed_ids if rid not in s.approved_ids and s.req(rid).status != "excluded"
    ]
    for rid in open_ids:
        r, rv, rw = s.req(rid), s.reviews[rid], s.rewrites.get(rid)
        with st.expander(f"{rid} · {r.title} · score {rv.score}", expanded=True):
            for f in rv.findings:
                st.markdown(f"- **{f.severity.value}** {f.type}: {f.text} _{f.evidence}_ (−{f.penalty})")
            proposal = "\n".join(rw.proposed_criteria) if rw else ""
            if rw and rw.questions:
                st.markdown("**Questions for the author**\n" + "\n".join(f"- {q}" for q in rw.questions))
            text = st.text_area("Proposed criteria (edit, then save)", proposal, key=f"rw_{rid}", height=120)
            c = st.columns(4)
            if c[0].button("Accept proposal", key=f"acc_{rid}"):
                D.gate1_action(s, rid, "accept_rewrite")
                s.save(W.data)
                advance(s)
            if c[1].button("Save my edit", key=f"edit_{rid}"):
                D.gate1_action(s, rid, "edit", criteria=[x for x in text.splitlines() if x.strip()])
                s.save(W.data)
                advance(s)
            reason = c[2].text_input("Override reason", key=f"ovr_{rid}")
            if c[2].button("Override gate", key=f"ov_{rid}", disabled=not reason):
                D.gate1_action(s, rid, "override", reason)
                s.save(W.data)
                st.rerun()
            if c[3].button("Exclude", key=f"exc_{rid}"):
                D.gate1_action(s, rid, "exclude", "excluded at Gate 1")
                s.save(W.data)
                st.rerun()
    if not s.gate1_decided and st.button("Finish Gate 1 and design tests", type="primary"):
        D.gate1_done(s)
        s.save(W.data)
        advance(s)


def page_gate2() -> None:
    st.header("Gate 2 review")
    s = current()
    if not s or not s.gate2:
        st.info("Gate 2 runs after test design and the quality judge.")
        return
    st.write(
        f"Threshold: each approved story has tests and an average judge score ≥ {S.gates.gate2_min_judge}."
    )
    st.dataframe(
        pd.DataFrame([{"story": k, **v} for k, v in s.gate2.details["stories"].items()]), hide_index=True
    )
    cases = [c for c in s.cases if c.status in ("proposed", "kept", "edited")]
    df = pd.DataFrame(
        [
            {
                "decision": "keep" if (c.judge_score or 0) >= S.gates.gate2_min_judge else "reject",
                "id": c.id,
                "story": c.req_id,
                "technique": c.technique,
                "title": c.title,
                "expected_result": c.expected_result,
                "judge": c.judge_score,
                "notes": "; ".join(c.judge_notes),
                "why": c.rationale,
            }
            for c in cases
        ]
    )
    if df.empty:
        st.warning("No test cases.")
        return
    edited = st.data_editor(
        df,
        hide_index=True,
        width="stretch",
        disabled=["id", "story", "technique", "judge", "notes", "why"],
        column_config={"decision": st.column_config.SelectboxColumn(options=["keep", "edit", "reject"])},
        key="g2editor",
    )
    rid = st.selectbox("Request a new design round for story", [""] + s.approved_ids)
    if rid and st.button("New round"):
        D.request_new_round(s, rid)
        s.save(W.data)
        advance(s)
    if not s.gate2_decided and st.button("Apply decisions and finish Gate 2", type="primary"):
        orig = df.set_index("id")
        for _, row in edited.iterrows():
            changed = (
                row["title"] != orig.loc[row["id"], "title"]
                or row["expected_result"] != orig.loc[row["id"], "expected_result"]
            )
            action = "edit" if changed and row["decision"] != "reject" else row["decision"]
            D.gate2_action(
                s, row["id"], action, {"title": row["title"], "expected_result": row["expected_result"]}
            )
        D.gate2_done(s, S.gates.gate2_min_judge)
        s.save(W.data)
        advance(s)


def page_bench() -> None:
    from aiqa.bench.groups import GROUPS

    st.header("Tool benchmark")
    st.write(
        "Weights: "
        + ", ".join(f"{k} {v:.0%}" for k, v in S.benchmark.weights.items())
        + ". Speed, cost and quality are measured; documentation only explains the result."
    )
    group = st.selectbox("Tool group", list(GROUPS), format_func=lambda g: f"{g} · {GROUPS[g]['task']}")
    where = st.radio(
        "Run on", ["GitHub Actions (recommended for 4 GB PCs)", "This computer"], horizontal=True
    )
    if where.startswith("GitHub"):
        repo = st.text_input("Repository (owner/name)", os.environ.get("GITHUB_REPOSITORY", ""))
        token = st.text_input(
            "Fine-grained token (Actions: read and write)",
            type="password",
            help="Kept only for this session; never saved.",
        )
        if st.button("Start benchmark workflow", disabled=not (repo and token)):
            import httpx

            r = httpx.post(
                f"https://api.github.com/repos/{repo}/actions/workflows/benchmark.yml/dispatches",
                headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
                json={"ref": "main", "inputs": {"group": group}},
                timeout=30,
            )
            st.success(
                "Started. Download the 'benchmark-results' artifact when it finishes and load it below."
            ) if r.status_code == 204 else st.error(f"GitHub answered {r.status_code}: {r.text[:200]}")
        up = st.file_uploader("Load results (benchmark JSON from the workflow artifact)", type=["json"])
        if up:
            st.session_state["bench"] = json.loads(up.getvalue())
    else:
        exp = st.checkbox("Include experimental candidates")
        if st.button("Run benchmark here", type="primary"):
            with st.spinner("Running every candidate 3 times…"):
                st.session_state["bench"] = W.benchmark(group, exp)
    saved = (
        sorted((W.data / "benchmarks").glob(f"{group}_*.json")) if (W.data / "benchmarks").exists() else []
    )
    if (
        saved
        and "bench" not in st.session_state
        and st.button(f"Show latest saved result ({saved[-1].name})")
    ):
        st.session_state["bench"] = json.loads(saved[-1].read_text())
    res = st.session_state.get("bench")
    if res and res.get("ranking") is not None and res.get("comparison", True) is False:
        st.warning(res.get("explanation", "No comparison possible."))
        if res.get("measured"):
            st.dataframe(
                pd.DataFrame(
                    [
                        {"tool": m["tool"], **{k: v for k, v in m["raw"].items() if k != "quality_detail"}}
                        for m in res["measured"]
                    ]
                ),
                hide_index=True,
            )
        for x in res.get("skipped", []):
            st.caption(f"Skipped {x['tool']}: {x['reason']}")
    elif res and res.get("ranking") is not None:
        st.subheader(f"Recommendation: {res.get('recommendation')}")
        df = pd.DataFrame([{"tool": x["tool"], "total": x["total"], **x["scores"]} for x in res["ranking"]])
        if not df.empty:
            st.bar_chart(df.set_index("tool")[["total"]])
            st.dataframe(df, hide_index=True)
        st.write(res.get("explanation", ""))
        for t, n in res.get("doc_notes", {}).items():
            st.caption(f"{t}: {n}")
        for x in res.get("skipped", []):
            st.caption(f"Skipped {x['tool']}: {x['reason']}")
        s = current()
        if s and st.button("Attach to current run (appears in the report)"):
            s.tool_ranking = res
            s.save(W.data)
            st.success("Attached.")


def page_signoff() -> None:
    st.header("Sign off")
    s = current()
    if not s or not s.report:
        st.info("The report is built after Gate 2.")
        return
    r = s.report
    m = r["metrics"]
    st.caption(f"Status: {r['status']} · run {s.run_id}")
    c = st.columns(5)
    c[0].metric("Ready for test execution", "Yes" if m["ready"] else "No")
    c[1].metric("Stories approved", f"{m['approved']} / {m['stories']}")
    c[2].metric("Test cases kept", m["cases_kept"])
    c[3].metric("Coverage", f"{m['coverage']:.0%}")
    c[4].metric("Judge average", m["judge_avg"])
    summary = st.text_area("Summary (AI-generated, edit if needed)", r["summary"]["text"], height=120)
    st.markdown("**Risks**\n" + "\n".join(f"- {x}" for x in r["risks"]))
    st.dataframe(pd.DataFrame(r["traceability"]), hide_index=True, width="stretch")
    files = W.export(s)
    cols = st.columns(len(files))
    for col, (kind, path) in zip(cols, files.items(), strict=True):
        col.download_button(f"Download {path.name}", path.read_bytes(), file_name=path.name, key=f"dl_{kind}")
    if s.signed_off:
        st.success("Signed off.")
        return
    reason = st.text_input("Comment / reason")
    b = st.columns(3)
    if b[0].button("Approve", type="primary"):
        D.sign_off(s, True, reason, summary=summary if summary != r["summary"]["text"] else None)
        s.save(W.data)
        W.export(s)
        st.rerun()
    if b[1].button("Send back to Gate 2", disabled=not reason):
        D.sign_off(s, False, reason, send_back="gate2")
        s.save(W.data)
        advance(s)
    if b[2].button("Send back to Gate 1", disabled=not reason):
        D.sign_off(s, False, reason, send_back="gate1")
        s.save(W.data)
        advance(s)


{
    "Upload": page_upload,
    "Search": page_search,
    "Knowledge base": page_knowledge,
    "Run monitor": page_monitor,
    "Change report": page_changes,
    "Gate 1 review": page_gate1,
    "Gate 2 review": page_gate2,
    "Tool benchmark": page_bench,
    "Sign off": page_signoff,
}[page]()
