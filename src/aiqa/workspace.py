"""Service layer shared by the CLI and the GUI: import, index, run, search, benchmark, export."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import decisions
from .adapters import read_excel, read_pdf
from .adapters.pdf import section_key
from .agents.orchestrator import Orchestrator
from .config import Settings, load_settings
from .impact import analyze
from .llm import LLM, make_llm
from .rag import KnowledgeStore
from .rag.ingest import index_requirements, ingest_knowledge
from .report.builder import export
from .schemas import AgentStep
from .state import RunState


class Workspace:
    def __init__(
        self, settings: Settings | None = None, llm: LLM | None = None, store: KnowledgeStore | None = None
    ):
        self.settings = settings or load_settings()
        self.data = Path(self.settings.paths.data)
        self._llm, self._store = llm, store

    @property
    def llm(self) -> LLM:
        if self._llm is None:
            self._llm = make_llm(self.settings)
        return self._llm

    @property
    def store(self) -> KnowledgeStore:
        if self._store is None:
            if self.settings.qdrant.mode == "local" and self.settings.qdrant.path != ":memory:":
                Path(self.settings.qdrant.path).mkdir(parents=True, exist_ok=True)
            self._store = KnowledgeStore(self.settings)
        return self._store

    # ------------------------------------------------------------------ knowledge
    def ingest(self) -> dict[str, Any]:
        return ingest_knowledge(self.store, self.settings.paths.knowledge, self.data / "index_manifest.json")

    def search(
        self,
        query: str,
        k: int = 10,
        lang: str | None = None,
        current_only: bool = True,
        collection: str = "requirements",
    ) -> list[dict[str, Any]]:
        flt: dict[str, Any] = {"lang": lang} if lang else {}
        if current_only:
            flt["current"] = True
        return self.store.search(collection, query, k=k, filters=flt)

    def search_matches(
        self,
        query: str,
        lang: str | None = None,
        current_only: bool = True,
        collection: str = "requirements",
        k: int = 15,
    ) -> list[dict[str, Any]]:
        """Search results that really match: the text contains a query word (keyword match), or its meaning
        similarity reaches rag.search_min_similarity. With the offline hash embedder only keyword matches count:
        its similarity compares spelling, not meaning. Each hit gets 'match' and 'relevance' (0-1)."""
        from .rag.sparse import keyword_terms

        meaning = self.settings.embedding.provider != "hash"
        out = []
        for h in self.search(query, k=k, lang=lang, current_only=current_only, collection=collection):
            terms = keyword_terms(query, h["text"])
            sim = max(0.0, self.store.dense_similarity(query, h["text"])) if meaning else 0.0
            ok_meaning = meaning and sim >= self.settings.rag.search_min_similarity
            if not terms and not ok_meaning:
                continue
            kind = "keyword + meaning" if terms and ok_meaning else "keyword" if terms else "meaning"
            out.append({**h, "match": kind, "terms": terms, "relevance": round(sim, 3) if meaning else None})
        if meaning:  # best match first (the hybrid search returns rank order, not relevance)
            out.sort(key=lambda h: h["relevance"], reverse=True)
        return out

    # ------------------------------------------------------------------ runs
    def latest_signed_run(self) -> RunState | None:
        for r in RunState.list_runs(self.data):
            if r["signed_off"]:
                return RunState.load(self.data, r["run_id"])
        return None

    def import_file(
        self,
        path: str | Path,
        previous: RunState | None = None,
        mapping: dict[str, str] | None = None,
        progress: Callable[[str], None] | None = None,
        max_stories: int | None = None,
    ) -> RunState:
        """Read a PDF or Excel file. With `previous`, the import becomes a new version with impact analysis.
        max_stories keeps only the first N stories (quick demos in CI); not used for new versions."""
        path = Path(path)
        version = previous.version + 1 if previous else 1
        if path.suffix.lower() == ".pdf":
            reuse: dict[str, list] = {}
            for r in previous.requirements if previous else []:
                if r.source.section_text and r.status != "excluded":
                    reuse.setdefault(section_key(r.source.section, r.source.section_text), []).append(r)
            reqs = read_pdf(path, self.llm, version=version, progress=progress, reuse=reuse)
        elif path.suffix.lower() in (".xlsx", ".xls"):
            reqs, mapping = read_excel(path, self.llm, version=version, mapping=mapping)
        else:
            raise ValueError("Upload a .pdf or .xlsx file")
        if previous:
            state = analyze(
                previous,
                reqs,
                self.llm,
                self.store.dense_similarity,
                self.settings.rag.match_threshold,
                path.name,
                self.store,
            )
        else:
            if max_stories and len(reqs) > max_stories:
                for r in reqs[max_stories:]:
                    r.status = "excluded"
                    r.adapter_notes.append(f"excluded: --max-stories {max_stories}")
            state = RunState(source_file=path.name, requirements=reqs)
        if mapping:
            state.usage["excel_mapping"] = mapping
        state.save(self.data)
        return state

    def confirm(self, state: RunState, user: str = "tester") -> None:
        decisions.confirm_upload(state, user)
        if state.version == 1:
            index_requirements(self.store, state.active_reqs())
        state.save(self.data)

    def orchestrator(self, progress: Callable[[AgentStep], None] | None = None) -> Orchestrator:
        return Orchestrator(
            self.settings, self.llm, self.store, on_step=lambda st: st.save(self.data), progress=progress
        )

    def run(self, state: RunState, progress: Callable[[AgentStep], None] | None = None) -> str:
        return self.orchestrator(progress).run(state)

    def export(self, state: RunState) -> dict[str, Path]:
        return export(state, self.settings.paths.reports)

    def load(self, run_id: str) -> RunState:
        return RunState.load(self.data, run_id)

    # ------------------------------------------------------------------ benchmarks
    def benchmark(self, group: str, experimental: bool = False) -> dict[str, Any]:
        from .agents.tool_selection import ToolSelectionAgent
        from .bench.runner import save

        res = ToolSelectionAgent(
            self.llm, self.settings, self.store, include_experimental=experimental
        ).select(group)
        save(res, self.data)
        return res
