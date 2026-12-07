"""Complete timelines and summaries are reused for the same judgment text.

Browser QA, 2026-12-04: a timeline makes several LLM calls, and under the
provider's rate limit one section failed and the timeline came back partial.
For a live demonstration the result of a complete run is kept, keyed by the
case and a hash of its text; a partial timeline is never cached."""

from datetime import datetime, timezone
from types import SimpleNamespace

from fastapi import Response

from app.api.v1.endpoints import summary as summary_ep
from app.api.v1.endpoints import timeline as timeline_ep
from app.schemas.case import SummaryRequest, SummaryResponse, TimelineEvent

USER = SimpleNamespace(id="5a7e2f10-0000-4000-8000-000000000001", is_admin=False)  # "c1" is a corpus id: readable


class FakeCache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl=None):
        self.store[key] = value
        return True


def case(text="Judgment text.", case_id="c1"):
    return SimpleNamespace(case_id=case_id, case_name="A v. B", full_text=text, summary=None, headnotes=None)


def patch_case(monkeypatch, module, the_case):
    async def get_by_case_id(self, case_id):
        return the_case

    monkeypatch.setattr(module.CaseService, "get_by_case_id", get_by_case_id)


def fake_timeline(monkeypatch, failed=0):
    calls = {"n": 0}

    async def generate(self, c):
        calls["n"] += 1
        self.total_chunks, self.failed_chunks = 3, failed
        return [TimelineEvent(date="3.6.68", event="Acquittal", description=None)]

    monkeypatch.setattr(timeline_ep.TimelineService, "generate", generate)
    return calls


async def test_complete_timeline_is_generated_once(monkeypatch):
    monkeypatch.setattr(timeline_ep, "cache", FakeCache())
    patch_case(monkeypatch, timeline_ep, case())
    calls = fake_timeline(monkeypatch)
    first = await timeline_ep.get_case_timeline("c1", Response(), USER, None)
    second = await timeline_ep.get_case_timeline("c1", Response(), USER, None)
    assert first == second and calls["n"] == 1


async def test_partial_timeline_is_flagged_and_not_cached(monkeypatch):
    monkeypatch.setattr(timeline_ep, "cache", FakeCache())
    patch_case(monkeypatch, timeline_ep, case())
    calls = fake_timeline(monkeypatch, failed=1)
    r = Response()
    await timeline_ep.get_case_timeline("c1", r, USER, None)
    await timeline_ep.get_case_timeline("c1", Response(), USER, None)
    assert r.headers["X-Timeline-Incomplete"] == "1/3" and calls["n"] == 2


async def test_changed_text_is_a_new_timeline(monkeypatch):
    assert timeline_ep.timeline_cache_key("c1", case("one")) != timeline_ep.timeline_cache_key("c1", case("two"))
    assert timeline_ep.timeline_cache_key("c1", case("one")) != timeline_ep.timeline_cache_key("c2", case("one"))


def fake_summary(monkeypatch, text="A summary."):
    calls = {"n": 0}

    async def generate(self, case, summary_type, max_length):
        calls["n"] += 1
        return SummaryResponse(case_id=case.case_id, case_name=case.case_name, summary_type=summary_type,
                               summary=text, generated_at=datetime.now(timezone.utc))

    monkeypatch.setattr(summary_ep.SummaryService, "generate", generate)
    return calls


async def test_summary_is_reused_per_type(monkeypatch):
    monkeypatch.setattr(summary_ep, "cache", FakeCache())
    patch_case(monkeypatch, summary_ep, case())
    calls = fake_summary(monkeypatch)
    req = SummaryRequest(case_id="c1", summary_type="concise")
    a = await summary_ep.generate_summary(req, USER, None)
    b = await summary_ep.generate_summary(req, USER, None)
    assert a.summary == b.summary and calls["n"] == 1
    await summary_ep.generate_summary(SummaryRequest(case_id="c1", summary_type="detailed"), USER, None)
    assert calls["n"] == 2


async def test_empty_summary_is_not_cached(monkeypatch):
    monkeypatch.setattr(summary_ep, "cache", FakeCache())
    patch_case(monkeypatch, summary_ep, case())
    calls = fake_summary(monkeypatch, text="  ")
    req = SummaryRequest(case_id="c1", summary_type="concise")
    await summary_ep.generate_summary(req, USER, None)
    await summary_ep.generate_summary(req, USER, None)
    assert calls["n"] == 2
