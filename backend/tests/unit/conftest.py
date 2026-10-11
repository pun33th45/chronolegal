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

    async def set(self, key, value, *args, **kwargs):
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
