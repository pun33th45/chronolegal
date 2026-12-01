"""LLM provider failures are reported, never disguised as empty results.

Groq's free tier allows 8,000 tokens per minute. When it refuses a request,
the API must answer 429 with a "wait and retry" message (with CORS headers, so
the browser can read it) — not an unhandled 500, an empty entity list, or an
empty timeline. Fakes only: no network, models or database."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.core.exceptions import AppException, LLMError, LLMRateLimitedError
from app.services.ai import llm_provider, ner_service, timeline_service


class _RateLimit(Exception):
    status_code = 429


class RateLimitError(Exception):  # the provider SDKs' class name
    pass


class _FakeLLM:
    def __init__(self, exc):
        self.exc = exc

    async def ainvoke(self, messages):
        raise self.exc

    async def astream(self, messages):
        raise self.exc
        yield  # pragma: no cover


@pytest.mark.parametrize("exc", [_RateLimit("429 tokens per minute"), RateLimitError("slow down")])
async def test_provider_rate_limit_becomes_a_clear_429(monkeypatch, exc):
    monkeypatch.setattr(llm_provider, "get_llm", lambda: _FakeLLM(exc))
    with pytest.raises(LLMRateLimitedError) as e:
        await llm_provider.generate_text("q")
    assert e.value.status_code == 429 and "wait about a minute" in e.value.message
    with pytest.raises(LLMRateLimitedError):
        async for _ in llm_provider.stream_text("q"):
            pass


async def test_other_provider_failures_become_a_503_without_provider_details(monkeypatch):
    monkeypatch.setattr(llm_provider, "get_llm", lambda: _FakeLLM(RuntimeError("secret upstream detail")))
    with pytest.raises(LLMError) as e:
        await llm_provider.generate_text("q")
    assert e.value.status_code == 503 and "secret" not in e.value.message


async def test_ner_failure_is_raised_not_returned_as_no_entities(monkeypatch):
    monkeypatch.setattr(ner_service, "generate_text", AsyncMock(side_effect=LLMRateLimitedError()))
    with pytest.raises(LLMRateLimitedError):
        await ner_service.NERService().extract("judgment text")
    monkeypatch.setattr(ner_service, "generate_text", AsyncMock(side_effect=ValueError("bad json")))
    with pytest.raises(LLMError):
        await ner_service.NERService().extract("judgment text")


def _case(text):
    return SimpleNamespace(full_text=text, summary=None)


async def test_timeline_raises_when_every_chunk_failed(monkeypatch):
    monkeypatch.setattr(timeline_service, "generate_text", AsyncMock(side_effect=LLMRateLimitedError()))
    with pytest.raises(LLMRateLimitedError):
        await timeline_service.TimelineService().generate(_case("x" * 30000))


async def test_timeline_keeps_events_from_the_chunks_that_succeeded(monkeypatch):
    calls = {"n": 0}

    async def flaky(prompt, system_prompt=None):
        calls["n"] += 1
        if calls["n"] % 2 == 0:
            raise LLMRateLimitedError()
        return '{"events": [{"date": "1983-08-01", "event": "Judgment delivered", "description": "d"}]}'

    monkeypatch.setattr(timeline_service, "generate_text", flaky)
    events = await timeline_service.TimelineService().generate(_case("x" * 30000))
    assert calls["n"] >= 2 and [e.event for e in events] == ["Judgment delivered"]


def test_rate_limited_summary_reaches_the_browser_as_429_with_cors(monkeypatch):
    """The real app: AppException is handled inside the CORS middleware, so the
    browser can read the 429 and its message (an unhandled 500 could not)."""
    from app.api.v1.endpoints import summary as summary_ep
    from app.api.v1.endpoints.auth import get_current_user
    from app.core.config import settings
    from app.core.database import get_db
    from app.main import app

    origin = settings.CORS_ORIGINS[0] if isinstance(settings.CORS_ORIGINS, list) else str(settings.CORS_ORIGINS).split(",")[0]

    class _Cases:
        def __init__(self, db):
            pass

        async def get_by_case_id(self, case_id):
            return _case("judgment text")

    class _Summary:
        async def generate(self, **kw):
            raise LLMRateLimitedError()

    monkeypatch.setattr(summary_ep, "CaseService", _Cases)
    monkeypatch.setattr(summary_ep, "SummaryService", _Summary)

    async def _db():
        yield None

    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="u1", is_admin=False)
    app.dependency_overrides[get_db] = _db
    try:
        r = TestClient(app).post("/api/v1/summary/", json={"case_id": "c1", "summary_type": "concise", "max_length": 200},
                                 headers={"Origin": origin})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 429
    assert "wait about a minute" in r.json()["detail"]
    assert r.headers.get("access-control-allow-origin") == origin
    assert issubclass(LLMRateLimitedError, AppException)
