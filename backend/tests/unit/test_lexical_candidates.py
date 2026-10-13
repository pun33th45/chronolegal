"""BM25 candidates added to the dense pool (lexical_index + RAGPipeline.
_retrieve_candidates). Fakes only — no models, vector store or database."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.core.config import settings
from app.services.ai import lexical_index
from app.services.ai.lexical_index import LexicalIndex, lexical_candidates
from app.services.ai.rag_pipeline import RAGPipeline

DOCS = {
    ("A", 0): "the police must record the reasons for arrest in writing",
    ("A", 1): "notice of appearance under section 41a must be served within two weeks",
    ("A", 2): "failure to comply renders officers liable for departmental action and contempt",
    ("B", 0): "the letter was treated as a writ petition in public interest",
    ("B", 1): "compensation for custodial death is a public law remedy",
}


class FakeCollection:
    name, id = "legal_documents", "c1"

    def __init__(self, page_calls=None):
        self.calls = page_calls if page_calls is not None else []

    def get(self, include, limit, offset):
        self.calls.append(offset)
        keys = list(DOCS)[offset:offset + limit]
        return {"ids": [f"{c}__chunk_{i}" for c, i in keys], "documents": [DOCS[k] for k in keys],
                "metadatas": [{"case_id": c, "chunk_index": i} for c, i in keys]}


@pytest.fixture(autouse=True)
def _fresh_index():
    lexical_index.invalidate()
    yield
    lexical_index.invalidate()


def test_index_ranks_by_bm25_and_respects_filters():
    idx = LexicalIndex.from_collection(FakeCollection())
    top = idx.top("contempt departmental action", 2)
    assert idx.ids[top[0]] == "A__chunk_2"
    scoped = idx.top("writ petition", 5, {"case_id": {"$eq": "A"}})
    assert scoped and all(idx.metadatas[i]["case_id"] == "A" for i in scoped)


def test_bad_store_response_never_loops():
    """A mock (or broken) store must not hang the request: dense pool only."""
    mock = MagicMock()
    got = asyncio.run(lexical_candidates(lambda: mock, ["arrest"], 5, None))
    assert got == []


def test_index_is_cached_per_collection_not_per_object():
    calls = []
    for _ in range(3):  # a new Collection object per request, as in production
        asyncio.run(lexical_candidates(lambda: FakeCollection(calls), ["arrest"], 2, None))
    assert calls == [0]  # built once (one short page)
    lexical_index.invalidate()  # an upload/delete committed
    asyncio.run(lexical_candidates(lambda: FakeCollection(calls), ["arrest"], 2, None))
    assert calls == [0, 0]


@pytest.mark.asyncio
async def test_pool_adds_bm25_passages_dense_missed(monkeypatch):
    """Dense retrieval returns only A#0; the passage that answers the question
    (A#2) is added from BM25, after the dense candidates and de-duplicated."""
    monkeypatch.setattr(settings, "HYBRID_SEARCH", True)
    monkeypatch.setattr(settings, "HYBRID_BM25_CANDIDATES", 2)
    rag = RAGPipeline()
    rag._embedder = MagicMock()
    rag._embedder.collection = FakeCollection()
    rag._embedder.similarity_search = AsyncMock(return_value={
        "ids": [["A__chunk_0"]], "documents": [[DOCS[("A", 0)]]],
        "metadatas": [[{"case_id": "A", "chunk_index": 0}]], "distances": [[0.2]]})
    docs, metas = await rag._retrieve_candidates("officers liable contempt departmental action", "officers liable contempt departmental action", None)
    keys = [(m["case_id"], m["chunk_index"]) for m in metas]
    assert keys[0] == ("A", 0)  # dense first
    assert ("A", 2) in keys and len(keys) == len(set(keys))
    assert docs[keys.index(("A", 2))] == DOCS[("A", 2)]


@pytest.mark.asyncio
async def test_pool_is_dense_only_when_disabled(monkeypatch):
    monkeypatch.setattr(settings, "HYBRID_BM25_CANDIDATES", 0)
    rag = RAGPipeline()
    rag._embedder = MagicMock()
    rag._embedder.collection = FakeCollection()
    rag._embedder.similarity_search = AsyncMock(return_value={
        "ids": [["A__chunk_0"]], "documents": [[DOCS[("A", 0)]]],
        "metadatas": [[{"case_id": "A", "chunk_index": 0}]], "distances": [[0.2]]})
    _, metas = await rag._retrieve_candidates("contempt", "contempt", None)
    assert [(m["case_id"], m["chunk_index"]) for m in metas] == [("A", 0)]


@pytest.mark.asyncio
async def test_case_scoped_pool_never_adds_other_cases(monkeypatch):
    monkeypatch.setattr(settings, "HYBRID_SEARCH", True)
    monkeypatch.setattr(settings, "HYBRID_BM25_CANDIDATES", 5)
    rag = RAGPipeline()
    rag._embedder = MagicMock()
    rag._embedder.collection = FakeCollection()
    rag._embedder.similarity_search = AsyncMock(return_value={"ids": [[]], "documents": [[]], "metadatas": [[]], "distances": [[]]})
    _, metas = await rag._retrieve_candidates("writ petition compensation", "writ petition compensation", {"case_id": "A"})
    assert metas and all(m["case_id"] == "A" for m in metas)


# ─── Tokenisation: punctuation never sticks to a word ───────────────────────


def test_tokenize_drops_punctuation_and_case():
    assert lexical_index.tokenize("Custody, (Article 22) ARREST. s.41A") == ["custody", "article", "22", "arrest", "s", "41a"]


def test_passage_matches_when_its_words_carry_punctuation():
    """With whitespace tokens "custody," and "detenu." never matched the
    question's words, so this passage scored zero and was never a candidate."""
    # Enough passages that BM25's IDF is positive (with 2, a word in 1 has IDF 0).
    docs = ["he died in police custody, and the detenu.", "the bench heard arguments on bail",
            "the appeal was dismissed with costs", "notice was served on the respondents",
            "the high court framed three questions"]
    idx = LexicalIndex([f"X__chunk_{i}" for i in range(len(docs))], docs, [{"case_id": "X"}] * len(docs))
    assert idx.ids[idx.top("custody detenu", 1)[0]] == "X__chunk_0"
    assert idx._bm25.get_scores(lexical_index.tokenize("custody"))[0] > 0


def test_bm25_baseline_tokenisation_is_unchanged():
    """The benchmark's BM25 baseline (RAGPipeline._bm25_rank) keeps plain
    whitespace tokens — only ChronoLegal's lexical candidates changed."""
    rag = RAGPipeline()
    docs = ["arrest.", "arrest", "bail"]
    assert rag._bm25_rank("arrest", docs)[0] == 1  # "arrest." is not the token "arrest" there
