"""An unresolvable Redis host: one startup warning, never tried on a request,
re-enabled from the background once it resolves. Fakes only — no DNS."""

import socket

import pytest

from app.core import redis as r


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    monkeypatch.setattr(r, "_host_unresolvable", False)
    monkeypatch.setattr(r, "_redis_down_until", 0.0)
    r._local_cache.clear()
    yield
    r._local_cache.clear()


def _dns(monkeypatch, ok: bool):
    class Loop:
        async def getaddrinfo(self, host, port):
            if not ok:
                raise socket.gaierror(11001, "getaddrinfo failed")
            return [("ok",)]

    monkeypatch.setattr(r.asyncio, "get_running_loop", lambda: Loop())


@pytest.mark.asyncio
async def test_resolution_check(monkeypatch):
    _dns(monkeypatch, ok=False)
    assert await r.redis_host_resolves() is False
    _dns(monkeypatch, ok=True)
    assert await r.redis_host_resolves() is True


@pytest.mark.asyncio
async def test_unresolvable_host_one_warning_and_no_request_ever_tries_redis(monkeypatch):
    warnings = []
    monkeypatch.setattr(r.logger, "warning", lambda msg: warnings.append(msg))

    async def must_not_connect():
        raise AssertionError("a request tried Redis")

    monkeypatch.setattr(r, "get_redis", must_not_connect)
    r.mark_redis_host_unresolvable()

    assert len(warnings) == 1 and "does not resolve" in warnings[0] and "docs/deployment.md" in warnings[0]
    assert "redis_password" not in warnings[0]  # only host:port is named
    # Even after the 5-minute retry window would have passed:
    monkeypatch.setattr(r.time, "monotonic", lambda: 10**9)
    await r.cache.set("k", {"v": 1})
    assert await r.cache.get("k") == {"v": 1}  # served from the in-process store


@pytest.mark.asyncio
async def test_background_watch_re_enables_redis_once_it_resolves(monkeypatch):
    monkeypatch.setattr(r.logger, "warning", lambda msg: None)
    r.mark_redis_host_unresolvable()
    assert r._redis_available() is False
    _dns(monkeypatch, ok=True)

    async def no_sleep(_):
        return None

    monkeypatch.setattr(r.asyncio, "sleep", no_sleep)
    await r.watch_redis_host(interval=0)
    assert r._redis_available() is True
