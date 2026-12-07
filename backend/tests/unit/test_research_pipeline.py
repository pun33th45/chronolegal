"""Integration of the research extensions into the RAG pipeline and the
chat endpoint: temporal intent -> event graph -> reasoning + event passages
in the context; generated answer -> claim verification -> corrected answer.

Retrieval, reranker and LLM are faked; the temporal and verification code
is real (verification uses a fake NLI scorer)."""

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import settings
from app.services.ai.rag_pipeline import PipelineFeatures, RAGPipeline

CASE = "case-r"
CHUNKS = [
    "The complainant lodged a complaint on 10 January 2010 at the police station.",
    "The appellant was arrested on 15 January 2010. He was released on bail on 20 February 2010.",
    "The Sessions Judge convicted him on 5 March 2012. The appellant filed an appeal on 2 April 2012.",
    "The court discussed the law on bail at length.",
]


def meta(i):
    return {"case_id": CASE, "case_name": "R v. S", "chunk_index": i, "court": "SC", "date": "2015-01-01"}


class FakeCollection:
    def get(self, where=None, include=None, ids=None):
        if ids is not None:
            idx = [int(i.rsplit("_", 1)[1]) for i in ids]
            return {"ids": ids, "documents": [CHUNKS[i] for i in idx], "metadatas": [meta(i) for i in idx]}
        return {"documents": CHUNKS, "metadatas": [meta(i) for i in range(len(CHUNKS))]}


class FakeNLI:
    name = "fake-nli"

    def score(self, pairs):
        from app.services.verification.verifier import content_tokens, fact_coverage, key_facts

        out = []
        for premise, hyp in pairs:
            ht, pt = content_tokens(hyp), content_tokens(premise)
            ok = ht and len(ht & pt) / len(ht) >= 0.8 and fact_coverage(key_facts(hyp), premise)[0] == 1.0
            out.append({"entailment": 0.95 if ok else 0.02, "contradiction": 0.02, "neutral": 0.03})
        return out


@pytest.fixture
def research_on(monkeypatch):
    monkeypatch.setattr(settings, "TEMPORAL_REASONING_ENABLED", True)
    monkeypatch.setattr(settings, "CLAIM_VERIFICATION_ENABLED", True)
    monkeypatch.setattr("app.services.verification.verifier.get_nli", lambda: FakeNLI())


def _pipeline(retrieved=(3,), score=0.9, features=None):
    p = RAGPipeline(features=features)
    p._embedder = SimpleNamespace(
        collection=FakeCollection(),
        similarity_search=AsyncMock(return_value={
            "documents": [[CHUNKS[i] for i in retrieved]],
            "metadatas": [[meta(i) for i in retrieved]],
            "distances": [[0.1] * len(retrieved)],
        }),
    )
    p._reranker = SimpleNamespace(rerank=AsyncMock(return_value=[(k, score) for k in range(len(retrieved))]))
    return p


def _patches(answer):
    return (
        patch("app.services.ai.rag_pipeline.rewrite_query", new=AsyncMock(side_effect=lambda q, **k: q)),
        patch("app.services.ai.rag_pipeline.generate_text", new=AsyncMock(return_value=answer)),
        patch.object(settings, "HYBRID_BM25_CANDIDATES", 0),
    )


@pytest.mark.asyncio
async def test_temporal_question_adds_event_passages_and_analysis(research_on):
    p = _pipeline()
    a, b, c = _patches("The appellant was arrested on 15 January 2010 [2].")
    with a, b as gen, c:
        r = await p.run("What happened before the filing of the appeal?", filters={"case_id": CASE})
    assert r.temporal["intent"]["kind"] == "BEFORE"
    assert r.temporal["status"] == "answered"
    added = [c for c in r.citations if c.selected_for == "temporal evidence"]
    assert added and all(c.case_id == CASE for c in added)
    prompt = gen.await_args.args[0]
    assert "TEMPORAL ANALYSIS" in prompt and "arrested" in prompt
    assert r.verification["summary"]["supported"] == 1


@pytest.mark.asyncio
async def test_event_evidence_opens_the_gate_for_temporal_questions(research_on):
    p = _pipeline(score=0.1)  # retrieval found nothing relevant
    a, b, c = _patches("The appeal was filed on 2 April 2012 [2].")
    with a, b as gen, c:
        r = await p.run("When was the appeal filed?", filters={"case_id": CASE})
    assert r.sufficient_context is True
    gen.assert_awaited_once()


@pytest.mark.asyncio
async def test_unanswerable_temporal_question_still_refuses(research_on):
    p = _pipeline(score=0.1)
    a, b, c = _patches("unused")
    with a, b as gen, c:
        r = await p.run("What happened before the transfer petition?", filters={"case_id": CASE})
    assert r.sufficient_context is False
    assert r.temporal["status"] == "anchor_not_found"
    gen.assert_not_awaited()


@pytest.mark.asyncio
async def test_unsupported_claims_are_removed_from_the_answer(research_on):
    p = _pipeline(retrieved=(1,))
    draft = ("The appellant was arrested on 15 January 2010 [1]. "
             "The High Court granted him compensation of Rs. 2 lakhs in 2011 [1].")
    a, b, c = _patches(draft)
    with a, b, c:
        r = await p.run("What happened to the appellant?", filters={"case_id": CASE})
    assert "compensation" not in r.answer and "arrested on 15 January 2010 [1]" in r.answer
    assert r.verification["original_answer"] == draft
    assert r.verification["summary"]["unsupported"] == 1
    assert r.temporal is None  # not a temporal question


@pytest.mark.asyncio
async def test_computed_gap_is_supported_by_the_temporal_analysis(research_on):
    """No passage states "36 days"; the graph computed it from two cited
    events, so a claim restating it must survive verification."""
    p = _pipeline(retrieved=(1,))
    a, b, c = _patches("The arrest and the release on bail were 36 days apart [1].")
    with a, b, c:
        r = await p.run("How many days between the arrest and the release?", filters={"case_id": CASE})
    assert r.temporal["gap"]["days"] == 36
    assert "36 days" in r.answer
    assert r.verification["claims"][0]["verification_status"] != "UNSUPPORTED"


@pytest.mark.asyncio
async def test_features_off_is_the_baseline(research_on):
    p = _pipeline(features=PipelineFeatures(False, False, False))
    draft = "The High Court granted compensation of Rs. 2 lakhs in 2011 [1]."
    a, b, c = _patches(draft)
    with a, b as gen, c:
        r = await p.run("What happened before the filing of the appeal?", filters={"case_id": CASE})
    assert r.answer == draft and r.temporal is None and r.verification is None
    assert "TEMPORAL ANALYSIS" not in gen.await_args.args[0]


@pytest.mark.asyncio
async def test_graph_only_ablation_adds_passages_without_analysis(research_on):
    p = _pipeline(features=PipelineFeatures(temporal_graph=True, temporal_reasoning=False, verification=False))
    a, b, c = _patches("x")
    with a, b as gen, c:
        r = await p.run("What happened before the filing of the appeal?", filters={"case_id": CASE})
    assert any(c.selected_for == "temporal evidence" for c in r.citations)
    assert "TEMPORAL ANALYSIS" not in gen.await_args.args[0]


@pytest.mark.asyncio
async def test_stream_emits_temporal_and_verification(research_on):
    p = _pipeline()

    async def fake_stream(*args, **kwargs):
        for t in ["The appellant was arrested ", "on 15 January 2010 [2]. ", "He was hanged in 2013 [1]."]:
            yield t

    with patch("app.services.ai.rag_pipeline.rewrite_query", new=AsyncMock(side_effect=lambda q, **k: q)), \
         patch("app.services.ai.rag_pipeline.stream_text", new=fake_stream), \
         patch.object(settings, "HYBRID_BM25_CANDIDATES", 0):
        chunks = [c async for c in p.stream("What happened before the filing of the appeal?", filters={"case_id": CASE})]
    types = [c.type for c in chunks]
    assert types.index("citation") < types.index("temporal") < types.index("text") < types.index("verification")
    ver = next(c for c in chunks if c.type == "verification").verification
    assert "hanged" not in ver["verified_answer"]
    assert ver["summary"]["unsupported"] == 1


@pytest.mark.asyncio
async def test_chat_stream_saves_the_verified_answer_and_analysis(monkeypatch):
    from app.api.v1.endpoints import chat as chat_ep
    from app.schemas.chat import ChatRequest, StreamChunk

    saved = []

    class Conversations:
        def __init__(self, db):
            pass

        async def get(self, *a):
            return SimpleNamespace(id=uuid.uuid4(), message_count=0)

        create = get

        async def get_messages(self, *a, **k):
            return []

        async def add_message(self, conversation_id, role, content, citations=None, metadata=None):
            saved.append({"role": role, "content": content, "metadata": metadata})

        async def update(self, *a, **k):
            return None

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *e):
            return False

        async def commit(self):
            return None

    class RAG:
        def __init__(self, scope=None):
            self.scope = scope

        _strip_invalid_citations = staticmethod(RAGPipeline._strip_invalid_citations)

        async def stream(self, **kwargs):
            yield StreamChunk(type="citation", citations=[{
                "case_id": "a", "case_name": "A", "chunk_id": "a__chunk_1", "content": "p",
                "similarity_score": 0.9, "rank": 1}])
            yield StreamChunk(type="temporal", temporal={"status": "answered"})
            yield StreamChunk(type="text", content="Draft with an unsupported claim [1].")
            yield StreamChunk(type="verification", verification={"verified_answer": "Verified answer [1].",
                                                                  "summary": {"supported": 1}})

    async def no_case(filters, db, user):
        return None

    monkeypatch.setattr(chat_ep, "ConversationService", Conversations)
    monkeypatch.setattr(chat_ep, "AsyncSessionLocal", Session)
    monkeypatch.setattr(chat_ep, "RAGPipeline", RAG)
    monkeypatch.setattr(chat_ep, "_resolve_case_name", no_case)
    resp = await chat_ep.chat_stream(ChatRequest(message="q?"), current_user=SimpleNamespace(id=uuid.uuid4()), db=None)
    body = "".join([x if isinstance(x, str) else x.decode() async for x in resp.body_iterator])
    assert '"type":"verification"' in body.replace(" ", "")
    answer = next(s for s in saved if s["role"] == "assistant")
    assert answer["content"] == "Verified answer [1]."
    assert answer["metadata"]["temporal"] == {"status": "answered"}
    assert answer["metadata"]["verification"]["summary"] == {"supported": 1}


def test_message_read_exposes_stored_analysis():
    from app.schemas.conversation import MessageRead

    orm = SimpleNamespace(id=uuid.uuid4(), conversation_id=uuid.uuid4(), role="assistant", content="x",
                          citations=None, token_count=None, latency_ms=None,
                          created_at=__import__("datetime").datetime.now(), metadata_={"verification": {"a": 1}})
    assert MessageRead.model_validate(orm).analysis == {"verification": {"a": 1}}
