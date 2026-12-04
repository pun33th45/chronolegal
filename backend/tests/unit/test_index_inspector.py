"""Index Inspector read-only endpoints: chunk search/count, case summary,
stored vectors, case-scoped retrieval, index facts. In-memory Chroma; the
database service is replaced. Nothing here writes."""

import hashlib
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import chromadb
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings

USER = SimpleNamespace(id=uuid.uuid4(), is_admin=False, is_active=True)
CASE_ID = "upload_x_abc"
DB_ID = uuid.uuid4()
VEC = [0.6, -0.8] + [0.0] * 766  # unit length, 768 dims


def _chunk(i, text):
    return SimpleNamespace(id=uuid.uuid4(), chunk_index=i, content=text, page_number=1 + i // 2,
                           start_char=0, end_char=len(text), chroma_id=f"{CASE_ID}__chunk_{i}")


CHUNKS = [_chunk(0, "Arrest memo shall be prepared"), _chunk(1, "Custodial violence is a crime"), _chunk(2, "The petition is allowed")]


@pytest.fixture
def env():
    collection = chromadb.EphemeralClient().get_or_create_collection(f"t_{uuid.uuid4().hex}", metadata={"hnsw:space": "cosine"})
    collection.add(ids=[f"{CASE_ID}__chunk_0", f"{CASE_ID}__chunk_1"], embeddings=[VEC, VEC[::-1]],
                   documents=["a", "b"], metadatas=[{"case_id": CASE_ID, "chunk_index": 0}, {"case_id": CASE_ID, "chunk_index": 1}])
    seen = {}

    class FakeCaseService:
        def __init__(self, db):
            pass

        async def get_db_id(self, case_id):
            return DB_ID if case_id == CASE_ID else None

        async def get_summary_by_case_id(self, case_id):
            if case_id != CASE_ID:
                return None
            return SimpleNamespace(id=DB_ID, case_id=CASE_ID, case_name="D.K. Basu v. State of West Bengal", court="Supreme Court of India",
                                   judges=None, judgment_date=None, acts=None, decision_type=None, summary=None, citation_count=0,
                                   chunk_count=3, is_embedded=True, source_file="dk.pdf", created_at="2026-10-08T00:00:00Z")

        async def get_chunks(self, db_id, page, page_size, q=None):
            seen["chunks_q"] = q
            rows = [c for c in CHUNKS if not q or q.lower() in c.content.lower()]
            return rows[(page - 1) * page_size: page * page_size]

        async def count_chunks(self, db_id, q=None):
            return len([c for c in CHUNKS if not q or q.lower() in c.content.lower()])

    from app.api.v1.endpoints.auth import get_current_user
    from app.core.database import get_db
    from app.main import app

    async def _db():
        yield None

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_user] = lambda: USER
    with patch("app.api.v1.endpoints.cases.CaseService", FakeCaseService), \
         patch("app.services.ai.embedding_service.get_collection", lambda: collection):
        yield SimpleNamespace(client=TestClient(app), seen=seen)
    app.dependency_overrides.clear()


def test_chunks_are_paginated_and_searchable(env):
    r = env.client.get(f"/api/v1/cases/{CASE_ID}/chunks", params={"page": 1, "page_size": 2})
    assert [c["chunk_index"] for c in r.json()] == [0, 1]
    r = env.client.get(f"/api/v1/cases/{CASE_ID}/chunks", params={"q": "custodial"})
    assert [c["chunk_index"] for c in r.json()] == [1] and env.seen["chunks_q"] == "custodial"
    assert env.client.get(f"/api/v1/cases/{CASE_ID}/chunks/count").json() == {"total": 3}
    assert env.client.get(f"/api/v1/cases/{CASE_ID}/chunks/count", params={"q": "petition"}).json() == {"total": 1}


def test_summary_has_metadata_but_no_full_text(env):
    body = env.client.get(f"/api/v1/cases/{CASE_ID}/summary").json()
    assert body["case_name"] == "D.K. Basu v. State of West Bengal" and body["chunk_count"] == 3
    assert "full_text" not in body


def test_vector_is_the_stored_embedding(env):
    body = env.client.get(f"/api/v1/cases/{CASE_ID}/chunks/0/vector").json()
    assert body["dimensions"] == 768
    assert body["values"][:2] == pytest.approx([0.6, -0.8])
    assert body["l2_norm"] == pytest.approx(1.0) and body["min"] == pytest.approx(-0.8)
    reversed_ = env.client.get(f"/api/v1/cases/{CASE_ID}/chunks/1/vector").json()["values"]
    assert reversed_[-2:] == pytest.approx([-0.8, 0.6])  # each chunk returns its own vector


@pytest.mark.parametrize("path", [f"/api/v1/cases/{CASE_ID}/chunks/2/vector", "/api/v1/cases/nope/chunks/0/vector", f"/api/v1/cases/{CASE_ID}/chunks/-1/vector"])
def test_missing_vectors_and_cases_are_404(env, path):
    assert env.client.get(path).status_code == 404


def test_inspector_endpoints_require_sign_in(env):
    from app.api.v1.endpoints.auth import get_current_user
    from app.main import app

    del app.dependency_overrides[get_current_user]
    for path in (f"/api/v1/cases/{CASE_ID}/chunks/0/vector", f"/api/v1/cases/{CASE_ID}/summary", "/api/v1/cases/index-info"):
        assert env.client.get(path).status_code == 401
    assert env.client.post(f"/api/v1/cases/{CASE_ID}/retrieve", json={"question": "arrest safeguards"}).status_code == 401


def test_retrieve_uses_the_existing_case_scoped_pipeline(env):
    evidence = AsyncMock(return_value=[("Arrest memo shall be prepared", {"chunk_index": 0, "page_number": 1}, 0.93)])
    with patch("app.services.ai.rag_pipeline.RAGPipeline._case_evidence", evidence):
        r = env.client.post(f"/api/v1/cases/{CASE_ID}/retrieve", json={"question": "What must the arrest memo contain?", "top_k": 3})
    body = r.json()
    assert r.status_code == 200 and body["threshold"] == settings.SIMILARITY_THRESHOLD
    assert body["results"] == [{"chunk_index": 0, "page_number": 1, "relevance": 0.93, "excerpt": "Arrest memo shall be prepared"}]
    args = evidence.await_args.args
    assert args == ("What must the arrest memo contain?", CASE_ID, "D.K. Basu v. State of West Bengal", 3)
    assert env.client.post(f"/api/v1/cases/{CASE_ID}/retrieve", json={"question": "x"}).status_code == 422


def test_index_info_is_admin_only(env):
    """Index-wide counts include every user's uploads (audit P-11)."""
    assert env.client.get("/api/v1/cases/index-info").status_code == 403


def test_index_info_reads_the_live_index(env):
    from app.api.v1.endpoints.auth import get_current_user
    from app.main import app

    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=uuid.uuid4(), is_admin=True, is_active=True)
    with patch("app.services.ai.index_info.embedding_model_identity", lambda: {"name": "m", "verified": "v"}):
        body = env.client.get("/api/v1/cases/index-info").json()
    assert body["embedding_dimensions"] == 768  # length of a stored vector
    assert body["distance_metric"] == "cosine" and body["total_vectors"] == 2
    assert body["evidence_threshold"] == settings.SIMILARITY_THRESHOLD
    assert body["reranker_model"] == settings.RERANKER_MODEL


def test_model_identity_is_verified_by_weights_hash(tmp_path, monkeypatch):
    from app.services.ai import index_info as ii

    (tmp_path / "pytorch_model.bin").write_bytes(b"weights")
    monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "legalbert")
    monkeypatch.setattr(settings, "EMBEDDING_MODEL", str(tmp_path))
    ii.embedding_model_identity.cache_clear()
    assert ii.embedding_model_identity()["name"] == tmp_path.name  # unknown weights: local name only
    ii.embedding_model_identity.cache_clear()
    monkeypatch.setitem(ii._KNOWN_WEIGHTS, hashlib.sha256(b"weights").hexdigest(), "org/known-model")
    assert ii.embedding_model_identity()["name"] == "org/known-model"
    ii.embedding_model_identity.cache_clear()
