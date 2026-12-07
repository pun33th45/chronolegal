"""GET /analytics/insights: outcome categories, provision concepts, the
overlap graph, one SQL statement per request, the corpus cache, and the
admin-only System block. Fakes only — no database."""

import json
import uuid
from types import SimpleNamespace

import pytest

from app.api.v1.endpoints import analytics as analytics_endpoint
from app.services.legal import analytics_service, filter_cache
from app.services.legal.analytics_insights import (
    ALLOWED,
    DIRECTIONS,
    DISMISSED,
    OTHER,
    PARTLY_ALLOWED,
    classify_outcome,
    corpus_insights,
    provision_label,
)
from app.services.legal.analytics_service import AnalyticsService

ARNESH = {
    "id": "a1", "name": "Arnesh Kumar v. State of Bihar", "decision_type": "Appeal allowed",
    "outcome": "Appeal allowed; directions issued on arrests under Section 41 CrPC", "has_directions": True,
    "sections": ["Section 41 CrPC (incl. 41(1)(b), 41A)", "Section 498A IPC", "Section 57 CrPC"],
    "articles": ["Article 21", "Article 22 (incl. 22(2))"],
}
DK_BASU = {
    "id": "d1", "name": "D.K. Basu v. State of West Bengal", "decision_type": None,
    "outcome": "11 requirements issued, to be followed in all cases of arrest or detention", "has_directions": True,
    "sections": ["Section 41 CrPC", "Section 330 IPC"],
    "articles": ["Article 21", "Article 22 (incl. 22(1))", "Article 32"],
}


# ─── Outcome categories ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "decision_type, outcome, has_directions, expected",
    [
        ("Appeal allowed", None, False, ALLOWED),
        ("Appeal allowed", "Appeal allowed; 8 directions issued", True, ALLOWED),
        ("Appeal partly allowed", None, False, PARTLY_ALLOWED),
        (None, "Appeal allowed in part; sentence reduced", False, PARTLY_ALLOWED),
        ("Writ petition dismissed", None, False, DISMISSED),
        (None, "The appeal is dismissed", False, DISMISSED),
        ("Writ petition disposed of", "Appeal allowed", False, DIRECTIONS),  # the court's disposition wins
        # D.K. Basu: a writ petition with arrest guidelines and no allowed/dismissed line.
        (None, "11 requirements issued, to be followed in all cases of arrest or detention", True, DIRECTIONS),
        (None, "Guidelines issued on custodial arrests", False, DIRECTIONS),
        (None, None, True, DIRECTIONS),
        (None, None, False, OTHER),
        (None, "Matter remanded to the High Court", False, OTHER),
    ],
)
def test_classify_outcome(decision_type, outcome, has_directions, expected):
    assert classify_outcome(decision_type, outcome, has_directions) == expected


def test_every_case_classified_and_shares_sum_to_100():
    cases = [ARNESH, DK_BASU, {"id": "x", "name": "X", "decision_type": None, "outcome": None}]
    out = corpus_insights(cases)["outcomes"]
    assert {o["category"] for o in out} == {ALLOWED, DIRECTIONS, OTHER}
    assert sum(o["count"] for o in out) == 3
    assert abs(sum(o["percentage"] for o in out) - 100) < 0.5
    assert "Not recorded" not in {o["category"] for o in out}


def test_real_judgments_end_to_end():
    """From the judgment text, through the stored fields, to the categories
    and the shared provisions the Analytics page shows."""
    from pathlib import Path

    from app.services.ai.case_metadata import extract_case_metadata

    fix = Path(__file__).parent / "fixtures"

    def stored(cid, name, file):
        m = extract_case_metadata((fix / file).read_text(encoding="utf-8"))
        # what apply_case_metadata writes (LLM unavailable -> deterministic outcome)
        return {
            "id": cid, "name": name, "decision_type": m.disposition, "outcome": m.outcome,
            "has_directions": m.directions is not None,
            "sections": m.provisions, "articles": m.constitutional_provisions,
        }

    arnesh = stored("a", "Arnesh Kumar v. State of Bihar", "arnesh_kumar_2014.txt")
    basu = stored("b", "D.K. Basu v. State of West Bengal", "dk_basu_1996.txt")
    assert classify_outcome(arnesh["decision_type"], arnesh["outcome"], arnesh["has_directions"]) == ALLOWED
    assert classify_outcome(basu["decision_type"], basu["outcome"], basu["has_directions"]) == DIRECTIONS
    # ...and with the outcome summary missing, the directions alone still classify it.
    assert classify_outcome(None, None, basu["has_directions"]) == DIRECTIONS

    ins = corpus_insights([arnesh, basu])
    assert [(o["category"], o["percentage"]) for o in ins["outcomes"]] == [(ALLOWED, 50.0), (DIRECTIONS, 50.0)]
    shared = {s["name"] for s in ins["provision_graph"]["shared"]}
    assert {"Section 41 CrPC", "Article 22"} <= shared


# ─── Concepts ───────────────────────────────────────────────────────────────


def test_provision_label_drops_subclause_note():
    assert provision_label("Section 41 CrPC (incl. 41(1)(b), 41A)") == "Section 41 CrPC"
    assert provision_label("Article 22 (incl. 22(1), 22(2), …)") == "Article 22"
    assert provision_label("  Article  21 ") == "Article 21"


def test_concepts_count_judgments_not_mentions():
    ins = corpus_insights([ARNESH, DK_BASU])
    articles = {a["name"]: a["count"] for a in ins["top_articles"]}
    assert articles == {"Article 21": 2, "Article 22": 2, "Article 32": 1}
    provisions = {p["name"]: p["count"] for p in ins["top_provisions"]}
    assert provisions["Section 41 CrPC"] == 2
    assert provisions["Section 498A IPC"] == 1
    assert ins["top_concepts"][0]["count"] == 2
    assert corpus_insights([])["top_concepts"] == []


# ─── Overlap graph ──────────────────────────────────────────────────────────


def test_graph_links_judgments_through_shared_provisions():
    g = corpus_insights([ARNESH, DK_BASU])["provision_graph"]
    ids = {n["id"]: n for n in g["nodes"]}
    assert ids["case:a1"]["type"] == "case" and ids["case:a1"]["case_id"] == "a1"
    assert ids["prov:Section 41 CrPC"]["shared"] is True
    assert ids["prov:Article 22"]["type"] == "article"
    assert ids["prov:Section 330 IPC"]["shared"] is False
    links = {(link["source"], link["target"]) for link in g["links"]}
    assert ("case:a1", "prov:Section 41 CrPC") in links and ("case:d1", "prov:Section 41 CrPC") in links
    assert {s["name"] for s in g["shared"]} == {"Section 41 CrPC", "Article 21", "Article 22"}
    # every link points at a node
    assert all(s in ids and t in ids for s, t in links)


def test_graph_skips_judgments_without_provisions():
    g = corpus_insights([ARNESH, {"id": "z", "name": "Bare", "sections": [], "articles": None}])["provision_graph"]
    assert "case:z" not in {n["id"] for n in g["nodes"]}


# ─── Service: one statement, cache, System block ────────────────────────────


class FakeResult:
    def __init__(self, row):
        self._row = row

    def mappings(self):
        return self

    def one(self):
        return self._row


class FakeDB:
    """`fail_on`: statements containing this text raise, like a broken query."""

    def __init__(self, row, fail_on: str | None = None):
        self.row, self.statements, self.fail_on, self.rollbacks = row, [], fail_on, 0

    async def rollback(self):
        self.rollbacks += 1

    async def execute(self, stmt, params=None):
        self.statements.append(str(stmt))
        if self.fail_on and self.fail_on in str(stmt):
            raise RuntimeError("simulated query failure")
        return FakeResult(self.row)


def _row():
    def ref(c):
        return [c["id"], c["name"], c["decision_type"], c["outcome"], c["sections"], c["articles"], c["has_directions"]]

    return {
        "total_searches": 5, "avg_latency": 812.4, "p95_latency": 1900.0,
        "searches_by_day": json.dumps([["2026-10-10", 3, 700.0], ["2026-10-11", 2, None]]),
        "my_top_queries": [["section 41 crpc arrest", 2]],
        "total_users": 9,
        "total_cases": 2, "cases_without_court": 0, "cases_without_date": 0, "courts_count": 1,
        "statutes_referenced": 3,
        "top_acts": [["Code of Criminal Procedure, 1973", 2]],
        "top_courts": [["Supreme Court of India", 2]],
        "case_trends": [[1996, 1], [2014, 1]],
        "case_refs": json.dumps([ref(ARNESH), ref(DK_BASU)]),
    }


class CountingEmbedder:
    calls = 0

    async def get_collection_count(self):
        CountingEmbedder.calls += 1
        return 2345


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    filter_cache.invalidate()
    CountingEmbedder.calls = 0
    monkeypatch.setattr(analytics_service, "EmbeddingService", CountingEmbedder)
    yield
    filter_cache.invalidate()


@pytest.mark.asyncio
async def test_insights_one_statement_and_corpus_cached():
    db = FakeDB(_row())
    first = await AnalyticsService(db).get_insights(uuid.uuid4(), is_admin=False, scope_key="k")
    assert len(db.statements) == 1 and "case_refs" in db.statements[0]
    assert (first.year_from, first.year_to) == (1996, 2014)
    assert first.research.avg_latency_ms == 812.4
    assert first.research.by_day[1].avg_latency_ms is None
    assert {o.category for o in first.outcomes} == {ALLOWED, DIRECTIONS}

    await AnalyticsService(db).get_insights(uuid.uuid4(), is_admin=False, scope_key="k")
    assert len(db.statements) == 2 and "case_refs" not in db.statements[1]  # corpus served from cache

    filter_cache.invalidate()  # an upload/delete committed
    await AnalyticsService(db).get_insights(uuid.uuid4(), is_admin=False, scope_key="k")
    assert "case_refs" in db.statements[2]


@pytest.mark.asyncio
async def test_system_block_is_admin_only():
    user = await AnalyticsService(FakeDB(_row())).get_insights(uuid.uuid4(), is_admin=False, scope_key="k")
    assert user.system is None
    assert CountingEmbedder.calls == 0  # indexed chunks not even counted for non-admins
    dumped = user.model_dump()
    assert "indexed_chunks" not in json.dumps(dumped) and "total_users" not in dumped

    admin = await AnalyticsService(FakeDB(_row())).get_insights(uuid.uuid4(), is_admin=True, scope_key="k")
    assert admin.system.indexed_chunks == 2345 and admin.system.total_users == 9


@pytest.mark.asyncio
async def test_endpoint_uses_the_callers_admin_flag():
    member = SimpleNamespace(id=uuid.uuid4(), is_admin=False)
    admin = SimpleNamespace(id=uuid.uuid4(), is_admin=True)
    assert (await analytics_endpoint.get_analytics_insights(current_user=member, db=FakeDB(_row()))).system is None
    assert (await analytics_endpoint.get_analytics_insights(current_user=admin, db=FakeDB(_row()))).system is not None


# ─── Non-admin access and partial failures ──────────────────────────────────

ALL_CORPUS_FIELDS = (
    "total_cases", "courts_count", "year_from", "year_to", "statutes_referenced", "case_trends", "top_courts",
    "outcomes", "top_acts", "top_articles", "top_provisions", "top_concepts", "provision_graph",
)


@pytest.mark.asyncio
async def test_non_admin_gets_every_section():
    member = SimpleNamespace(id=uuid.uuid4(), is_admin=False)
    out = await analytics_endpoint.get_analytics_insights(current_user=member, db=FakeDB(_row()))
    assert out.errors == []
    for field in ALL_CORPUS_FIELDS:
        assert getattr(out, field) is not None, field
    assert out.research is not None and out.research.total_searches == 5
    assert out.system is None  # the only admin-only section
    graph_cases = {n.label for n in out.provision_graph.nodes if n.type == "case"}
    assert graph_cases == {ARNESH["name"], DK_BASU["name"]}
    assert out.provision_graph.shared  # linked by shared provisions


@pytest.mark.asyncio
async def test_one_failing_section_does_not_break_the_response(monkeypatch):
    def boom(cases, **kw):
        raise ValueError("bad provision data")

    monkeypatch.setattr(analytics_service, "provision_graph", boom)
    db = FakeDB(_row())
    out = await AnalyticsService(db).get_insights(uuid.uuid4(), is_admin=False, scope_key="k")
    assert out.errors == ["provision_graph"]
    assert db.rollbacks == 0  # a section-building failure needs no rollback
    assert out.provision_graph is None
    assert out.total_cases == 2 and out.outcomes and out.top_acts and out.top_concepts and out.research
    # A partial corpus is never cached: the next request recomputes it.
    await AnalyticsService(db).get_insights(uuid.uuid4(), is_admin=False, scope_key="k")
    assert "case_refs" in db.statements[-1]


@pytest.mark.asyncio
async def test_one_bad_value_fails_only_its_section():
    row = _row()
    row["top_courts"] = [[None, 2]]  # a court name that can't be serialised
    out = await AnalyticsService(FakeDB(row)).get_insights(uuid.uuid4(), is_admin=False, scope_key="k")
    assert out.errors == ["courts"]
    assert out.top_courts is None and out.case_trends and out.top_acts and out.provision_graph


@pytest.mark.asyncio
async def test_failed_corpus_query_keeps_research_and_rolls_back():
    db = FakeDB(_row(), fail_on="case_refs")
    out = await AnalyticsService(db).get_insights(uuid.uuid4(), is_admin=False, scope_key="k")
    # combined failed -> activity alone (ok) -> corpus alone (failed); each
    # failure is rolled back so the next statement can run.
    assert len(db.statements) == 3 and db.rollbacks == 2
    assert out.research is not None and out.research.total_searches == 5
    assert set(out.errors) == set(AnalyticsService._CORPUS_SECTIONS)
    assert out.total_cases is None and out.provision_graph is None


@pytest.mark.asyncio
async def test_failed_activity_query_keeps_corpus():
    out = await AnalyticsService(FakeDB(_row(), fail_on="search_logs")).get_insights(uuid.uuid4(), is_admin=True, scope_key="k")
    assert out.research is None and out.system is None
    assert set(out.errors) == {"research", "system"}
    assert out.total_cases == 2 and out.provision_graph is not None


@pytest.mark.asyncio
async def test_admin_chunk_count_failure_only_fails_system(monkeypatch):
    class Broken:
        async def get_collection_count(self):
            raise RuntimeError("chroma unavailable")

    monkeypatch.setattr(analytics_service, "EmbeddingService", Broken)
    out = await AnalyticsService(FakeDB(_row())).get_insights(uuid.uuid4(), is_admin=True, scope_key="k")
    assert out.errors == ["system"] and out.system is None
    assert out.research is not None and out.total_cases == 2
