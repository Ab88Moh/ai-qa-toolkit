"""Integration tests: ingestion, manifest, hybrid search and versions in Qdrant (in memory)."""

from pathlib import Path

from aiqa.rag.ingest import ingest_knowledge


def test_ingest_creates_all_collections(store):
    stats = store.stats()
    assert stats["domain_docs"] > 0 and stats["test_history"] == 12 and stats["tool_knowledge"] >= 10


def test_reingest_skips_unchanged_and_handles_changes(store, settings):
    root, man = Path(settings.paths.knowledge), Path(settings.paths.data) / "manifest.json"
    assert ingest_knowledge(store, root, man)["chunks_added"] == 0
    f = root / "samples" / "domain" / "extra.md"
    f.write_text("# Fees\nA transfer fee of 2 EUR applies abroad.")
    assert ingest_knowledge(store, root, man)["chunks_added"] == 1
    assert store.search("domain_docs", "transfer fee abroad", k=1)[0]["source"] == "extra.md"
    f.unlink()
    assert ingest_knowledge(store, root, man)["files_removed"] == 1
    assert all(h["source"] != "extra.md" for h in store.search("domain_docs", "transfer fee abroad", k=5))


def test_hybrid_search_finds_story_by_keyword(indexed):
    assert indexed.search("requirements", "Tageslimit 5000", k=1)[0]["title"] == "Überweisungslimit"
    assert indexed.search("requirements", "password length characters", k=1)[0]["title"] == "Password rules"


def test_filters_language_and_current(indexed):
    hits = indexed.search("requirements", "Überweisung", k=10, filters={"lang": "de"})
    assert hits and {h["lang"] for h in hits} == {"de"}
    rid = hits[0]["story_id"]
    indexed.set_current("requirements", {"story_id": rid}, False)
    assert all(
        h["story_id"] != rid
        for h in indexed.search("requirements", "Überweisung", k=10, filters={"current": True})
    )


def test_search_modes_and_empty_query(indexed):
    assert indexed.search("requirements", "") == []
    assert indexed.search("requirements", "lockout", mode="keyword", k=1)[0]["title"] == "Account lockout"
    assert len(indexed.search("requirements", "lockout", mode="dense", k=2)) == 2


def test_lost_index_is_rebuilt_although_the_manifest_exists(settings, store):
    from aiqa.rag import KnowledgeStore
    from aiqa.rag.embed import HashEmbedder

    fresh = KnowledgeStore(settings, embedder=HashEmbedder())  # new in-memory index, old manifest on disk
    res = ingest_knowledge(fresh, settings.paths.knowledge, Path(settings.paths.data) / "manifest.json")
    assert res["chunks_added"] > 0 and fresh.stats()["domain_docs"] > 0
