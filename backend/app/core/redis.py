import asyncio
import json
import socket
import time
from typing import Any
from urllib.parse import urlparse

import redis.asyncio as aioredis
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError
from loguru import logger

from app.core.config import settings

_redis_client: aioredis.Redis | None = None


class SessionStoreUnavailable(RedisConnectionError):
    """Redis could not be used for a security-critical operation (refresh-token
    rotation or revocation). Callers must fail closed: the operation did not
    happen and must not be treated as if it had."""

# In-process fallback store, used only when Redis itself is unreachable (e.g.
# this dev/demo environment, which has no Redis service running at all). Without
# this, every cache.get()/set() silently no-ops on the connection error, so
# even an exact repeat question re-runs the full query-rewrite + embedding
# round trip every time. This never replaces Redis when Redis is actually
# reachable — it only kicks in on the same exception path that already logs
# "Cache get/set error" today, and it's a plain dict (not shared across
# processes/workers), which is fine for this single-process deployment.
_local_cache: dict[str, tuple[Any, float | None]] = {}


def _local_get(key: str) -> Any | None:
    entry = _local_cache.get(key)
    if entry is None:
        return None
    value, expires_at = entry
    if expires_at is not None and time.monotonic() > expires_at:
        del _local_cache[key]
        return None
    return value


def _local_set(key: str, value: Any, ttl: int | None) -> None:
    expires_at = time.monotonic() + ttl if ttl else None
    _local_cache[key] = (value, expires_at)


# Circuit breaker. Without it, every cache call re-attempts the connection
# when Redis is unreachable (e.g. this deployment, which runs no Redis): on
# Windows each failed attempt spends ~2.7s in DNS resolution before falling
# back, and a single research question makes several cache calls. After one
# connection failure Redis is skipped for _REDIS_RETRY_SECONDS and the
# in-process fallback is used directly; then one attempt is made again.
_REDIS_RETRY_SECONDS = 300.0
_redis_down_until = 0.0
_CONNECTION_ERRORS = (RedisConnectionError, RedisTimeoutError, OSError)


# Set at startup when REDIS_URL's host has no DNS entry (e.g. the default
# Docker service name "redis" on a machine without Docker). Then Redis is not
# tried on any request at all — a failed lookup costs ~2.7 s on Windows, and
# the 5-minute retry above put that on the first request after every window.
# watch_redis_host() re-checks in the background instead.
_host_unresolvable = False
REDIS_HOST_RECHECK_SECONDS = 1800.0


def _redis_available() -> bool:
    return not _host_unresolvable and time.monotonic() >= _redis_down_until


def _redis_host_port() -> tuple[str, int]:
    u = urlparse(settings.REDIS_URL)
    return u.hostname or "", u.port or 6379


async def redis_host_resolves(timeout: float = 10.0) -> bool:
    host, port = _redis_host_port()
    if not host:
        return False
    try:
        await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(host, port), timeout)
        return True
    except (socket.gaierror, OSError, asyncio.TimeoutError):
        return False


def mark_redis_host_unresolvable() -> None:
    """One clear warning at startup (only the host is named — the URL may
    carry a password); requests then use the in-process cache only."""
    global _host_unresolvable
    _host_unresolvable = True
    host, port = _redis_host_port()
    logger.warning(
        f"Redis host '{host}:{port}' does not resolve. Caching falls back to this "
        "process's memory and Redis is not tried on requests (re-checked in the "
        f"background every {int(REDIS_HOST_RECHECK_SECONDS // 60)} min). Fine for a "
        "single local process; production needs a reachable Redis — see "
        "docs/deployment.md, 'Redis'."
    )


async def watch_redis_host(interval: float = REDIS_HOST_RECHECK_SECONDS) -> None:
    """Background task: once the host resolves again, Redis is used again."""
    global _host_unresolvable, _redis_down_until
    while _host_unresolvable:
        await asyncio.sleep(interval)
        if await redis_host_resolves():
            _host_unresolvable = False
            _redis_down_until = 0.0
            logger.info("Redis host now resolves; using Redis again")


def _note_failure(exc: Exception) -> None:
    global _redis_down_until
    if isinstance(exc, _CONNECTION_ERRORS):
        if _redis_available():
            logger.warning(
                f"Redis unreachable ({exc}); using the in-process cache for "
                f"{int(_REDIS_RETRY_SECONDS)}s before retrying"
            )
        _redis_down_until = time.monotonic() + _REDIS_RETRY_SECONDS


def client_options(url: str | None = None) -> dict[str, Any]:
    """Connection settings shared by the async client below and the
    rate-limit storage. For a rediss:// URL: TLS with the certificate
    verified AND matched to the host name. redis-py 5 verifies the
    certificate but, by default, not the host name, which would accept any
    publicly trusted certificate (a man-in-the-middle's included)."""
    options: dict[str, Any] = {
        "socket_connect_timeout": settings.REDIS_CONNECT_TIMEOUT_SECONDS,
        "socket_timeout": settings.REDIS_SOCKET_TIMEOUT_SECONDS,
        # Ping a connection that has been idle this long before reusing it:
        # managed Redis services close idle connections.
        "health_check_interval": 30,
    }
    if (url or settings.REDIS_URL).lower().startswith("rediss://"):
        options["ssl_cert_reqs"] = "required"
        options["ssl_check_hostname"] = True
    return options


async def get_redis() -> aioredis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = aioredis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
            max_connections=20,
            **client_options(),
        )
    return _redis_client


async def _strict_client() -> aioredis.Redis:
    """The client for security-critical calls. Unlike the cache, these do
    not wait out the circuit breaker: a Redis that has recovered is used at
    once (each attempt is bounded by the timeouts above). Only a host that
    does not resolve at all (no Redis configured) fails immediately."""
    if _host_unresolvable:
        raise SessionStoreUnavailable("Redis host does not resolve")
    return await get_redis()


def _note_success() -> None:
    global _redis_down_until
    if _redis_down_until:
        _redis_down_until = 0.0
        logger.info("Redis reachable again; the cache uses it again")


async def close_redis() -> None:
    global _redis_client
    if _redis_client:
        await _redis_client.aclose()
        _redis_client = None


class CacheService:
    def __init__(self, prefix: str = "chronolegal") -> None:
        self.prefix = prefix
        self.default_ttl = settings.CACHE_TTL_SECONDS

    def _key(self, key: str) -> str:
        return f"{self.prefix}:{key}"

    async def get(self, key: str) -> Any | None:
        full_key = self._key(key)
        if not _redis_available():
            return _local_get(full_key)
        client = await get_redis()
        try:
            value = await client.get(full_key)
            return json.loads(value) if value else None
        except Exception as e:
            _note_failure(e)
            logger.debug(f"Cache get error for key={key}: {e} (using in-process fallback)")
            return _local_get(full_key)

    async def set(self, key: str, value: Any, ttl: int | None = None) -> bool:
        full_key = self._key(key)
        if not _redis_available():
            _local_set(full_key, value, ttl or self.default_ttl)
            return False
        client = await get_redis()
        try:
            serialized = json.dumps(value, default=str)
            await client.setex(full_key, ttl or self.default_ttl, serialized)
            return True
        except Exception as e:
            _note_failure(e)
            logger.debug(f"Cache set error for key={key}: {e} (using in-process fallback)")
            _local_set(full_key, value, ttl or self.default_ttl)
            return False

    async def delete(self, key: str) -> bool:
        _local_cache.pop(self._key(key), None)
        if not _redis_available():
            return True
        client = await get_redis()
        try:
            await client.delete(self._key(key))
            return True
        except Exception as e:
            _note_failure(e)
            logger.debug(f"Cache delete error for key={key}: {e}")
            return False

    async def delete_pattern(self, pattern: str) -> int:
        """`pattern` supports a single trailing `*` wildcard (e.g.
        "rag:*") — enough for every current caller, which just needs to
        invalidate a whole cache namespace (e.g. all cached RAG answers
        after a judgment is deleted, so a repeated exact question can't
        surface a stale pre-deletion answer for a case that no longer
        exists)."""
        prefix = self._key(pattern.rstrip("*"))
        matched = [k for k in _local_cache if k.startswith(prefix)]
        for k in matched:
            del _local_cache[k]
        if not _redis_available():
            return len(matched)
        client = await get_redis()
        try:
            keys = await client.keys(self._key(pattern))
            if keys:
                return await client.delete(*keys)
            return 0
        except Exception as e:
            _note_failure(e)
            logger.debug(f"Cache delete_pattern error: {e} (using in-process fallback)")
            return len(matched)

    async def exists(self, key: str) -> bool:
        full_key = self._key(key)
        if not _redis_available():
            return _local_get(full_key) is not None
        client = await get_redis()
        try:
            return bool(await client.exists(full_key))
        except Exception as e:
            _note_failure(e)
            return _local_get(full_key) is not None

    async def exists_strict(self, key: str) -> bool:
        """Like exists(), but never falls back: raises SessionStoreUnavailable
        when Redis cannot answer. Use only for security-critical checks."""
        client = await _strict_client()
        try:
            found = bool(await client.exists(self._key(key)))
        except Exception as e:
            _note_failure(e)
            raise SessionStoreUnavailable("Redis check failed") from e
        _note_success()
        return found

    async def set_strict(self, key: str, ttl: int, only_if_absent: bool = False) -> bool:
        """Set the key with a TTL in Redis only (never the in-process
        fallback). With only_if_absent it is one atomic SET NX: True if this
        call created the key, False if it already existed. Raises
        SessionStoreUnavailable when Redis cannot be written."""
        client = await _strict_client()
        try:
            created = await client.set(
                self._key(key), "1", ex=max(1, int(ttl)), nx=only_if_absent
            )
        except Exception as e:
            _note_failure(e)
            raise SessionStoreUnavailable("Redis write failed") from e
        _note_success()
        return bool(created)

    async def ping_strict(self) -> bool:
        """True if Redis answers; for the /health/redis check."""
        try:
            client = await _strict_client()
            await client.ping()
        except Exception as e:
            _note_failure(e)
            return False
        _note_success()
        return True

    async def increment(self, key: str, ttl: int | None = None) -> int:
        client = await get_redis()
        pipe = client.pipeline()
        full_key = self._key(key)
        pipe.incr(full_key)
        if ttl:
            pipe.expire(full_key, ttl)
        results = await pipe.execute()
        return results[0]


cache = CacheService()
