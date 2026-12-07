"""The Search page's Date From / Date To filters are applied.

Browser QA, 2026-12-04: the filters were sent by the UI but never applied
(Chroma compares only numbers and passage dates are ISO strings), so a
1983 judgment still appeared with "Date From 2000-01-01". Fakes only."""

from datetime import date

import pytest

import app.services.ai.search_service as ss
from app.schemas.search import SearchFilters
from app.services.ai.search_service import SearchService, _within_dates

DATES = {"a": "1983-08-01", "b": "1996-12-18", "c": "2014-07-02", "d": None}


class FakeEmbedder:
    async def similarity_search(self, query, n_results=20, where=None):
        ids = list(DATES)
        return {
            "ids": [ids],
            "documents": [[f"passage {i}" for i in ids]],
            "metadatas": [[{"case_id": f"case_{i}", "case_name": i, "chunk_index": 0, "date": DATES[i]} for i in ids]],
            "distances": [[0.1, 0.2, 0.3, 0.4]],
        }


class FakeReranker:
    async def rerank(self, query, documents, top_k=None):
        return [(i, 0.9 - i * 0.1) for i in range(len(documents))][:top_k]


async def run(filters):
    svc = SearchService()
    svc._embedder, svc._reranker = FakeEmbedder(), FakeReranker()
    res = await svc.search("arrest", filters=filters, top_k=10)
    return sorted(r.case_name for r in res.results)


@pytest.fixture(autouse=True)
def no_rewrite(monkeypatch):
    async def same(q, case_name=None):
        return q

    monkeypatch.setattr(ss, "rewrite_query", same)


@pytest.mark.asyncio
async def test_no_date_filter_changes_nothing():
    assert await run(None) == ["a", "b", "c", "d"]
    assert await run(SearchFilters(court="Supreme Court of India")) == ["a", "b", "c", "d"]


@pytest.mark.asyncio
@pytest.mark.parametrize("lo, hi, expected", [
    (date(1990, 1, 1), None, ["b", "c"]),
    (None, date(1990, 1, 1), ["a"]),
    (date(1990, 1, 1), date(2000, 12, 31), ["b"]),
    (date(1983, 8, 1), date(1983, 8, 1), ["a"]),  # bounds are inclusive
    (date(2020, 1, 1), None, []),
])
async def test_date_range_keeps_only_judgments_inside_it(lo, hi, expected):
    assert await run(SearchFilters(date_from=lo, date_to=hi)) == expected


def test_unreadable_dates_are_left_out_only_when_filtering():
    docs, metas, dists = ["x", "y"], [{"date": "unknown"}, {"date": "1979-02-12"}], [0.1, 0.2]
    assert _within_dates(docs, metas, dists, None) == (docs, metas, dists)
    assert _within_dates(docs, metas, dists, SearchFilters(date_to=date(1980, 1, 1))) == (["y"], [metas[1]], [0.2])
