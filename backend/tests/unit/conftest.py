"""Unit tests never talk to a real Redis.

Endpoints such as DELETE /cases/{id} invalidate the answer cache with
cache.delete_pattern("rag:*"), which issues KEYS + DEL. Without this, a unit
test would send those commands to whatever REDIS_URL resolved to. Every unit
test gets its own in-memory stand-in instead; tests that need specific Redis
behaviour (e.g. test_redis_breaker.py) still monkeypatch get_redis themselves.
"""

import fnmatch

import pytest

from app.core import redis as redis_module


class _InMemoryRedis:
    """The handful of redis.asyncio calls CacheService makes, kept per test."""

    def __init__(self):
        self.store: dict[str, str] = {}

    async def get(self, key):
        return self.store.get(key)

    async def setex(self, key, ttl, value):
        self.store[key] = value
        return True

    async def set(self, key, value, *args, nx=False, **kwargs):
        if nx and key in self.store:
            return None  # Redis SET NX on an existing key
        self.store[key] = value
        return True

    async def exists(self, *keys):
        return sum(1 for k in keys if k in self.store)

    async def delete(self, *keys):
        return sum(1 for k in keys if self.store.pop(k, None) is not None)

    async def keys(self, pattern="*"):
        return [k for k in self.store if fnmatch.fnmatchcase(k, pattern)]

    async def incr(self, key):
        self.store[key] = str(int(self.store.get(key, "0")) + 1)
        return int(self.store[key])

    async def expire(self, key, ttl):
        return key in self.store

    async def ping(self):
        return True

    async def aclose(self):
        return None

    close = aclose


@pytest.fixture(autouse=True)
def _no_real_redis(monkeypatch):
    fake = _InMemoryRedis()

    async def fake_get_redis():
        return fake

    monkeypatch.setattr(redis_module, "get_redis", fake_get_redis)
    monkeypatch.setattr(redis_module, "_redis_client", None)
    monkeypatch.setattr(redis_module, "_redis_down_until", 0.0)
    return fake


@pytest.fixture(autouse=True)
def _research_extensions_off(monkeypatch, tmp_path):
    """The temporal-reasoning and claim-verification stages are off by
    default in unit tests, so the existing tests keep testing the baseline
    pipeline they were written for; tests of the extensions turn them on
    explicitly. Graphs never touch the real temporal_data directory, and
    the NLI model is never downloaded/loaded in unit tests."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "TEMPORAL_REASONING_ENABLED", False)
    monkeypatch.setattr(settings, "CLAIM_VERIFICATION_ENABLED", False)
    monkeypatch.setattr(settings, "VERIFIER_USE_NLI", False)
    monkeypatch.setattr(settings, "TEMPORAL_DATA_DIR", str(tmp_path / "temporal_data"))


@pytest.fixture(autouse=True)
def _scope_without_a_database(request, monkeypatch):
    """Endpoints compute the caller's retrieval scope (the case ids they may
    read) from Postgres; unit tests have no database. By default every
    readable-id lookup returns the case ids in `request.node`'s
    `readable_case_ids` marker (none if absent), and the per-user scope
    cache starts empty. Tests marked `real_scope` use the real lookup."""
    from app.services.legal import access

    access.invalidate_scopes()
    if request.node.get_closest_marker("real_scope"):
        yield
        access.invalidate_scopes()
        return
    marker = request.node.get_closest_marker("readable_case_ids")
    ids = frozenset(marker.args[0]) if marker else frozenset()

    async def fake_ids(db, user):
        return ids

    monkeypatch.setattr(access, "_readable_case_ids", fake_ids)
    yield
    access.invalidate_scopes()


@pytest.fixture(autouse=True)
def _cited_judgments_exist(request, monkeypatch):
    """Reading chat history checks which cited judgments still exist
    (access.hidden_message_ids); unit tests have no database. By default every
    cited judgment exists, except the ids in a `deleted_case_ids` marker.
    Tests marked `real_scope` use the real lookup."""
    from app.services.legal import access

    if request.node.get_closest_marker("real_scope"):
        return
    marker = request.node.get_closest_marker("deleted_case_ids")
    deleted = frozenset(marker.args[0]) if marker else frozenset()

    async def fake_existing(db, case_ids):
        return frozenset(case_ids) - deleted

    monkeypatch.setattr(access, "_existing_case_ids", fake_existing)
