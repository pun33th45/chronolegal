"""The dashboard's endpoints answer in ONE SQL statement each — every extra
round trip costs ~0.45 s to Supabase from this backend. Fakes only — no
database."""

import json
import uuid
from types import SimpleNamespace

import pytest

from app.services.legal.analytics_service import AnalyticsService
from app.services.legal.case_service import CaseService


class FakeResult:
    def __init__(self, row):
        self._row = row

    def mappings(self):
        return self

    def one(self):
        return self._row


class FakeDB:
    def __init__(self, row):
        self.row, self.statements = row, []

    async def execute(self, stmt, params=None):
        self.statements.append(str(stmt))
        return FakeResult(self.row)


@pytest.mark.asyncio
async def test_filter_options_one_statement_and_null_arrays():
    db = FakeDB({"courts": ["Supreme Court of India"], "judges": None, "acts": ["IPC"], "decision_types": []})
    got = await CaseService(db).get_filter_options(visible_for=uuid.uuid4())
    assert got == {"courts": ["Supreme Court of India"], "judges": [], "acts": ["IPC"], "decision_types": []}
    assert len(db.statements) == 1


@pytest.mark.asyncio
async def test_dashboard_one_statement(monkeypatch):
    row = {
        "total_cases": 4, "total_users": 2, "total_searches": 9, "cases_without_court": 1,
        "cases_without_date": 0, "avg_text_length": 1200.5, "avg_latency": None,
        "top_acts": json.dumps([["IPC", 3]]),  # asyncpg hands json back as text
        "top_courts": [["Supreme Court of India", 3]],
        "top_judges": [], "top_keywords": [],
        "case_trends": [[1996, 2], [2014, 1]],
        "decision_types": [["Allowed", 1]],
    }

    class FakeEmbedder:
        async def get_collection_count(self):
            return 251

    monkeypatch.setattr("app.services.legal.analytics_service.EmbeddingService", FakeEmbedder)
    db = FakeDB(row)
    d = await AnalyticsService(db).get_dashboard(SimpleNamespace(id=uuid.uuid4(), is_admin=False))
    assert len(db.statements) == 1
    assert d.total_cases == 4 and d.total_embeddings == 251 and d.avg_search_latency_ms == 0.0
    assert [(t.name, t.count) for t in d.top_acts] == [("IPC", 3)]
    assert [(c.court, c.count, c.percentage) for c in d.top_courts] == [("Supreme Court of India", 3, 75.0)]
    assert [(t.year, t.count) for t in d.case_trends] == [(1996, 2), (2014, 1)]
    assert [(t.decision_type, t.percentage) for t in d.decision_types] == [("Allowed", 25.0)]
