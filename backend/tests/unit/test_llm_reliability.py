"""Regression tests for three runtime issues seen against the live app
(2026-12-02): timeline chunks failing with Groq 429s, the search query
rewrite timing out, and whether temporal analysis should attach to a
non-temporal question. Fakes only: no network, models or database."""

import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app.services.ai.search_service as ss
from app.core.config import settings
from app.core.exceptions import LLMRateLimitedError
from app.services.ai import llm_provider, timeline_service

_EVENT = '{"events": [{"date": "1983-08-01", "event": "Judgment delivered", "description": "d"}]}'


def _case(text):
    return SimpleNamespace(full_text=text, summary=None)


# ---------------------------------------------------------------------------
# 1. Groq 429 rate limits -> partial timelines
# ---------------------------------------------------------------------------


class _Groq429(Exception):
    status_code = 429


@pytest.mark.parametrize(
    "message, expected",
    [
        # Verbatim shapes from the 2026-12-02 server log.
        ("Rate limit reached ... Please try again in 17.055s. Need more tokens?", 17.055),
        ("Rate limit reached ... Please try again in 674.999999ms. Need more tokens?", 0.675),
        ("Please try again in 1m2.5s.", 62.5),
        ("429 tokens per minute", None),
    ],
)
def test_rate_limit_error_carries_the_providers_suggested_wait(message, expected):
    err = llm_provider._provider_error(_Groq429(message))
    assert isinstance(err, LLMRateLimitedError)
    if expected is None:
        assert err.retry_after is None
    else:
        assert err.retry_after == pytest.approx(expected, abs=1e-3)
    assert "wait about a minute" in err.message  # API message unchanged


def test_retry_after_header_wins_over_the_message():
    exc = _Groq429("Please try again in 17s")
    exc.response = SimpleNamespace(headers={"retry-after": "3"})
    assert llm_provider._provider_error(exc).retry_after == 3.0


async def test_timeline_limits_concurrent_llm_calls(monkeypatch):
    """The incident: every chunk was sent at once (~2,400 tokens each against
    Groq's 8,000 tokens/minute), so most of a long judgment's chunks failed."""
    state = {"now": 0, "peak": 0, "calls": 0}

    async def fake(prompt, system_prompt=None):
        state["calls"] += 1
        state["now"] += 1
        state["peak"] = max(state["peak"], state["now"])
        await asyncio.sleep(0.01)
        state["now"] -= 1
        return _EVENT

    monkeypatch.setattr(timeline_service, "generate_text", fake)
    monkeypatch.setattr(settings, "TIMELINE_MAX_CONCURRENCY", 2)
    svc = timeline_service.TimelineService()
    events = await svc.generate(_case("x" * 60000))  # 8 chunks
    assert state["calls"] == svc.total_chunks == 8
    assert state["peak"] == 2
    assert svc.failed_chunks == 0 and [e.event for e in events] == ["Judgment delivered"]


async def test_rate_limited_chunk_is_retried_after_the_suggested_wait(monkeypatch):
    calls, waits = {"n": 0}, []

    async def fake(prompt, system_prompt=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise LLMRateLimitedError(retry_after=17.055)
        return _EVENT

    async def fake_sleep(s):
        waits.append(s)

    monkeypatch.setattr(timeline_service, "generate_text", fake)
    monkeypatch.setattr(timeline_service, "_sleep", fake_sleep)
    svc = timeline_service.TimelineService()
    events = await svc.generate(_case("short judgment text"))
    assert [e.event for e in events] == ["Judgment delivered"]
    assert svc.failed_chunks == 0 and calls["n"] == 2
    assert waits == [pytest.approx(17.305)]


async def test_suggested_wait_is_capped(monkeypatch):
    waits = []
    seq = iter([LLMRateLimitedError(retry_after=600.0)])

    async def fake(prompt, system_prompt=None):
        exc = next(seq, None)
        if exc:
            raise exc
        return _EVENT

    async def fake_sleep(s):
        waits.append(s)

    monkeypatch.setattr(timeline_service, "generate_text", fake)
    monkeypatch.setattr(timeline_service, "_sleep", fake_sleep)
    monkeypatch.setattr(settings, "TIMELINE_RETRY_MAX_WAIT_SECONDS", 30.0)
    await timeline_service.TimelineService().generate(_case("text"))
    assert waits == [pytest.approx(30.25)]


async def test_chunk_that_stays_rate_limited_is_reported_as_partial(monkeypatch):
    """After the retries run out the other chunks' events are still returned,
    but the service records that the timeline is incomplete."""
    attempts: dict[str, int] = {}

    async def fake(prompt, system_prompt=None):
        key = "bad" if "BAD" in prompt else "good"
        attempts[key] = attempts.get(key, 0) + 1
        if key == "bad":
            raise LLMRateLimitedError(retry_after=1.0)
        return _EVENT

    async def fake_sleep(s):
        return None

    monkeypatch.setattr(timeline_service, "generate_text", fake)
    monkeypatch.setattr(timeline_service, "_sleep", fake_sleep)
    monkeypatch.setattr(settings, "TIMELINE_RATE_LIMIT_RETRIES", 3)
    svc = timeline_service.TimelineService()
    text = "a" * 8000 + "BAD" * 3000  # chunk 1 clean, later chunks contain BAD
    events = await svc.generate(_case(text))
    assert [e.event for e in events] == ["Judgment delivered"]
    assert attempts["bad"] == svc.failed_chunks * 4  # 1 try + 3 retries each
    assert 0 < svc.failed_chunks < svc.total_chunks


async def test_timeline_returns_partial_before_the_client_timeout(monkeypatch):
    """Found in the live re-test: with retries a rate-limited timeline took
    120 s, the frontend's request timeout. No retry wait or new chunk call
    may start once TIMELINE_TOTAL_BUDGET_SECONDS has passed."""
    waits = []

    async def fake(prompt, system_prompt=None):
        if "BAD" in prompt:
            raise LLMRateLimitedError(retry_after=20.0)
        return _EVENT

    async def fake_sleep(s):
        waits.append(s)

    monkeypatch.setattr(timeline_service, "generate_text", fake)
    monkeypatch.setattr(timeline_service, "_sleep", fake_sleep)
    monkeypatch.setattr(settings, "TIMELINE_TOTAL_BUDGET_SECONDS", 10.0)
    svc = timeline_service.TimelineService()
    events = await svc.generate(_case("a" * 8000 + "BAD" * 3000))
    assert waits == []  # a 20 s wait would overrun the 10 s budget: not started
    assert [e.event for e in events] == ["Judgment delivered"]
    assert 0 < svc.failed_chunks < svc.total_chunks


async def test_no_chunk_call_starts_after_the_budget(monkeypatch):
    calls = {"n": 0}

    async def fake(prompt, system_prompt=None):
        calls["n"] += 1
        return _EVENT

    monkeypatch.setattr(timeline_service, "generate_text", fake)
    monkeypatch.setattr(settings, "TIMELINE_TOTAL_BUDGET_SECONDS", 0.0)
    svc = timeline_service.TimelineService()
    with pytest.raises(Exception):
        await svc.generate(_case("x" * 30000))  # every chunk skipped -> reported as an error
    assert calls["n"] == 0


async def test_rate_limit_without_a_suggested_wait_fails_fast(monkeypatch):
    calls = {"n": 0}

    async def fake(prompt, system_prompt=None):
        calls["n"] += 1
        raise LLMRateLimitedError()

    monkeypatch.setattr(timeline_service, "generate_text", fake)
    with pytest.raises(LLMRateLimitedError):
        await timeline_service.TimelineService().generate(_case("text"))
    assert calls["n"] == 1


def test_timeline_endpoint_flags_a_partial_timeline(monkeypatch):
    from app.api.v1.endpoints import timeline as timeline_ep
    from app.api.v1.endpoints.auth import get_current_user
    from app.core.database import get_db
    from app.main import app

    class _Cases:
        def __init__(self, db):
            pass

        async def get_by_case_id(self, case_id):
            return _case("a" * 8000 + "BAD" * 3000)

    async def fake(prompt, system_prompt=None):
        if "BAD" in prompt:
            raise LLMRateLimitedError()
        return _EVENT

    async def _db():
        yield None

    monkeypatch.setattr(timeline_ep, "CaseService", _Cases)
    monkeypatch.setattr(timeline_service, "generate_text", fake)
    origin = settings.cors_origins_list[0]
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="u1", is_admin=False)
    app.dependency_overrides[get_db] = _db
    try:
        r = TestClient(app).get("/api/v1/timeline/c1", headers={"Origin": origin})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 200 and r.json()[0]["event"] == "Judgment delivered"
    failed, total = map(int, r.headers["x-timeline-incomplete"].split("/"))
    assert 0 < failed < total
    assert "x-timeline-incomplete" in r.headers.get("access-control-expose-headers", "").lower()


# ---------------------------------------------------------------------------
# 2. Query rewrite timeouts
# ---------------------------------------------------------------------------


async def test_timed_out_rewrite_finishes_in_background_for_the_cache(monkeypatch):
    """Before: the timed-out rewrite was cancelled, so its (already paid-for)
    result never reached the cache and a cold-slow query timed out again on
    every repeat. Now this search still uses the original query, but the
    rewrite completes and the next identical search uses it."""
    cache: dict[str, str] = {}

    async def rewrite(q, case_name=None):
        if q in cache:
            return cache[q]
        await asyncio.sleep(0.1)
        cache[q] = q + " expanded"
        return cache[q]

    monkeypatch.setattr(ss, "rewrite_query", rewrite)
    monkeypatch.setattr(settings, "QUERY_REWRITE_TIMEOUT_SECONDS", 0.02)
    monkeypatch.setattr(settings, "QUERY_REWRITE_BACKGROUND_SECONDS", 5.0)
    monkeypatch.setattr(ss, "REWRITE_STATS", {"searches": 0, "timeouts": 0, "errors": 0})

    assert await ss.SearchService._rewrite_or_original("arrest memo") == "arrest memo"
    assert ss.REWRITE_STATS["timeouts"] == 1
    await asyncio.sleep(0.2)
    assert cache == {"arrest memo": "arrest memo expanded"} and not ss._BACKGROUND_REWRITES
    assert await ss.SearchService._rewrite_or_original("arrest memo") == "arrest memo expanded"


async def test_background_rewrite_is_cancelled_after_its_budget(monkeypatch):
    finished = []

    async def never_returns(q, case_name=None):
        await asyncio.sleep(10)
        finished.append(q)

    monkeypatch.setattr(ss, "rewrite_query", never_returns)
    monkeypatch.setattr(settings, "QUERY_REWRITE_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr(settings, "QUERY_REWRITE_BACKGROUND_SECONDS", 0.05)
    assert await ss.SearchService._rewrite_or_original("q") == "q"
    assert len(ss._BACKGROUND_REWRITES) == 1
    await asyncio.sleep(0.15)
    assert not ss._BACKGROUND_REWRITES and finished == []


async def test_background_budget_zero_cancels_as_before(monkeypatch):
    started = asyncio.Event()

    async def slow(q, case_name=None):
        started.set()
        await asyncio.sleep(10)

    monkeypatch.setattr(ss, "rewrite_query", slow)
    monkeypatch.setattr(settings, "QUERY_REWRITE_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr(settings, "QUERY_REWRITE_BACKGROUND_SECONDS", 0)
    assert await ss.SearchService._rewrite_or_original("q") == "q"
    assert started.is_set() and not ss._BACKGROUND_REWRITES


async def test_startup_warmup_builds_the_llm_client(monkeypatch):
    """The first search after a restart no longer pays the LLM client's
    construction (~0.6 s measured) inside its 1.5 s rewrite budget."""
    from app import main
    from app.services.ai import embedding_service, reranker

    def boom():
        raise RuntimeError("no models in unit tests")

    built = []
    monkeypatch.setattr(embedding_service, "_get_embedding_model", boom)
    monkeypatch.setattr(reranker, "_get_cross_encoder", boom)
    monkeypatch.setattr(settings, "HYBRID_SEARCH", False)
    monkeypatch.setattr(llm_provider, "get_llm", lambda: built.append(True))
    await main._warmup_models()
    assert built == [True]


# ---------------------------------------------------------------------------
# 3. Temporal analysis on the arrest-safeguards question (confirmed: by design)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "question",
    [
        "What safeguards must police follow when arresting a person?",  # the live-test question
        "What must police do when they arrest someone?",
    ],
)
def test_a_conditional_when_mid_question_is_not_temporal(question):
    from app.services.temporal.reasoning import classify_intent

    assert classify_intent(question).kind is None


@pytest.mark.parametrize(
    "question, kind",
    [
        ("When was the accused arrested?", "WHEN"),
        ("What happened after the arrest?", "AFTER"),
        ("Was the FIR filed before the arrest?", "ORDER"),
    ],
)
def test_temporal_questions_are_still_recognised(question, kind):
    from app.services.temporal.reasoning import classify_intent

    assert classify_intent(question).kind == kind


async def test_temporal_analysis_attaches_only_for_temporal_questions(monkeypatch):
    from app.services.ai.rag_pipeline import PipelineFeatures, RAGPipeline
    from app.services.temporal import store as temporal_store

    built = []

    async def fake_get_or_build(case_id, collection, force=False):
        built.append(case_id)
        return {"events": [], "relations": [], "stats": {}}

    monkeypatch.setattr(temporal_store, "get_or_build", fake_get_or_build)
    rag = RAGPipeline(PipelineFeatures(temporal_graph=True, temporal_reasoning=True, verification=False))
    rag._embedder = SimpleNamespace(collection=None)
    top = [{"case_id": "dk_basu"}]

    assert await rag._temporal_analysis("What safeguards must police follow when arresting a person?", None, top) is None
    assert built == []  # no graph is even built for a non-temporal question
    result = await rag._temporal_analysis("What happened after the arrest?", None, top)
    assert result is not None and built == ["dk_basu"]
