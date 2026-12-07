"""The SQL forms of the document-privacy rule, on real PostgreSQL
(services/legal/access.py; docs/security/PHASE_1_PRIVACY_AUDIT.md).

Users A and B each upload a judgment; a corpus judgment is shared; P is a
published uploader. Every query that lists, counts, aggregates or
de-duplicates judgments must see exactly what the user may read.
Runs only against the isolated test database (tests/conftest.py guard).
"""

import uuid
from datetime import date
from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import settings
from app.models.case import LegalCase
from app.models.search_log import SearchLog
from app.services.legal import access
from app.services.legal.access import retrieval_scope
from app.services.legal.analytics_service import AnalyticsService
from app.services.legal.case_service import CaseService

A = SimpleNamespace(id=uuid.UUID("aaaaaaaa-0000-4000-8000-000000000001"), is_admin=False)
B = SimpleNamespace(id=uuid.UUID("bbbbbbbb-0000-4000-8000-000000000002"), is_admin=False)
ADMIN = SimpleNamespace(id=uuid.UUID("cccccccc-0000-4000-8000-000000000003"), is_admin=True)
P = uuid.UUID("dddddddd-0000-4000-8000-000000000004")

A_CASE, B_CASE, PUB_CASE = f"upload_{A.id}_a1a1a1a1", f"upload_{B.id}_b2b2b2b2", f"upload_{P}_p3p3p3p3"
CORPUS = "sc-1996-dk-basu"
B_TEXT = "B's private judgment text."


@pytest.fixture
async def seeded(db):
    access.invalidate_scopes()
    db.add_all([
        LegalCase(case_id=A_CASE, case_name="A v. State", court="A Court", acts=["A Act"], judges=["Judge A"],
                  decision_type="a-type", judgment_date=date(2001, 1, 1), full_text="A's judgment text."),
        LegalCase(case_id=B_CASE, case_name="B Private v. State", court="B Secret Court", acts=["B Secret Act"],
                  judges=["Judge B"], decision_type="b-secret-type", judgment_date=date(1950, 1, 1),
                  full_text=B_TEXT, extra_metadata={"constitutional_provisions": ["Article 21"]}),
        LegalCase(case_id=PUB_CASE, case_name="Published v. State", court="Pub Court", acts=["Pub Act"],
                  judgment_date=date(2010, 1, 1), full_text="Published judgment text."),
        LegalCase(case_id=CORPUS, case_name="D.K. Basu v. State of West Bengal", court="Supreme Court of India",
                  acts=["Constitution of India"], judgment_date=date(1996, 12, 18), full_text="Corpus text.",
                  extra_metadata={"constitutional_provisions": ["Article 21"]}),
        SearchLog(user_id=None, query="someone else's search", latency_ms=5),
    ])
    await db.commit()
    yield db
    access.invalidate_scopes()


def _names(cases):
    return {c.case_id for c in cases}


@pytest.mark.asyncio
async def test_readable_case_ids(seeded, monkeypatch):
    assert (await retrieval_scope(seeded, A)).case_ids == {A_CASE, CORPUS}
    assert (await retrieval_scope(seeded, B)).case_ids == {B_CASE, CORPUS}
    assert (await retrieval_scope(seeded, ADMIN)).case_ids == {CORPUS}  # no read bypass
    access.invalidate_scopes()
    monkeypatch.setattr(settings, "PUBLIC_UPLOADER_IDS", str(P))
    assert (await retrieval_scope(seeded, A)).case_ids == {A_CASE, CORPUS, PUB_CASE}


@pytest.mark.asyncio
async def test_library_list_count_and_stats(seeded):
    svc = CaseService(seeded)
    assert _names(await svc.list_cases(visible_for=A)) == {A_CASE, CORPUS}
    assert await svc.count_cases(visible_for=A) == 2
    assert _names(await svc.list_cases(visible_for=A, q="Private")) == set()
    stats = await svc.get_stats(visible_for=A)
    assert stats["total_judgments"] == 2 and stats["earliest_judgment_date"] == date(1996, 12, 18)


@pytest.mark.asyncio
async def test_filter_options_exclude_other_users_uploads(seeded):
    opts = await CaseService(seeded).get_filter_options(visible_for=A)
    flat = {v for values in opts.values() for v in values}
    assert "A Court" in flat and "Supreme Court of India" in flat
    assert not flat & {"B Secret Court", "B Secret Act", "Judge B", "b-secret-type", "Pub Court"}


@pytest.mark.asyncio
async def test_analytics_dashboard_and_endpoints_are_scoped(seeded):
    svc = AnalyticsService(seeded)
    dash = await svc._dashboard_queries(A)
    assert dash["total_cases"] == 2 and dash["total_searches"] == 0  # A's own searches only
    text = str(dash)
    assert "B Secret" not in text and "b-secret-type" not in text
    assert (await svc._dashboard_queries(ADMIN))["total_searches"] == 1  # admins: all searches

    assert {t.name for t in await svc.get_top_acts(A)} == {"A Act", "Constitution of India"}
    assert {c.court for c in await svc.get_top_courts(A)} == {"A Court", "Supreme Court of India"}
    assert {t.year for t in await svc.get_case_trends(A, years=None)} == {1996, 2001}
    assert {d.decision_type for d in await svc.get_decision_type_stats(A)} == {"a-type"}


@pytest.mark.asyncio
async def test_analytics_insights_never_name_another_users_upload(seeded):
    from app.services.legal import analytics_service

    analytics_service._invalidate_corpus_cache()
    out_b = await AnalyticsService(seeded).get_insights(B, is_admin=False, scope_key="b")
    assert "B Private v. State" in out_b.model_dump_json()  # B sees their own
    out_a = await AnalyticsService(seeded).get_insights(A, is_admin=False, scope_key="a")
    body = out_a.model_dump_json()
    assert not out_a.errors, out_a.errors
    assert "B Private v. State" not in body and "B Secret" not in body
    assert out_a.total_cases == 2 and out_a.research.total_searches == 0


@pytest.mark.asyncio
async def test_upload_dedup_only_considers_readable_judgments(seeded, db_engine, monkeypatch):
    from app.core import database
    from app.services.ai.document_processor import DocumentProcessor

    monkeypatch.setattr(database, "AsyncSessionLocal", async_sessionmaker(bind=db_engine, expire_on_commit=False))
    # A uploads the same text as B's private judgment: not reported, A may add their copy.
    assert await DocumentProcessor.find_case_with_text(B_TEXT, str(A.id)) is None
    # B re-uploading their own judgment is still recognised as a duplicate.
    assert await DocumentProcessor.find_case_with_text(B_TEXT, str(B.id)) == (B_CASE, "B Private v. State")
    # A shared corpus judgment is a duplicate for everyone.
    assert (await DocumentProcessor.find_case_with_text("Corpus text.", str(A.id)))[0] == CORPUS
