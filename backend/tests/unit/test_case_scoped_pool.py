"""Regression: case-scoped research must rerank the whole selected judgment.

With a 50-passage pre-rerank pool, dense retrieval ranked D.K. Basu's
arrest-safeguard passages 56th and 73rd of 186 for "What safeguards did the
Supreme Court lay down for arrests?", so the cross-encoder never saw them,
the best remaining score was 0.594 (< 0.6) and the answer was refused.

The fake store below behaves like Chroma: it returns at most `n_results`
passages in dense-rank order and honours the `case_id` filter. Mocked
retriever/reranker/LLM/cache — no database, no network.
"""

from contextlib import ExitStack
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import settings
from app.services.ai.rag_pipeline import RAGPipeline

QUESTION = "What safeguards did the Supreme Court lay down for arrests?"
CASE = "upload_dk-basu"
OTHER = "upload_other-case"
CASE_PASSAGES = 186
RELEVANT_RANK = 75  # 1-based dense rank: beyond the former top-50 pool
RELEVANT = RELEVANT_RANK - 1
INSUFFICIENT = (
    "The uploaded legal corpus does not contain sufficient evidence "
    "to answer this question."
)


def _store():
    """Per case: passages in dense-rank order (rank 1 first)."""
    return {
        CASE: [
            {"doc": f"{CASE} passage {i}", "chunk_index": i, "page_number": 1 + i // 8}
            for i in range(CASE_PASSAGES)
        ],
        OTHER: [
            {"doc": f"{OTHER} passage {i}", "chunk_index": i, "page_number": 1}
            for i in range(300)
        ],
    }


def _fake_search(store):
    async def similarity_search(query, n_results, where=None):
        if where and "case_id" in where:
            rows = [
                (where["case_id"]["$eq"], r) for r in store[where["case_id"]["$eq"]]
            ]
        else:  # global: both cases interleaved, as an unfiltered index would be
            rows = [
                (cid, r)
                for pair in zip(store[CASE], store[OTHER])
                for cid, r in ((CASE, pair[0]), (OTHER, pair[1]))
            ]
        rows = rows[:n_results]
        return {
            "ids": [[f"{cid}__chunk_{r['chunk_index']}" for cid, r in rows]],
            "documents": [[r["doc"] for _, r in rows]],
            "metadatas": [
                [
                    {
                        "case_id": cid,
                        "case_name": cid,
                        "chunk_index": r["chunk_index"],
                        "page_number": r["page_number"],
                    }
                    for cid, r in rows
                ]
            ],
            "distances": [[0.01 * k for k in range(len(rows))]],
        }

    return similarity_search


async def _rerank(query, documents, top_k=None):
    """Only the relevant D.K. Basu passage clears the 0.6 evidence gate."""
    target = f"{CASE} passage {RELEVANT}"
    scored = [(i, 0.95 if d == target else 0.59) for i, d in enumerate(documents)]
    scored.sort(key=lambda s: s[1], reverse=True)
    return scored[:top_k] if top_k else scored


def _pipeline():
    p = RAGPipeline()
    p._embedder = AsyncMock()
    p._embedder.similarity_search.side_effect = _fake_search(_store())
    p._reranker = AsyncMock()
    p._reranker.rerank.side_effect = _rerank
    stack = ExitStack()
    stack.enter_context(
        patch(
            "app.services.ai.rag_pipeline.rewrite_query",
            new=AsyncMock(return_value=QUESTION),
        )
    )
    stack.enter_context(
        patch(
            "app.services.ai.rag_pipeline.cache",
            new=AsyncMock(get=AsyncMock(return_value=None)),
        )
    )
    stack.enter_context(
        patch(
            "app.services.ai.rag_pipeline.generate_text",
            new=AsyncMock(return_value="Arrest memo and safeguards [1]."),
        )
    )

    async def _stream(*_a, **_k):
        yield "Arrest memo and safeguards [1]."

    stack.enter_context(patch("app.services.ai.rag_pipeline.stream_text", new=_stream))
    return p, stack


def test_threshold_is_unchanged():
    assert settings.SIMILARITY_THRESHOLD == 0.6


def test_case_scoped_pool_covers_a_whole_typical_judgment_and_is_bounded():
    pool = RAGPipeline._retrieval_n_results({"case_id": CASE})
    assert pool == settings.TOP_K_RETRIEVAL_SCOPED
    assert CASE_PASSAGES <= pool <= 500  # all of D.K. Basu, but bounded


def test_global_pool_is_unchanged():
    assert RAGPipeline._retrieval_n_results(None) == settings.TOP_K_RETRIEVAL == 12
    assert RAGPipeline._retrieval_n_results({"court": "Supreme Court"}) == 12


@pytest.mark.parametrize("mode", ["run", "stream"])
async def test_passage_beyond_the_old_top_50_reaches_reranking_and_is_cited(mode):
    p, stack = _pipeline()
    with stack:
        if mode == "run":
            res = await p.run(QUESTION, filters={"case_id": CASE})
            answered, citations = res.sufficient_context, res.citations
        else:
            chunks = [c async for c in p.stream(QUESTION, filters={"case_id": CASE})]
            texts = [c.content for c in chunks if c.type == "text"]
            answered = texts != [INSUFFICIENT]
            citations = next(c.citations for c in chunks if c.type == "citation")
    reranked_docs = p._reranker.rerank.call_args_list[0].args[1]
    assert len(reranked_docs) == CASE_PASSAGES  # the whole judgment was reranked
    assert f"{CASE} passage {RELEVANT}" in reranked_docs
    assert answered is True
    top = citations[0]
    assert top.case_id == CASE and top.chunk_id == f"{CASE}__chunk_{RELEVANT}"
    assert top.page_number == 1 + RELEVANT // 8  # page metadata preserved
    assert top.similarity_score == pytest.approx(0.95)


@pytest.mark.parametrize("mode", ["run", "stream"])
async def test_the_former_50_passage_pool_reproduces_the_refusal(mode, monkeypatch):
    """Documents the bug the new bound fixes (same data, old pool size)."""
    monkeypatch.setattr(settings, "TOP_K_RETRIEVAL_SCOPED", 50)
    p, stack = _pipeline()
    with stack:
        if mode == "run":
            res = await p.run(QUESTION, filters={"case_id": CASE})
            assert res.sufficient_context is False and res.answer == INSUFFICIENT
        else:
            chunks = [c async for c in p.stream(QUESTION, filters={"case_id": CASE})]
            assert [c.content for c in chunks if c.type == "text"] == [INSUFFICIENT]


async def test_case_scoped_retrieval_never_returns_another_case():
    p, stack = _pipeline()
    with stack:
        res = await p.run(QUESTION, filters={"case_id": CASE})
    wheres = [c.kwargs["where"] for c in p._embedder.similarity_search.call_args_list]
    assert wheres and all(w == {"case_id": {"$eq": CASE}} for w in wheres)
    reranked_docs = p._reranker.rerank.call_args_list[0].args[1]
    assert all(d.startswith(f"{CASE} ") for d in reranked_docs)
    assert {c.case_id for c in res.citations} == {CASE}


async def test_global_retrieval_still_requests_the_global_pool_without_a_filter():
    p, stack = _pipeline()
    with stack:
        await p.run(QUESTION)
    calls = p._embedder.similarity_search.call_args_list
    assert calls and all(c.kwargs["where"] is None for c in calls)
    assert all(c.kwargs["n_results"] == settings.TOP_K_RETRIEVAL for c in calls)
