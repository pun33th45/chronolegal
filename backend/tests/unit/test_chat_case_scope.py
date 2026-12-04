"""Case-scoped chat ("Research in Chat" from a judgment page).

Endpoint: a scoped request for a malformed or unknown case id is rejected
before any retrieval runs — never answered from the whole corpus — and a
valid one reaches the pipeline with the case id and its real name.

Pipeline: with a case filter, dense retrieval, the BM25 candidate pool and
the reranker only ever see the selected judgment's passages, even when an
unrelated judgment matches the question's words far better.

Fakes only — no database, vector store, model or LLM.
"""

import uuid
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from app.api.v1.endpoints import chat as chat_ep
from app.core.config import settings
from app.schemas.chat import ChatRequest, StreamChunk
from app.services.ai import lexical_index
from app.services.ai.lexical_index import LexicalIndex
from app.services.ai.rag_pipeline import RAGPipeline

CASE = "upload_rudul-sah"
OTHER = "upload_unrelated"
USER = SimpleNamespace(id=uuid.uuid4())
QUESTION = "What compensation did the court award for illegal detention?"


# --------------------------------------------------------------------------
# Endpoint: scope validation happens before anything is retrieved or saved
# --------------------------------------------------------------------------

class FakeCases:
    known = {CASE: "Rudul Sah v. State of Bihar"}

    def __init__(self, db):
        pass

    async def get_by_case_id(self, case_id):
        name = self.known.get(case_id)
        return SimpleNamespace(case_id=case_id, case_name=name) if name else None


class FakeConversations:
    created: list = []

    def __init__(self, db):
        pass

    async def get(self, conversation_id, user_id):
        return SimpleNamespace(id=conversation_id, message_count=1)

    async def create(self, data, user_id):
        FakeConversations.created.append(data)
        return SimpleNamespace(id=uuid.uuid4(), message_count=0)

    async def get_messages(self, conversation_id, limit=10):
        return []

    async def add_message(self, *args, **kwargs):
        return SimpleNamespace(id=uuid.uuid4())

    async def update(self, *args, **kwargs):
        return None


class FakeSession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def commit(self):
        return None


class RecordingRAG:
    calls: list[dict] = []
    scopes: list = []
    _strip_invalid_citations = staticmethod(RAGPipeline._strip_invalid_citations)

    def __init__(self, scope=None):
        # Every chat request must construct its pipeline with the caller's
        # retrieval scope (services/legal/access.py).
        assert scope is not None
        RecordingRAG.scopes.append(scope)

    async def stream(self, **kwargs):
        RecordingRAG.calls.append(kwargs)
        yield StreamChunk(type="text", content="Answer")

    async def run(self, **kwargs):
        RecordingRAG.calls.append(kwargs)
        raise AssertionError("not reached in these tests")


@pytest.fixture
def endpoint_fakes(monkeypatch):
    RecordingRAG.calls.clear()
    FakeConversations.created.clear()
    monkeypatch.setattr(chat_ep, "CaseService", FakeCases)
    monkeypatch.setattr(chat_ep, "ConversationService", FakeConversations)
    monkeypatch.setattr(chat_ep, "AsyncSessionLocal", FakeSession)
    monkeypatch.setattr(chat_ep, "RAGPipeline", RecordingRAG)


async def _drain(resp):
    return "".join([p if isinstance(p, str) else p.decode() async for p in resp.body_iterator])


async def test_unknown_case_is_404_and_never_searches_globally(endpoint_fakes):
    req = ChatRequest(message=QUESTION, filters={"case_id": "upload_does-not-exist"})
    with pytest.raises(HTTPException) as err:
        await chat_ep.chat_stream(req, current_user=USER, db=None)
    assert err.value.status_code == 404
    assert "not found" in err.value.detail
    assert RecordingRAG.calls == []  # no retrieval at all, scoped or global
    assert FakeConversations.created == []  # nothing saved either


@pytest.mark.parametrize("bad", [{"$ne": "x"}, ["a"], 42, "", "   ", "x" * 201])
async def test_malformed_case_id_is_rejected_before_retrieval(endpoint_fakes, bad):
    req = ChatRequest(message=QUESTION, filters={"case_id": bad})
    with pytest.raises(HTTPException) as err:
        await chat_ep.chat_stream(req, current_user=USER, db=None)
    assert err.value.status_code == 422
    assert RecordingRAG.calls == []


async def test_non_streaming_chat_rejects_unknown_case_before_saving(endpoint_fakes):
    req = ChatRequest(message=QUESTION, filters={"case_id": "upload_does-not-exist"})
    with pytest.raises(HTTPException) as err:
        await chat_ep.chat(req, current_user=USER, db=None)
    assert err.value.status_code == 404
    assert FakeConversations.created == [] and RecordingRAG.calls == []


async def test_valid_case_reaches_the_pipeline_with_its_id_and_name(endpoint_fakes):
    req = ChatRequest(message=QUESTION, filters={"case_id": CASE})
    await _drain(await chat_ep.chat_stream(req, current_user=USER, db=None))
    (call,) = RecordingRAG.calls
    assert call["filters"] == {"case_id": CASE}
    assert call["case_name"] == "Rudul Sah v. State of Bihar"


async def test_follow_up_turn_keeps_the_scope(endpoint_fakes):
    req = ChatRequest(message="And who was liable?", conversation_id=uuid.uuid4(), filters={"case_id": CASE})
    await _drain(await chat_ep.chat_stream(req, current_user=USER, db=None))
    assert RecordingRAG.calls[0]["filters"] == {"case_id": CASE}


async def test_global_request_is_unchanged(endpoint_fakes):
    await _drain(await chat_ep.chat_stream(ChatRequest(message=QUESTION), current_user=USER, db=None))
    assert RecordingRAG.calls[0]["filters"] is None
    assert RecordingRAG.calls[0]["case_name"] is None


# --------------------------------------------------------------------------
# Pipeline: dense, BM25 and reranking all stay inside the selected judgment
# --------------------------------------------------------------------------

def _passages():
    """The unrelated judgment repeats the question's words; the selected one
    is about the same topic in different words — a BM25 trap."""
    rows = []
    for i in range(10):
        rows.append((CASE, i, f"{CASE} passage {i}: the petitioner was kept in jail for years after acquittal"))
    for i in range(3):  # rarer, so its words carry BM25 weight
        rows.append((OTHER, i, f"{OTHER} passage {i}: compensation award court illegal detention compensation"))
    return rows


def _index():
    rows = _passages()
    return LexicalIndex(
        ids=[f"{c}__chunk_{i}" for c, i, _ in rows],
        documents=[d for _, _, d in rows],
        metadatas=[{"case_id": c, "case_name": c, "chunk_index": i} for c, i, _ in rows],
    )


def test_bm25_index_honours_the_case_filter():
    idx = _index()
    unfiltered = [idx.metadatas[i]["case_id"] for i in idx.top(QUESTION, 3)]
    assert set(unfiltered) == {OTHER}  # the trap works: BM25 prefers the other case
    scoped = [idx.metadatas[i]["case_id"] for i in idx.top(QUESTION, 20, {"case_id": {"$eq": CASE}})]
    assert scoped and set(scoped) == {CASE}


def _dense(where=None, n_results=10, query=None):
    rows = [r for r in _passages() if not where or r[0] == where["case_id"]["$eq"]][:n_results]
    return {
        "ids": [[f"{c}__chunk_{i}" for c, i, _ in rows]],
        "documents": [[d for _, _, d in rows]],
        "metadatas": [[{"case_id": c, "case_name": c, "chunk_index": i} for c, i, _ in rows]],
        "distances": [[0.1] * len(rows)],
    }


def _pipeline():
    p = RAGPipeline()
    p._embedder = AsyncMock()
    p._embedder.similarity_search.side_effect = lambda query, n_results, where=None: _dense(where, n_results)
    p._reranker = AsyncMock()
    # Scores every passage high, so whatever reaches reranking would be cited.
    p._reranker.rerank.side_effect = lambda q, docs, top_k=None: [(i, 0.9) for i in range(len(docs))][: top_k or None]
    stack = ExitStack()
    stack.enter_context(patch("app.services.ai.rag_pipeline.rewrite_query", new=AsyncMock(return_value=QUESTION)))
    stack.enter_context(patch("app.services.ai.rag_pipeline.cache", new=AsyncMock(get=AsyncMock(return_value=None))))

    async def _stream(*_a, **_k):
        yield "The court awarded compensation [1]."

    stack.enter_context(patch("app.services.ai.rag_pipeline.stream_text", new=_stream))
    stack.enter_context(patch.object(lexical_index, "_get_index", lambda collection: _index()))
    return p, stack


async def test_scoped_stream_uses_only_the_selected_judgment(monkeypatch):
    monkeypatch.setattr(settings, "HYBRID_SEARCH", True)
    monkeypatch.setattr(settings, "HYBRID_BM25_CANDIDATES", 20)
    p, stack = _pipeline()
    with stack:
        chunks = [c async for c in p.stream(QUESTION, filters={"case_id": CASE})]
    wheres = [c.kwargs["where"] for c in p._embedder.similarity_search.call_args_list]
    assert wheres and all(w == {"case_id": {"$eq": CASE}} for w in wheres)  # dense
    reranked = p._reranker.rerank.call_args_list[0].args[1]
    assert reranked and all(d.startswith(f"{CASE} ") for d in reranked)  # dense + BM25 pool
    citations = next(c.citations for c in chunks if c.type == "citation")
    assert citations and {c.case_id for c in citations} == {CASE}
    assert any(c.type == "text" and "compensation" in (c.content or "") for c in chunks)  # still streams


async def test_global_stream_can_use_the_whole_corpus(monkeypatch):
    """Control: without a scope the trap judgment does reach reranking."""
    monkeypatch.setattr(settings, "HYBRID_SEARCH", True)
    monkeypatch.setattr(settings, "HYBRID_BM25_CANDIDATES", 20)
    p, stack = _pipeline()
    with stack:
        [c async for c in p.stream(QUESTION)]
    reranked = p._reranker.rerank.call_args_list[0].args[1]
    assert any(d.startswith(f"{OTHER} ") for d in reranked)
