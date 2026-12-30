"""Component tests: keyword vectors, chunking, hash embedder."""

from aiqa.rag import sparse
from aiqa.rag.chunk import chunk_document, chunk_requirement
from aiqa.rag.embed import HashEmbedder


def test_german_compound_matches_short_word():
    doc = set(sparse.encode("Die Kontosperre dauert 15 Minuten", "de")[0])
    q = set(sparse.encode_query("Sperre")[0])
    assert doc & q


def test_stemming_and_stopwords():
    a = set(sparse.encode("locked accounts", "en")[0])
    b = set(sparse.encode("lock account", "en")[0])
    assert a == b
    assert sparse.encode("the and of", "en") == ([], [])


def test_chunk_document_sections_and_overlap():
    text = "# A\n" + "word " * 700 + "\n# B\nshort section"
    chunks = chunk_document(text, "doc.md", "domain", max_tokens=400, overlap=0.15)
    assert len(chunks) >= 3 and chunks[-1].meta["section"] == "# B"
    assert all(c.meta["current"] for c in chunks)


def test_chunk_requirement_metadata(reqs_v1):
    de = next(r for r in reqs_v1 if r.title == "Überweisungslimit")
    c = chunk_requirement(de)
    assert c.meta["lang"] == "de" and c.meta["story_id"] == de.id and c.id.endswith(":v1")
    assert "Als Kunde möchte ich" in c.text


def test_hash_embedder_is_normalised_and_deterministic():
    e = HashEmbedder()
    v1, v2 = e.embed(["Tageslimit 5000"]), e.embed(["Tageslimit 5000"])
    assert v1 == v2 and abs(sum(x * x for x in v1[0]) - 1) < 1e-6


def test_keyword_terms_use_the_search_stemming():
    from aiqa.rag.sparse import keyword_terms

    assert keyword_terms("Tageslimit", "Gegeben ein Tageslimit von 5000 EUR") == ["tageslimit"]
    assert keyword_terms("Limit", "Gegeben ein Tageslimit von 5000 EUR") == ["limit"]  # compound ending
    assert keyword_terms("passwords", "The password must have 8 characters") == ["passwords"]  # stem
    assert keyword_terms("Kontosperre", "Kontostand anzeigen: der aktuelle Kontostand") == []
    assert (
        keyword_terms("Kontosperre nach Fehlversuchen", "Nach der Freigabe wechselt der Status") == []
    )  # stop word
