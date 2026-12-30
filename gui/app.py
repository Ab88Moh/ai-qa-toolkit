"""AI QA Toolkit GUI.   Start:  streamlit run gui/app.py      Demo mode:  AIQA_DEMO=1 streamlit run gui/app.py

Pages follow the process: Upload → (Change report) → Gate 1 → Test conditions → Gate 2 → Sign off, plus Search,
Knowledge base, Run monitor and Tool benchmark. Every human decision is stored in the run's audit trail.

Demo mode (for a public portfolio link): rule-based mock and offline embedder (no model, no download, no keys),
one isolated temporary workspace per browser session, sample documents with one click, no secrets and no writes
outside the session's temporary folder.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:  # hosted without 'pip install -e .' (e.g. Streamlit Community Cloud)
    sys.path.insert(0, str(ROOT / "src"))

from aiqa import decisions as D  # noqa: E402
from aiqa import gates  # noqa: E402
from aiqa.config import load_settings  # noqa: E402
from aiqa.rag.ingest import FOLDER_COLLECTION  # noqa: E402
from aiqa.state import RunState  # noqa: E402
from aiqa.workspace import Workspace  # noqa: E402

DEMO = os.environ.get("AIQA_DEMO", "").strip().lower() in ("1", "true", "yes")
REPO_URL = os.environ.get("AIQA_REPO_URL", "").strip()
DEMO_MAX_MB, DEMO_MAX_STORIES = 10, 40
SAMPLES = {
    "Banking development sample, version 1 (32 stories, English and German)": "banking_requirements_v1.pdf",
    "Banking development sample, version 2 (for 'Import as new version')": "banking_requirements_v2.pdf",
    "Banking development sample as Excel, version 1": "banking_requirements_v1.xlsx",
    "Banking development sample as Excel, version 2": "banking_requirements_v2.xlsx",
    "Banking unseen sample (24 stories)": "banking_unseen_requirements_v1.pdf",
    "Banking unseen sample as Excel": "banking_unseen_requirements_v1.xlsx",
}

st.set_page_config(page_title="AI QA Toolkit" + (" · Demo" if DEMO else ""), layout="wide")
if DEMO:
    st.warning(
        "**Demo mode.** A rule-based mock replaces the AI model, so reviews and test cases are simplified; the "
        "process, the gates, the code checks and the report are the real ones. Your uploads and runs exist only in "
        "this browser session and disappear when it ends. Please do not upload confidential documents."
    )

WAIT_LABEL = {
    "confirm_upload": "Upload: confirm the extracted stories",
    "approve_changes": "Change report: approve the impact analysis",
    "gate1_review": "Gate 1: decide on the stories that failed review",
    "conditions_review": "Test conditions: approve, edit, merge or remove the conditions",
    "gate2_review": "Gate 2: keep, edit or reject the test cases",
    "sign_off": "Sign off: approve the completion report",
    "finish": "Finished",
}


@st.cache_resource
def workspace() -> Workspace:
    return Workspace(load_settings())


def demo_workspace() -> Workspace:
    """One isolated workspace per browser session: temporary folder, in-memory index, mock model."""
    if "demo_ws" not in st.session_state:
        s = load_settings(ROOT / "aiqa.yaml")
        s.llm.provider, s.embedding.provider, s.qdrant.mode, s.qdrant.path = (
            "mock",
            "hash",
            "local",
            ":memory:",
        )
        s.paths.data = tempfile.mkdtemp(prefix="aiqa-demo-")
        s.paths.reports = str(Path(s.paths.data) / "reports")
        s.paths.knowledge = str(ROOT / "knowledge")
        w = Workspace(s)
        with st.spinner("Preparing your demo workspace (indexing the sample knowledge base)…"):
            w.ingest()
        st.session_state["demo_ws"] = w
    return st.session_state["demo_ws"]


W = demo_workspace() if DEMO else workspace()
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
    if DEMO:
        with st.expander("Demo guide (2 minutes)", expanded=True):
            st.markdown(
                "1. **Upload**: choose *Banking development sample, version 1* → *Load sample* → *Confirm stories and start*\n"
                "2. **Gate 1 review**: stories with planted defects failed, each with the reason; edit one, "
                "override one with a reason\n"
                "3. **Test conditions**: what to test, per story; add one the AI missed, edit, merge or remove → "
                "*Approve and design*\n"
                "4. **Gate 2 review**: test cases grouped by condition; keep, edit or reject, add one the AI missed → "
                "*Apply decisions*\n"
                "5. **Sign off**: metrics, story → condition → case traceability, download `report.html`\n"
                "6. **Upload** *Banking development sample, version 2* with *Import as new version* → **Change report**\n"
                "7. **Search**: try `Tageslimit` or `Überweisung`"
            )
            if REPO_URL:
                st.markdown(f"[Source code on GitHub]({REPO_URL})")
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
            "Test conditions",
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
if st.session_state.get("flash"):  # a confirmation that must survive the rerun after a decision
    st.success(st.session_state.pop("flash"))


# ------------------------------------------------------------------ pages
def page_upload() -> None:
    st.header("Upload requirements")
    st.write(
        "Upload a requirements PDF (free text, English or German) or an Excel sheet. "
        "The stories are extracted and shown next to their source so you can check them before anything runs."
    )
    prev = W.latest_signed_run()
    c1, c2 = st.columns([3, 1])
    sample = c1.selectbox("Use a sample document", ["—", *SAMPLES], key="sample_choice")
    f = st.file_uploader("…or upload your own requirements file", type=["pdf", "xlsx"])
    if DEMO:
        st.caption(f"In the demo, files up to {DEMO_MAX_MB} MB and {DEMO_MAX_STORIES} stories are accepted.")
    as_version = (
        st.checkbox(
            f"Import as new version of run {prev.run_id} (v{prev.version}) and run impact analysis",
            value=False,
            disabled=prev is None,
        )
        if prev
        else False
    )
    path = None
    if sample != "—" and c2.button("Load sample", key="load_sample", type="primary"):
        path = ROOT / "samples" / SAMPLES[sample]
    if f and st.button("Extract stories", type="primary"):
        if DEMO and f.size > DEMO_MAX_MB * 1024 * 1024:
            st.error(f"The demo accepts files up to {DEMO_MAX_MB} MB.")
            return
        up = W.data / "uploads"
        up.mkdir(parents=True, exist_ok=True)
        path = up / f.name
        path.write_bytes(f.getvalue())
    if path is not None:
        with st.spinner("Reading the document…"):
            s = W.import_file(
                path, previous=prev if as_version else None, max_stories=DEMO_MAX_STORIES if DEMO else None
            )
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
            f"{r.id} · {r.title}  ({r.lang}, "
            + (f"row {r.source.row}" if r.source.row else f"pages {r.source.pages}")
            + f") — {r.status}"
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
    c1, c2, c3, c4 = st.columns([4, 1, 1, 1])
    q = c1.text_input("Keyword or question (English or German)", placeholder="e.g. Kontosperre, daily limit")
    lang = c2.selectbox("Language", ["any", "en", "de"])
    coll = c3.selectbox("Search in", ["requirements", "domain_docs", "test_history", "tool_knowledge"])
    order = c4.selectbox("Sort by", ["relevance", "ID"], help="ID: story ID or source file")
    old = st.checkbox("Include older versions", value=False)
    meaning = S.embedding.provider != "hash"
    st.caption(
        "Shown: results that contain a search word (keyword match, English or German word stems), or whose "
        f"meaning similarity is at least {S.rag.search_min_similarity:.0%}."
        if meaning
        else "This mode uses the offline embedder, which compares spelling, not meaning: only keyword matches "
        "are shown. Search by meaning and across languages (e.g. Kontosperre → Account lockout) needs the real "
        "embedding model."
    )
    if not q:
        return
    if not W.store.stats().get(coll):
        st.info(
            "No stories indexed yet: confirm a run on the Upload page (stories are indexed with *Confirm stories "
            "and start*)."
            if coll == "requirements"
            else "This collection is empty: index the knowledge base (page Knowledge base)."
        )
        return
    hits = W.search_matches(q, lang=None if lang == "any" else lang, current_only=not old, collection=coll)
    if not hits:
        st.info(
            "No matching results."
            + ("" if meaning else " Try a word that occurs in the text, e.g. Tageslimit or password.")
        )
        return
    if order == "ID":
        key = (
            (lambda h: _id_key(str(h.get("story_id"))))
            if coll == "requirements"
            else (lambda h: (str(h.get("source")), str(h.get("section") or h.get("row", ""))))
        )
        hits = sorted(hits, key=key)
    elif meaning:
        hits = sorted(hits, key=lambda h: h["relevance"] or 0, reverse=True)
    st.write(f"{len(hits)} matching result(s)")
    for h in hits:
        how = h["match"] + (f" ({', '.join(h['terms'])})" if h["terms"] else "")
        rel = f" · relevance {h['relevance']:.0%}" if h["relevance"] is not None else ""
        if coll == "requirements":
            st.markdown(
                f"**{h.get('story_id')} · {h.get('title')}** · v{h.get('version')} · pages {h.get('pages')} · "
                f"{h.get('lang')} · {how}{rel}"
            )
        else:
            st.markdown(f"**{h.get('source')}** · {h.get('section') or h.get('row', '')} · {how}{rel}")
        st.markdown(highlight(h["text"][:600], q))
        st.divider()


def _id_key(rid: str) -> tuple:
    """REQ-002 before REQ-010 before US-130: prefix, then number."""
    m = re.match(r"([A-Za-z]+)-?(\d+)", rid)
    return (m.group(1), int(m.group(2))) if m else (rid, 0)


def page_knowledge() -> None:
    st.header("Knowledge base")
    st.write(
        "What the RAG knows: each collection is searched by the agents (domain documents for the review and test "
        "design, past tests and defects for priorities and examples, tool notes for the tool ranking)."
        + (
            ""
            if DEMO
            else " Files in knowledge/samples are part of the repository. Your own files go to "
            "knowledge/private, which is excluded from Git."
        )
    )
    stats = W.store.stats()
    st.dataframe(pd.DataFrame([{"collection": k, "chunks": v} for k, v in stats.items()]), hide_index=True)
    if DEMO:
        st.info(
            "In the demo the knowledge base is read-only: it contains the sample policies, past tests, defects "
            "and tool notes shown below."
        )
    folder = None if DEMO else st.selectbox("Type of document", list(FOLDER_COLLECTION))
    files = (
        None
        if DEMO
        else st.file_uploader(
            "Add documents",
            type=["pdf", "md", "txt", "docx", "csv", "xlsx", "json"],
            accept_multiple_files=True,
        )
    )
    if files and st.button("Save to knowledge/private"):
        d = Path(S.paths.knowledge) / "private" / folder
        d.mkdir(parents=True, exist_ok=True)
        for f in files:
            (d / f.name).write_bytes(f.getvalue())
        st.success(f"Saved {len(files)} file(s). Click Re-index.")
    if not DEMO and st.button("Re-index changed files", type="primary"):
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
    c = st.columns(6)
    c[0].metric("Stories", len(s.active_reqs()))
    c[1].metric("Reviewed", len(s.reviews))
    c[2].metric("Approved", len(s.approved_ids))
    c[3].metric("Test conditions", len(s.live_conditions()))
    c[4].metric("Test cases", len([x for x in s.cases if x.status not in ("rejected", "obsolete")]))
    c[5].metric("LLM tokens", s.usage.get("tokens", 0))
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
    titles = {q.id: q.title for q in s.requirements}
    name = lambda rid: f"{rid} {titles[rid]}" if rid in titles else rid  # noqa: E731
    for x in r["changed"]:
        st.markdown(f"**Changed {name(x['id'])}** · {x['reason']}")
    for x in r["editorial"]:
        st.markdown(f"Editorial {name(x['id'])} · {x['reason']}")
    added = [x["id"] if isinstance(x, dict) else x for x in r["added"]]
    if added:
        st.markdown("Added: " + ", ".join(name(x) for x in added))
    if r["deleted"]:
        st.markdown("Deleted (IDs of the previous version): " + ", ".join(r["deleted"]))
    st.write("Suspect test cases:", ", ".join(r["suspect_cases"]) or "none")
    st.write("Obsolete test cases:", ", ".join(r["obsolete_cases"]) or "none")
    st.write("Suspect test conditions:", ", ".join(r.get("suspect_conditions", [])) or "none")
    st.write("Obsolete test conditions:", ", ".join(r.get("obsolete_conditions", [])) or "none")
    if s.change_approved:
        st.success("Approved.")
        return
    overrides = {}
    for x in r["changed"]:
        reason = st.text_input(
            f"{name(x['id'])}: reason to treat as editorial (keeps its tests valid)", key=f"ed_{x['id']}"
        )
        if reason:
            overrides[x["id"]] = reason
    if st.button("Approve impact analysis", type="primary"):
        D.approve_changes(s, editorial_overrides=overrides)
        s.save(W.data)
        advance(s)


def gate1_reason(d: dict, threshold: int, short: bool = False) -> str:
    """Why a story did not pass Gate 1, in the order the gate checks it (short: for the table)."""
    out = []
    if d.get("status") and d["status"] != "complete":
        out.append(d["status"] if short else f"story is {d['status']} (goal or acceptance criteria missing)")
    if d.get("critical"):
        out.append("critical finding")
    if d.get("blocking_rule_findings"):
        out.append(
            "rule finding"
            if short
            else "blocked by a rule finding: " + "; ".join(d["blocking_rule_findings"])
        )
    if d.get("score", 100) < threshold:
        out.append(f"score < {threshold}" if short else f"score {d['score']} below {threshold}")
    return " · ".join(out) or "—"


def page_gate1() -> None:
    st.header("Gate 1 review")
    s = current()
    if not s or not s.gate1:
        st.info("Gate 1 runs after the review agent.")
        return
    st.write(
        f"Threshold: testability score ≥ {S.gates.gate1_min_score}, no critical finding, and no major finding of a "
        "code rule (a conflict with a domain document, a vague word in an acceptance criterion): such a finding "
        "stops the story even with a high score."
    )
    rows = [
        {
            "story": rid,
            "title": s.req(rid).title,
            "score": d["score"],
            "passed": rid in s.gate1.passed_ids,
            "why not passed": gate1_reason(d, S.gates.gate1_min_score, short=True)
            if rid in s.gate1.failed_ids
            else "",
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
            why = gate1_reason(s.gate1.details["stories"].get(rid, {}), S.gates.gate1_min_score)
            st.markdown(f"**Not passed:** {why}")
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
    if not s.gate1_decided and st.button("Finish Gate 1 and analyse", type="primary"):
        D.gate1_done(s)
        s.save(W.data)
        advance(s)


def page_conditions() -> None:
    st.header("Test conditions (test analysis)")
    s = current()
    if not s or not s.conditions:
        st.info("The test analysis agent derives test conditions after Gate 1.")
        return
    st.write(
        "A test condition says **what** to test (ISTQB test analysis); the test cases designed next say **how**. "
        "One condition can belong to several stories. Priority is risk-based: the story's priority, raised when "
        "past defects hit the same behaviour."
    )
    live = s.live_conditions()
    c = st.columns(4)
    c[0].metric("Conditions", len(live))
    c[1].metric("High priority", sum(k.priority == "high" for k in live))
    c[2].metric("Shared by several stories", sum(len(k.req_ids) > 1 for k in live))
    c[3].metric("Stories covered", f"{len({r for k in live for r in k.req_ids})} / {len(s.approved_ids)}")
    suspect = [k for k in s.conditions if k.status == "suspect"]
    if suspect:
        st.warning(
            "Suspect after a story change (replaced by the new analysis): "
            + ", ".join(f"{k.id} {k.title}" for k in suspect)
        )
    if not s.conditions_approved:
        with (
            st.expander("Add a test condition the analysis missed"),
            # Enter does not submit (a half-filled form would be sent); entries stay after an error and are
            # cleared after a successful add (a new form key)
            st.form(f"add_condition_{st.session_state.get('form_n', 0)}", enter_to_submit=False),
        ):
            t = st.text_input("Title (what to test)")
            ids = st.multiselect(
                "Stories",
                s.approved_ids,
                format_func=lambda x: f"{x} {s.req(x).title}",
                key="add_tco_stories",
            )
            c1, c2 = st.columns([1, 3])
            prio = c1.selectbox("Priority", ["high", "medium", "low"], index=1)
            desc = c2.text_input("Description (optional)")
            why = st.text_input("Reason (recorded in the audit trail)")
            if st.form_submit_button("Add test condition"):
                try:
                    cid = D.add_condition(s, t, ids, prio, desc, why)
                except D.DecisionError as e:
                    st.error(str(e))
                else:
                    s.save(W.data)
                    st.session_state["flash"] = f"{cid} added; test design will create test cases for it."
                    st.session_state["form_n"] = st.session_state.get("form_n", 0) + 1
                    st.rerun()
    df = pd.DataFrame(
        [
            {
                "decision": "approve" if k.status in ("proposed", "approved") else "keep",
                "select": False,
                "id": k.id,
                "title": k.title,
                "stories": ", ".join(k.req_ids),
                "priority": k.priority,
                "description": k.description,
                "techniques": ", ".join(k.technique_hints),
                "reason": k.reason,
                "notes": "; ".join(k.notes),
                "status": k.status,
            }
            for k in live
        ]
    )
    if df.empty:
        st.warning("All conditions were removed.")
    decided = s.conditions_approved
    edited = st.data_editor(
        df,
        hide_index=True,
        width="stretch",
        disabled=decided or ["id", "reason", "notes", "status"],
        column_config={
            "decision": st.column_config.SelectboxColumn(options=["approve", "keep", "remove"]),
            "select": st.column_config.CheckboxColumn("merge", help="Select two or more, then click Merge"),
            "priority": st.column_config.SelectboxColumn(options=["high", "medium", "low"]),
        },
        key="tco_editor",
    )
    if decided:
        st.success("Approved. Test design used these conditions.")
        return
    reason = st.text_input("Reason (needed to remove or merge)")
    b = st.columns(2)
    sel = [r["id"] for _, r in edited.iterrows() if r["select"]]
    if b[0].button(f"Merge selected ({len(sel)})", disabled=len(sel) < 2 or not reason):
        D.merge_conditions(s, sel, reason)
        s.save(W.data)
        st.rerun()
    if b[1].button("Approve conditions and design tests", type="primary", key="approve_conditions"):
        orig = df.set_index("id")
        try:
            for _, row in edited.iterrows():
                o = orig.loc[row["id"]]
                fields = ("title", "description", "priority", "stories", "techniques")
                if row["decision"] == "remove":
                    D.conditions_action(
                        s, row["id"], "remove", reason=reason or "removed at conditions review"
                    )
                elif any(str(row[f] or "") != str(o[f] or "") for f in fields):
                    D.conditions_action(
                        s,
                        row["id"],
                        "edit",
                        {
                            "title": row["title"],
                            "description": row["description"],
                            "priority": row["priority"],
                            "req_ids": [x.strip() for x in str(row["stories"]).split(",") if x.strip()],
                            "technique_hints": [
                                x.strip() for x in str(row["techniques"]).split(",") if x.strip()
                            ],
                        },
                    )
                elif row["decision"] == "approve":
                    D.conditions_action(s, row["id"], "approve")
        except D.DecisionError as e:
            st.error(str(e))
            return
        D.conditions_done(s)
        s.save(W.data)
        advance(s)


def page_gate2() -> None:
    st.header("Gate 2 review")
    s = current()
    if not s or not s.gate2:
        st.info("Gate 2 runs after test design and the quality judge.")
        return
    st.write(
        f"Threshold: each approved story has tests, an average judge score ≥ {S.gates.gate2_min_judge}, and every "
        "test condition of the story is covered by at least one test case."
    )
    live = [c for c in s.cases if c.status in ("proposed", "kept", "edited")]
    m = st.columns(5)
    m[0].metric(
        "Test cases", len(live), help="Proposed, kept and edited test cases (rejected ones not counted)"
    )
    m[1].metric(
        "Positive / negative",
        f"{sum(c.test_type == 'positive' for c in live)} / {sum(c.test_type == 'negative' for c in live)}",
    )
    m[2].metric("Added by a person", sum(c.origin == "person" for c in live))
    m[3].metric("Rejected", sum(c.status == "rejected" for c in s.cases))
    m[4].metric("Stories passing Gate 2", f"{len(s.gate2.passed_ids)} / {len(s.approved_ids)}")
    st.dataframe(
        pd.DataFrame([{"story": k, **v} for k, v in s.gate2.details["stories"].items()]), hide_index=True
    )
    titles = {k.id: k.title for k in s.conditions}
    if not s.gate2_decided:
        with st.expander("Add a test case (experience-based, e.g. error guessing)"):
            rid_new = st.selectbox(
                "Story", s.approved_ids, format_func=lambda x: f"{x} {s.req(x).title}", key="add_tc_story"
            )
            with st.form(f"add_case_{st.session_state.get('form_n', 0)}", enter_to_submit=False):
                conds = st.multiselect(
                    "Test conditions",
                    [k.id for k in s.conditions_for(rid_new)] if rid_new else [],
                    format_func=lambda x: f"{x} {titles.get(x, '')[:60]}",
                )
                c1, c2 = st.columns([1, 3])
                typ = c1.selectbox("TC_Type", ["positive", "negative"])
                t = c2.text_input("Title")
                obj = st.text_input("Description (test objective)")
                pre = st.text_area("Precondition (one per line)", height=68)
                act = st.text_area("Action with test data (one step per line)", height=90)
                exp = st.text_area("Expected result", height=68)
                post = st.text_area("Postcondition (one per line)", height=68)
                why = st.text_input("Reason (recorded in the audit trail)")
                if st.form_submit_button("Add test case"):
                    try:
                        cid = D.add_case(s, rid_new, conds, t, exp, typ, obj, pre, act, post, why)
                    except D.DecisionError as e:
                        st.error(str(e))
                    else:
                        s.gate2 = gates.gate2(
                            [s.req(r) for r in s.approved_ids], s.cases, S.gates, s.live_conditions()
                        )
                        s.save(W.data)
                        st.session_state["flash"] = f"{cid} added and kept."
                        st.session_state["form_n"] = st.session_state.get("form_n", 0) + 1
                        st.rerun()
    cases = sorted(
        (c for c in s.cases if c.status in ("proposed", "kept", "edited")),
        key=lambda c: (c.condition_ids[:1] or ["~"], c.id),  # grouped by test condition
    )
    df = pd.DataFrame(
        [
            {
                "decision": "keep"
                if c.origin == "person" or (c.judge_score or 0) >= S.gates.gate2_min_judge
                else "reject",
                "id": c.id,
                "type": c.test_type,
                "condition": ", ".join(f"{x} {titles.get(x, '')[:40]}" for x in c.condition_ids),
                "story": c.req_id,
                "technique": c.technique + (" (added by a person)" if c.origin == "person" else ""),
                "title": c.title,
                "objective": c.objective,
                "precondition": "\n".join(c.preconditions),
                "action": "\n".join(f"{i + 1}. {st.action}" for i, st in enumerate(c.steps)),
                "expected_result": c.expected_result,
                "postcondition": "\n".join(c.postconditions),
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
        disabled=["id", "condition", "story", "technique", "judge", "notes", "why"],
        column_config={
            "decision": st.column_config.SelectboxColumn(options=["keep", "edit", "reject"]),
            "type": st.column_config.SelectboxColumn(options=["positive", "negative"]),
        },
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
            fields = (
                "title",
                "objective",
                "precondition",
                "action",
                "expected_result",
                "postcondition",
                "type",
            )
            o = orig.loc[row["id"]]
            changed = any(str(row[f] or "") != str(o[f] or "") for f in fields)
            action = "edit" if changed and row["decision"] != "reject" else row["decision"]
            D.gate2_action(
                s,
                row["id"],
                action,
                {
                    "title": row["title"],
                    "objective": row["objective"],
                    "preconditions": str(row["precondition"] or ""),
                    "expected_result": row["expected_result"],
                    "postconditions": str(row["postcondition"] or ""),
                    "test_type": row["type"],
                    **(
                        {"steps": str(row["action"] or "")}
                        if str(row["action"] or "") != str(o["action"] or "")
                        else {}
                    ),
                },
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
    options = ["This computer"] if DEMO else ["GitHub Actions (recommended for 4 GB PCs)", "This computer"]
    where = st.radio("Run on", options, horizontal=True)
    if DEMO:
        st.caption("Demo server: tools that are not installed here are listed as skipped, never estimated.")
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
    c = st.columns(6)
    c[0].metric(
        "Ready to execute",
        "Yes" if m["ready"] else "No",
        help="Ready for test execution: every active story passed Gate 1 (or was overridden), no story failed "
        "Gate 2, every approved story and test condition is covered, and the judge average reaches the threshold.",
    )
    c[1].metric("Stories approved", f"{m['approved']} / {m['stories']}")
    c[2].metric("Test conditions", m.get("conditions_total", 0))
    c[3].metric("Test cases kept", m["cases_kept"])
    c[4].metric("Conditions covered", f"{m.get('condition_coverage', 0):.0%}")
    c[5].metric("Judge average", m["judge_avg"])
    summary = st.text_area("Summary (AI-generated, edit if needed)", r["summary"]["text"], height=120)
    st.markdown("**Risks**\n" + "\n".join(f"- {x}" for x in r["risks"]))
    st.markdown("**Traceability: story → test condition → test case**")
    trace = [
        {
            "story": f"{t['req_id']} {t['title']}",
            "approved": "override" if t["override"] else ("yes" if t["approved"] else "no"),
            "test condition": f"{k['id']} {k['title']}" if k else "",
            "test cases": ", ".join(k["cases"] if k else t["cases"]),
            "suspect / obsolete": ", ".join(t["suspect"] + t["obsolete"] + t.get("suspect_conditions", [])),
        }
        for t in r["traceability"]
        for k in (t.get("conditions") or [None])
    ]
    st.dataframe(pd.DataFrame(trace), hide_index=True, width="stretch")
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
    "Test conditions": page_conditions,
    "Gate 2 review": page_gate2,
    "Tool benchmark": page_bench,
    "Sign off": page_signoff,
}[page]()
