"""HTTP layer of /temporal/* and /verify/ through the real FastAPI app:
routing, auth, validation, status codes and the response shape the frontend
client (frontend/src/services/api.ts, types/index.ts) reads. Database and
vector store are faked; extraction, reasoning and verification are real."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

CASE = "case-http"
CHUNKS = [
    "The complainant lodged a complaint on 10 January 2010 at the police station.",
    "The appellant was arrested on 15 January 2010. He was released on bail on 20 February 2010.",
]


class FakeCollection:
    def get(self, where=None, include=None, ids=None):
        if where and where.get("case_id") != CASE:
            return {"documents": [], "metadatas": []}
        return {"documents": CHUNKS, "metadatas": [{"case_id": CASE, "case_name": "R v. S", "chunk_index": i}
                                                    for i in range(len(CHUNKS))]}


async def _no_db():
    yield None


@pytest.fixture
def client(monkeypatch):
    from app.api.v1.endpoints import auth, temporal
    from app.core.database import get_db
    from app.main import app
    from app.services.legal.case_service import CaseService

    async def get_summary(self, case_id):
        return SimpleNamespace(case_id=case_id) if case_id in (CASE, "no-passages") else None

    monkeypatch.setattr(CaseService, "get_summary_by_case_id", get_summary)
    monkeypatch.setattr("app.services.ai.embedding_service.get_collection", lambda: FakeCollection())
    app.dependency_overrides[auth.get_current_user] = lambda: SimpleNamespace(id="u1")
    app.dependency_overrides[get_db] = _no_db
    assert temporal.router  # imported
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_graph_shape_matches_the_frontend_type(client):
    r = client.get(f"/api/v1/temporal/{CASE}/graph")
    assert r.status_code == 200
    doc = r.json()
    # keys of TemporalGraph in frontend/src/types/index.ts
    assert {"schema_version", "extractor_version", "case_id", "case_name", "events", "relations",
            "contradictions", "graph", "stats"} <= set(doc)
    ev = doc["events"][0]
    assert {"event_id", "event_type", "event_label", "event_description", "event_date", "date_precision",
            "temporal_expression", "entities", "source_document", "source_passage", "confidence",
            "narrative_scope", "doc_position", "cue"} <= set(ev)
    assert {"chunk_id", "chunk_index", "sentence"} <= set(ev["source_passage"])


def test_events_extract_and_query(client):
    assert client.get(f"/api/v1/temporal/{CASE}/events").json()["case_id"] == CASE
    assert client.post(f"/api/v1/temporal/{CASE}/extract").status_code == 200
    r = client.post(f"/api/v1/temporal/{CASE}/query", json={"question": "How many days between the arrest and the release?"})
    assert r.status_code == 200
    body = r.json()
    assert body["gap"]["days"] == 36 and body["status"] == "answered"
    assert {"intent", "anchors", "events", "undetermined", "relation", "gap", "contradictions", "explanation",
            "evidence_chunk_ids"} <= set(body)


def test_query_answers_court_and_cited_case_questions_from_the_graph(client):
    r = client.post(f"/api/v1/temporal/{CASE}/query", json={"question": "Which court passed the order?"})
    assert r.status_code == 200
    body = r.json()
    assert body["intent"]["kind"] == "COURT"
    # Same answer shape as chronology answers; no court is stated in these passages, so none is invented.
    assert {"intent", "anchors", "events", "undetermined", "explanation", "evidence_chunk_ids"} <= set(body)
    assert body["events"] == []
    r = client.post(f"/api/v1/temporal/{CASE}/query", json={"question": "Which cases are referred to in this judgment?"})
    assert r.json()["intent"]["kind"] == "CITED" and r.json()["status"] == "answered_empty"


def test_errors(client):
    assert client.get("/api/v1/temporal/unknown/graph").status_code == 404
    assert client.get("/api/v1/temporal/no-passages/graph").status_code == 409
    assert client.post(f"/api/v1/temporal/{CASE}/query", json={"question": "a"}).status_code == 422


def test_auth_is_required():
    from app.main import app

    app.dependency_overrides.clear()
    c = TestClient(app)
    assert c.get(f"/api/v1/temporal/{CASE}/graph").status_code in (401, 403)
    assert c.post("/api/v1/verify/", json={"answer": "x", "passages": [{"doc_number": 1, "text": "y"}]}).status_code in (401, 403)


def test_verify_endpoint(client):
    r = client.post("/api/v1/verify/", json={
        "answer": "The appellant was arrested on 15 January 2010 [1]. He was hanged in 2013 [1].",
        "passages": [{"doc_number": 1, "text": CHUNKS[1], "case_id": CASE, "chunk_id": f"{CASE}__chunk_1"}],
        "use_nli": False,
    })
    assert r.status_code == 200
    body = r.json()
    assert [c["verification_status"] for c in body["claims"]] == ["SUPPORTED", "UNSUPPORTED"]
    assert {"claim_type", "citation_correct", "document_reference", "confidence", "scores"} <= set(body["claims"][0])
    assert "hanged" not in body["verified_answer"]


@pytest.mark.asyncio
async def test_upload_hook_builds_a_graph_from_the_chunkers_own_output(tmp_path, monkeypatch):
    """document_processor passes LegalChunker's (text, meta) pairs straight to
    the store after indexing; that format must work without the vector store."""
    from pathlib import Path

    from app.core.config import settings
    from app.services.ai.chunker import LegalChunker
    from app.services.temporal import store

    monkeypatch.setattr(settings, "TEMPORAL_DATA_DIR", str(tmp_path))
    text = (Path(__file__).parent / "fixtures" / "dk_basu_1996.txt").read_text(encoding="utf-8")
    chunks = LegalChunker().chunk_legal(text, {"case_id": "upload_x", "case_name": "D.K. Basu"})
    graph = await store.get_or_build("upload_x", chunks=list(chunks), force=True)
    assert graph["stats"]["events"] > 0
    assert (tmp_path / "upload_x.json").exists()
    judgment = [e for e in graph["events"] if e["event_type"] == "JUDGMENT_DELIVERED"]
    assert judgment and judgment[0]["event_date"] == "1996-12-18"
    assert all(e["source_passage"]["chunk_id"].startswith("upload_x__chunk_") for e in graph["events"])
