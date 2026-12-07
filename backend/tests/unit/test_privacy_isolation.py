"""User-level data isolation (docs/security/PHASE_1_PRIVACY_AUDIT.md).

Two ordinary users, A and B. B uploads a judgment; it is private to B.
These tests prove that A cannot reach it, or anything derived from it, by
any route:
  * directly (judgment, passages, vectors, original file, similar cases);
  * through chat or search retrieval (dense and BM25), suggestions and
    similar-case lookups;
  * through summaries, timelines, the event graph, entities and comparisons;
  * through cached answers or cached summaries/timelines;
and that an unauthorised id is rejected exactly like an id that does not
exist (same status, same body).

Retrieval tests use a real in-memory Chroma collection and the real BM25
index, so the vector-store filter itself is exercised. The SQL forms of the
rule are tested against PostgreSQL in tests/integration/test_privacy_sql.py.
"""

import uuid
from types import SimpleNamespace
from unittest.mock import patch

import chromadb
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.services.ai import lexical_index
from app.services.ai.rag_pipeline import RAGPipeline
from app.services.ai.search_service import SearchService
from app.services.legal import access
from app.services.legal.access import Scope, can_read, filter_candidates

A = SimpleNamespace(id=uuid.UUID("aaaaaaaa-0000-4000-8000-000000000001"), is_admin=False, is_active=True)
B = SimpleNamespace(id=uuid.UUID("bbbbbbbb-0000-4000-8000-000000000002"), is_admin=False, is_active=True)
ADMIN = SimpleNamespace(id=uuid.UUID("cccccccc-0000-4000-8000-000000000003"), is_admin=True, is_active=True)

A_CASE = f"upload_{A.id}_a1a1a1a1"
B_CASE = f"upload_{B.id}_b2b2b2b2"
CORPUS = "sc-1996-dk-basu"
MISSING = "no-such-judgment"  # a corpus-style id that does not exist

SCOPE_A = Scope(user_id=str(A.id), case_ids=frozenset({A_CASE, CORPUS}))
SCOPE_B = Scope(user_id=str(B.id), case_ids=frozenset({B_CASE, CORPUS}))


# ─── The rule ───────────────────────────────────────────────────────────────


def test_uploads_are_private_and_the_corpus_is_shared():
    assert can_read(A_CASE, A) and not can_read(A_CASE, B)
    assert can_read(B_CASE, B) and not can_read(B_CASE, A)
    assert can_read(CORPUS, A) and can_read(CORPUS, B)
    # Administrators have no read bypass (they may still delete).
    assert not can_read(B_CASE, ADMIN) and can_read(CORPUS, ADMIN)
    # No user, no access; the id's case is irrelevant.
    assert not can_read(B_CASE, None)
    assert not can_read(B_CASE.upper().replace("UPLOAD_", "upload_"), A)


def test_published_uploaders_are_readable_by_everyone(monkeypatch):
    monkeypatch.setattr(settings, "PUBLIC_UPLOADER_IDS", f" {str(B.id).upper()} , ")
    assert can_read(B_CASE, A) and can_read(B_CASE, ADMIN)
    assert not can_read(A_CASE, B)  # only the listed uploader is published


def test_scope_filters_and_fingerprints():
    assert SCOPE_A.combine(None) == {"case_id": {"$in": sorted([A_CASE, CORPUS])}}
    assert SCOPE_A.combine({"court": {"$eq": "SC"}}) == {
        "$and": [{"court": {"$eq": "SC"}}, {"case_id": {"$in": sorted([A_CASE, CORPUS])}}]
    }
    # Users who can read the same judgments share cache entries; others don't.
    same = Scope(user_id="someone-else", case_ids=SCOPE_A.case_ids)
    assert same.fingerprint == SCOPE_A.fingerprint != SCOPE_B.fingerprint
    docs, metas, dists = filter_candidates(
        ["a", "b", "c"], [{"case_id": A_CASE}, {"case_id": B_CASE}, {}], SCOPE_A, [0.1, 0.2, 0.3]
    )
    assert (docs, dists) == (["a"], [0.1])


def test_bm25_filter_understands_the_scope_and_fails_closed():
    meta_b, meta_c = {"case_id": B_CASE}, {"case_id": CORPUS, "court": "SC"}
    where = SCOPE_A.combine({"court": {"$eq": "SC"}})
    assert lexical_index.matches(meta_c, where) and not lexical_index.matches(meta_b, where)
    assert not lexical_index.matches(meta_c, {"case_id": {"$nin": [B_CASE]}})  # unknown operator


# ─── Retrieval over a real vector store and BM25 index ──────────────────────


PASSAGES = {
    A_CASE: ["Judgment uploaded by A about bail conditions.", "A's second passage on bail."],
    B_CASE: [
        "B's private judgment: the State shall pay secret compensation for illegal detention.",
        "B's private judgment: secret compensation, illegal detention, Article 21.",
    ],
    CORPUS: ["D.K. Basu: arrest memo and custodial safeguards.", "D.K. Basu: compensation for custodial death."],
}
NAMES = {A_CASE: "A v. State", B_CASE: "B Private v. State", CORPUS: "D.K. Basu v. State of West Bengal"}


@pytest.fixture
def store():
    coll = chromadb.EphemeralClient().get_or_create_collection(f"privacy_{uuid.uuid4().hex}")
    for case_id, texts in PASSAGES.items():
        coll.add(
            ids=[f"{case_id}__chunk_{i}" for i in range(len(texts))],
            embeddings=[[1.0, 0.01 * i, 0.0] for i in range(len(texts))],
            documents=texts,
            metadatas=[{"case_id": case_id, "case_name": NAMES[case_id], "chunk_index": i, "court": "SC",
                        "date": "1996-12-18"} for i in range(len(texts))],
        )

    class Embedder:
        collection = coll

        async def similarity_search(self, query, n_results=20, where=None):
            return coll.query(query_embeddings=[[1.0, 0.0, 0.0]], n_results=min(n_results, coll.count()),
                              where=where, include=["documents", "metadatas", "distances"])

    lexical_index.invalidate()
    yield Embedder()
    lexical_index.invalidate()


class Reranker:
    async def rerank(self, query, documents, top_k=None):
        return [(i, 0.9) for i in range(len(documents))][:top_k]


def _cases(metas):
    return {m.get("case_id") for m in metas}


@pytest.mark.asyncio
async def test_without_a_scope_the_setup_would_leak(store):
    """Control: the private passages are the best match for the query, so
    the scoped tests below are meaningful."""
    rag = RAGPipeline()
    rag._embedder = store
    _, metas = await rag._retrieve_candidates("secret compensation illegal detention", "secret compensation", None)
    assert B_CASE in _cases(metas)


@pytest.mark.asyncio
@pytest.mark.parametrize("filters", [None, {"court": "SC"}])
async def test_chat_retrieval_dense_and_bm25_never_returns_another_users_upload(store, monkeypatch, filters):
    monkeypatch.setattr(settings, "HYBRID_SEARCH", True)
    rag = RAGPipeline(scope=SCOPE_A)
    rag._embedder = store
    docs, metas = await rag._retrieve_candidates("secret compensation illegal detention", "secret compensation", filters)
    assert docs and _cases(metas) <= SCOPE_A.case_ids
    assert not any("secret" in d for d in docs)


@pytest.mark.asyncio
async def test_a_user_with_nothing_readable_retrieves_nothing(store):
    rag = RAGPipeline(scope=Scope(user_id="x", case_ids=frozenset()))
    rag._embedder = store
    assert await rag._retrieve_candidates("compensation", "compensation", None) == ([], [])


@pytest.mark.asyncio
async def test_search_suggestions_and_similar_cases_are_scoped(store, monkeypatch):
    async def same(q, case_name=None):
        return q

    monkeypatch.setattr("app.services.ai.search_service.rewrite_query", same)
    svc = SearchService()
    svc._embedder, svc._reranker = store, Reranker()

    res = await svc.search("secret compensation illegal detention", top_k=10, scope=SCOPE_A)
    assert res.results and {r.case_id for r in res.results} <= SCOPE_A.case_ids

    # Prime the suggestion cache as B, then ask as A: B's case name never appears.
    assert NAMES[B_CASE] in await svc.get_suggestions("compensation", scope=SCOPE_B)
    assert NAMES[B_CASE] not in await svc.get_suggestions("compensation", scope=SCOPE_A)

    similar = await svc.find_similar_cases(CORPUS, NAMES[CORPUS], top_k=5, scope=SCOPE_A)
    assert {s["case_id"] for s in similar} <= SCOPE_A.case_ids - {CORPUS}


# ─── Cached answers never cross users ───────────────────────────────────────


class FakeCache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl=None):
        self.store[key] = value
        return True


@pytest.mark.asyncio
async def test_a_cached_answer_built_from_bs_upload_is_not_served_to_a(monkeypatch):
    from app.services.ai import rag_pipeline as rp

    cache = FakeCache()
    monkeypatch.setattr(rp, "cache", cache)
    question = "What compensation was ordered?"

    # B's answer, citing B's private passage, is in the cache under B's key.
    rag_b = RAGPipeline(scope=SCOPE_B)
    key_b = rag_b._cache_key(question, settings.TOP_K_RERANKED, None, rag_b.features.key(), scope=SCOPE_B.fingerprint)
    cache.store[key_b] = {"answer": "B SECRET ANSWER", "citations": [{
        "rank": 1, "case_id": B_CASE, "case_name": NAMES[B_CASE], "chunk_id": f"{B_CASE}__chunk_0",
        "content": PASSAGES[B_CASE][0], "similarity_score": 0.9}]}

    async def no_rewrite(self, query, case_name, history):
        return query, query

    async def nothing(self, query, rewritten, filters):
        return [], []

    monkeypatch.setattr(RAGPipeline, "_search_queries", no_rewrite)
    monkeypatch.setattr(RAGPipeline, "_retrieve_candidates", nothing)

    result_a = await RAGPipeline(scope=SCOPE_A).run(question)
    assert result_a.answer != "B SECRET ANSWER"
    assert all(c.case_id != B_CASE for c in result_a.citations)
    # B still gets B's cached answer (caching itself still works).
    assert (await RAGPipeline(scope=SCOPE_B).run(question)).answer == "B SECRET ANSWER"


# ─── Every judgment route: B's upload looks exactly like a missing one to A ──


def _case(case_id):
    return SimpleNamespace(
        id=uuid.uuid4(), case_id=case_id, case_name=NAMES.get(case_id, case_id), court="Supreme Court of India",
        judges=None, judgment_date=None, acts=None, decision_type=None, summary=None, headnotes=None,
        full_text="Judgment text.", citation_count=0, chunk_count=2, is_embedded=True, source_file=None,
        created_at="2026-10-06T00:00:00Z",
    )


class FakeDB:
    async def flush(self):
        pass

    async def commit(self):
        pass

    async def rollback(self):
        pass


@pytest.fixture
def api(monkeypatch):
    cases = {cid: _case(cid) for cid in (A_CASE, B_CASE, CORPUS)}
    looked_up: list[str] = []

    class FakeCaseService:
        def __init__(self, db):
            pass

        async def get_by_case_id(self, case_id):
            looked_up.append(case_id)
            return cases.get(case_id)

        get_summary_by_case_id = get_by_case_id

        async def get_db_id(self, case_id):
            looked_up.append(case_id)
            return cases[case_id].id if case_id in cases else None

        async def count_chunks(self, db_id, q=None):
            return 2

        async def delete_case(self, case):
            cases.pop(case.case_id, None)

    class NoRAG:
        def __init__(self, *a, **k):
            raise AssertionError("retrieval must not run for an unreadable judgment")

    from app.api.v1.endpoints import cases as cases_ep, chat, compare, ner, summary, temporal, timeline
    from app.api.v1.endpoints.auth import get_current_user
    from app.core.database import get_db
    from app.main import app

    for module in (cases_ep, chat, compare, ner, summary, temporal, timeline):
        monkeypatch.setattr(module, "CaseService", FakeCaseService)
    for module in (cases_ep, chat, compare):
        monkeypatch.setattr(module, "RAGPipeline", NoRAG, raising=False)
    monkeypatch.setattr("app.services.ai.rag_pipeline.RAGPipeline", NoRAG)

    state = {"user": A}

    async def _db():
        yield FakeDB()

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_user] = lambda: state["user"]
    yield SimpleNamespace(client=TestClient(app), state=state, looked_up=looked_up, cases=cases)
    app.dependency_overrides.clear()


ROUTES = [
    ("get", "/api/v1/cases/{id}", None),
    ("get", "/api/v1/cases/{id}/chunks", None),
    ("get", "/api/v1/cases/{id}/chunks/count", None),
    ("get", "/api/v1/cases/{id}/summary", None),
    ("get", "/api/v1/cases/{id}/chunks/0/vector", None),
    ("post", "/api/v1/cases/{id}/retrieve", {"question": "arrest safeguards"}),
    ("get", "/api/v1/cases/{id}/passages/0", None),
    ("get", "/api/v1/cases/{id}/file", None),
    ("get", "/api/v1/cases/{id}/similar", None),
    ("delete", "/api/v1/cases/{id}", None),
    ("get", "/api/v1/timeline/{id}", None),
    ("post", "/api/v1/summary/", {"case_id": "{id}"}),
    ("post", "/api/v1/ner/", {"case_id": "{id}"}),
    ("get", "/api/v1/temporal/{id}/graph", None),
    ("get", "/api/v1/temporal/{id}/events", None),
    ("post", "/api/v1/temporal/{id}/extract", None),
    ("post", "/api/v1/temporal/{id}/query", {"question": "When was the petitioner released?"}),
    ("post", "/api/v1/compare/", {"case_a": "{id}", "case_b": CORPUS}),
    ("post", "/api/v1/compare/", {"case_a": CORPUS, "case_b": "{id}"}),
    ("post", "/api/v1/chat/", {"message": "Summarise this judgment", "filters": {"case_id": "{id}"}}),
    ("post", "/api/v1/chat/stream", {"message": "Summarise this judgment", "filters": {"case_id": "{id}"}}),
]


def _call(client, method, path, body, case_id):
    url = path.replace("{id}", case_id)
    kwargs = {}
    if body is not None:
        kwargs["json"] = {k: (v.replace("{id}", case_id) if isinstance(v, str) else
                              {kk: vv.replace("{id}", case_id) for kk, vv in v.items()} if isinstance(v, dict) else v)
                          for k, v in body.items()}
    return getattr(client, method if method != "delete" else "delete")(url, **kwargs)


@pytest.mark.parametrize("method, path, body", ROUTES)
def test_another_users_upload_is_rejected_exactly_like_a_missing_judgment(api, method, path, body):
    private = _call(api.client, method, path, body, B_CASE)
    missing = _call(api.client, method, path, body, MISSING)
    assert private.status_code == 404
    assert (private.status_code, private.json()) == (missing.status_code, missing.json())
    # The private judgment was never even looked up.
    assert B_CASE not in api.looked_up


def test_administrators_cannot_read_private_uploads(api):
    api.state["user"] = ADMIN
    for method, path, body in ROUTES:
        if method == "delete":
            continue
        assert _call(api.client, method, path, body, B_CASE).status_code == 404, path


def test_the_owner_and_everyone_for_the_corpus_still_read_normally(api):
    api.state["user"] = B
    assert api.client.get(f"/api/v1/cases/{B_CASE}/summary").status_code == 200
    assert api.client.get(f"/api/v1/cases/{B_CASE}/chunks/count").json() == {"total": 2}
    api.state["user"] = A
    assert api.client.get(f"/api/v1/cases/{CORPUS}/summary").status_code == 200
    assert api.client.get(f"/api/v1/cases/{A_CASE}/summary").status_code == 200


def test_a_corpus_judgment_is_readable_but_not_deletable_by_a_member(api):
    assert api.client.delete(f"/api/v1/cases/{CORPUS}").status_code == 403


def test_published_upload_is_readable_by_another_user(api, monkeypatch):
    monkeypatch.setattr(settings, "PUBLIC_UPLOADER_IDS", str(B.id))
    assert api.client.get(f"/api/v1/cases/{B_CASE}/summary").status_code == 200
    # Published means readable, not deletable.
    assert api.client.delete(f"/api/v1/cases/{B_CASE}").status_code == 403


def test_bs_warmed_summary_and_timeline_caches_are_not_served_to_a(api, monkeypatch):
    from app.api.v1.endpoints import summary as summary_ep, timeline as timeline_ep
    from app.schemas.case import SummaryResponse, TimelineEvent

    cache = FakeCache()
    monkeypatch.setattr(summary_ep, "cache", cache)
    monkeypatch.setattr(timeline_ep, "cache", cache)

    async def summarise(self, case, summary_type, max_length):
        return SummaryResponse(case_id=case.case_id, case_name=case.case_name, summary="B SECRET SUMMARY",
                               summary_type=summary_type, generated_at="2026-12-04T00:00:00Z")

    async def timeline(self, case):
        self.total_chunks, self.failed_chunks = 1, 0
        return [TimelineEvent(date="1.1.80", event="B SECRET EVENT", description=None)]

    monkeypatch.setattr(summary_ep.SummaryService, "generate", summarise)
    monkeypatch.setattr(timeline_ep.TimelineService, "generate", timeline)

    api.state["user"] = B
    assert api.client.post("/api/v1/summary/", json={"case_id": B_CASE}).json()["summary"] == "B SECRET SUMMARY"
    assert api.client.get(f"/api/v1/timeline/{B_CASE}").json()[0]["event"] == "B SECRET EVENT"
    assert cache.store  # warmed

    api.state["user"] = A
    for r in (api.client.post("/api/v1/summary/", json={"case_id": B_CASE}), api.client.get(f"/api/v1/timeline/{B_CASE}")):
        assert r.status_code == 404 and "SECRET" not in r.text


@pytest.mark.readable_case_ids([A_CASE, CORPUS])
def test_every_chat_request_retrieves_within_the_callers_scope(api, monkeypatch):
    """The pipeline behind /chat is always built with the caller's scope."""
    from app.api.v1.endpoints import chat
    from app.schemas.chat import StreamChunk

    seen = []

    class RecordingRAG:
        _strip_invalid_citations = staticmethod(RAGPipeline._strip_invalid_citations)

        def __init__(self, scope=None):
            seen.append(scope)

        async def stream(self, **kwargs):
            yield StreamChunk(type="text", content="ok")

    class Conversations:
        def __init__(self, db):
            pass

        async def get(self, *a):
            return None

        async def create(self, payload, user_id):
            return SimpleNamespace(id=uuid.uuid4(), message_count=0)

        async def get_messages(self, *a, **k):
            return []

        async def add_message(self, *a, **k):
            return SimpleNamespace(id=uuid.uuid4())

        async def update(self, *a, **k):
            return None

    monkeypatch.setattr(chat, "RAGPipeline", RecordingRAG)
    monkeypatch.setattr(chat, "ConversationService", Conversations)

    class Session:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return FakeDB()

        async def __aexit__(self, *a):
            return False

    monkeypatch.setattr(chat, "AsyncSessionLocal", Session)
    with patch.object(access, "SCOPE_TTL_SECONDS", 0):
        r = api.client.post("/api/v1/chat/stream", json={"message": "What are the arrest safeguards?"})
    assert r.status_code == 200
    assert seen and all(s is not None and s.case_ids == {A_CASE, CORPUS} for s in seen)
