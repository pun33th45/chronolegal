"""Request rate limits (slowapi).

* Sign-in routes are limited per account (normalised email, or refresh
  token subject) with a coarse per-IP ceiling; registration and Google
  sign-in per client IP (see endpoints/auth.py and "Sign-in limits" below).
* Routes that call the LLM, run NLI verification or process uploads are
  limited per signed-in user (`user_or_ip`): one account cannot use up the
  shared LLM quota or the CPU for everyone else. FastAPI resolves
  authentication before the limit is checked, so requests without a valid
  session are rejected (401) without using anyone's allowance.
* All LLM routes draw on ONE budget per user (RATE_LIMIT_LLM, scope "llm"),
  not one budget per route. Keys name the endpoint, never the URL: with
  URL keys, GET /timeline/{case_id} had a separate allowance for every
  case, so changing the id multiplied the limit.

Client IP (`client_ip`): behind a reverse proxy the socket address is the
proxy's, so every client would share one bucket. With TRUSTED_PROXY_HOPS = n
(the number of proxies in front of the backend that each *append* the
address they received from to X-Forwarded-For), the client is the n-th
entry from the right. Entries further left were supplied by the client and
are ignored, so a forged X-Forwarded-For cannot change the key. Uvicorn's
own --forwarded-allow-ips="*" is deliberately not used: it takes the
leftmost (client-controlled) entry. With 0 (the default) the header is
ignored.

Storage (RATE_LIMIT_STORAGE):
* "memory" (default): counters in this process; correct for one worker,
  reset on restart.
* "redis": counters in REDIS_URL, shared by every worker and instance. The
  fixed-window counter is one atomic Lua script per hit (INCR + EXPIRE in
  the limits library), so concurrent requests cannot overshoot a limit.
  If Redis becomes unreachable, the *same* limits are enforced from this
  process's memory (never no limit) and slowapi logs a warning; Redis is
  re-checked with back-off and used again once it answers ("Rate limit
  storage recovered"). The deployment runs one process (embedded Chroma),
  so during an outage the limits are exactly as strict as with Redis; with
  N processes they would be at most N times looser, never absent. Failing
  closed instead would turn a Redis outage into a total outage, sign-in
  included, so it is not done.
* slowapi's storage client is synchronous. With Redis storage the check
  therefore runs in a worker thread (`_OffloadingLimiter`): a slow or
  unreachable Redis delays only the limited request, never the event loop
  that serves every other request and stream.

There is deliberately no SlowAPIMiddleware (app/main.py): it applies only
default/application-wide limits, which are not used, and while Redis is down
it would ping Redis synchronously on the event loop.
"""

import asyncio
import functools
import hashlib
import inspect
import ipaddress
import unicodedata

import anyio
from limits.storage import MemoryStorage
from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.requests import Request

from app.core.config import settings


class _OffloadingLimiter(Limiter):
    """slowapi's Limiter, except that for async endpoints the limit check
    runs in a worker thread when the counters are not in process memory.
    slowapi's own wrapper then sees the check as done and only calls the
    endpoint (it skips requests marked _rate_limiting_complete)."""

    def _offload(self, decorator):
        def wrap(func):
            checked = decorator(func)
            if isinstance(
                self._storage, MemoryStorage
            ) or not asyncio.iscoroutinefunction(func):
                return checked  # no I/O to offload
            params = list(inspect.signature(func).parameters)
            if "request" not in params:
                return checked
            idx = params.index("request")

            @functools.wraps(func)
            async def offloaded(*args, **kwargs):
                request = kwargs.get("request", args[idx] if len(args) > idx else None)
                if (
                    self.enabled
                    and self._auto_check
                    and isinstance(request, Request)
                    and not getattr(request.state, "_rate_limiting_complete", False)
                ):
                    await anyio.to_thread.run_sync(
                        self._check_request_limit, request, func, False
                    )
                    request.state._rate_limiting_complete = True
                return await checked(*args, **kwargs)

            return offloaded

        return wrap

    def limit(self, *args, **kwargs):
        return self._offload(super().limit(*args, **kwargs))

    def shared_limit(self, *args, **kwargs):
        return self._offload(super().shared_limit(*args, **kwargs))


def client_ip(request: Request) -> str:
    """The client address, taking TRUSTED_PROXY_HOPS proxies into account."""
    hops = settings.TRUSTED_PROXY_HOPS
    if hops > 0:
        entries = [
            e.strip()
            for h in request.headers.getlist("x-forwarded-for")
            for e in h.split(",")
            if e.strip()
        ]
        if len(entries) >= hops:
            candidate = entries[-hops]
            try:
                return str(ipaddress.ip_address(candidate))
            except ValueError:
                pass  # not an address our proxy would have written
    return get_remote_address(request)


def _storage_kwargs() -> dict:
    if settings.RATE_LIMIT_STORAGE != "redis":
        return {}
    from app.core.redis import client_options

    return {
        "storage_uri": settings.REDIS_URL,
        "storage_options": client_options(),
        # Same limits from process memory while Redis is unreachable.
        "in_memory_fallback_enabled": True,
    }


def build_limiter(**overrides) -> Limiter:
    """The application's limiter; overrides are for tests (e.g. a shared
    test Redis connection pool in storage_options)."""
    return _OffloadingLimiter(
        **{
            "key_func": client_ip,
            "key_style": "endpoint",  # never the URL: see the module docstring
            **_storage_kwargs(),
            **overrides,
        }
    )


def storage_status(lim: Limiter | None = None) -> str:
    """Storage in use: memory, redis, or memory (redis unreachable)."""
    lim = lim or limiter
    if settings.RATE_LIMIT_STORAGE != "redis":
        return "memory"
    return "memory (redis unreachable)" if lim._storage_dead else "redis"


limiter = build_limiter()


def user_or_ip(request: Request) -> str:
    """Rate-limit key: the user id of a valid bearer access token, else the
    client IP. The token's signature and expiry are verified; its credential
    stamp is not (authentication does that), so this never touches the
    database. A different header cannot move a user to another bucket: the
    key is the token's signed subject."""
    header = request.headers.get("authorization", "")
    if header[:7].lower() == "bearer ":
        from app.core.security import access_token_payload

        try:
            return "user:" + access_token_payload(header[7:].strip())["sub"]
        except ValueError:
            pass
    return "ip:" + client_ip(request)


def llm_limit():
    # One budget for all LLM routes together, per user.
    return limiter.shared_limit(
        lambda: settings.RATE_LIMIT_LLM, scope="llm", key_func=user_or_ip
    )


def upload_limit():
    return limiter.limit(lambda: settings.RATE_LIMIT_UPLOAD, key_func=user_or_ip)


def verify_limit():
    return limiter.limit(lambda: settings.RATE_LIMIT_VERIFY, key_func=user_or_ip)


# -- Sign-in limits keyed by account ------------------------------------------
#
# Behind nginx (and Tailscale Funnel, which reaches nginx through Docker's
# port mapping) every visitor can appear to come from the same address, so a
# per-IP login limit is shared by everyone: one person mistyping a password
# could lock out a whole room. Brute force is therefore limited per ACCOUNT
# (the normalised email, or the signed subject of a refresh token), and the
# per-IP limits on these routes are only coarse abuse ceilings.
#
# slowapi key functions are synchronous and cannot read the request body, so
# a route dependency (`login_account`, `login_form_account`,
# `refresh_account`) reads the body FastAPI has already received and cached
# on the Request, and stores the key in request.state. FastAPI resolves
# dependencies before slowapi's wrapper checks the limits, so `account_key`
# then finds it. The limit is applied by slowapi itself, so storage, the
# Redis -> memory fallback and the 429 handler are exactly those of every
# other limit. Requests whose body does not validate are rejected (422)
# before the endpoint runs: they never check a password.

ACCOUNT_STATE_ATTR = "rate_limit_account"


def account_key_for(identifier) -> str:
    """Rate-limit key for an account identifier (email). Case, surrounding
    whitespace and Unicode compatibility forms are normalised, so variants
    of one address share one bucket. The address is hashed: rate-limit keys
    live in Redis and need not contain personal data."""
    if not isinstance(identifier, str) or not identifier.strip():
        return "acct:invalid"
    norm = unicodedata.normalize("NFKC", identifier).strip().lower()
    return "acct:" + hashlib.sha256(norm.encode("utf-8")).hexdigest()[:32]


def account_key(request: Request) -> str:
    # "acct:unknown" only if a route forgot its dependency: still limited.
    return getattr(request.state, ACCOUNT_STATE_ATTR, None) or "acct:unknown"


async def _json_body(request: Request):
    try:
        return await request.json()  # cached by Starlette; FastAPI read it already
    except Exception:
        return None


async def login_account(request: Request) -> None:
    """Dependency for JSON login: account key from the "email" field."""
    body = await _json_body(request)
    email = body.get("email") if isinstance(body, dict) else None
    setattr(request.state, ACCOUNT_STATE_ATTR, account_key_for(email))


async def login_form_account(request: Request) -> None:
    """Dependency for the OAuth2 form login: account key from "username"."""
    try:
        username = (await request.form()).get("username")  # cached by Starlette
    except Exception:
        username = None
    setattr(request.state, ACCOUNT_STATE_ATTR, account_key_for(username))


async def refresh_account(request: Request) -> None:
    """Dependency for /auth/refresh: the user id of a refresh token whose
    signature and expiry are valid (so nobody can spend another user's
    allowance). Tokens that do not verify share one bucket per client IP;
    they are rejected with 401 anyway."""
    from app.core.security import refresh_token_claims

    body = await _json_body(request)
    token = body.get("refresh_token") if isinstance(body, dict) else None
    key = "refresh-invalid:" + client_ip(request)
    if isinstance(token, str):
        try:
            key = "user:" + str(refresh_token_claims(token)["sub"])
        except Exception:
            pass
    setattr(request.state, ACCOUNT_STATE_ATTR, key)


def _account_and_ip_limits(account_setting: str, ip_setting: str, lim):
    # Two slowapi limits on one route: both are evaluated together in one
    # check (same endpoint scope, different keys). Limit strings are read
    # from settings at request time.
    lim = lim or limiter

    def decorate(func):
        func = lim.limit(
            lambda: getattr(settings, account_setting), key_func=account_key
        )(func)
        return lim.limit(lambda: getattr(settings, ip_setting))(func)

    return decorate


def login_limits(lim: Limiter | None = None):
    """Per-account limit plus the per-IP ceiling, for the login routes. The
    route must also depend on `login_account` / `login_form_account`."""
    return _account_and_ip_limits("RATE_LIMIT_LOGIN_ACCOUNT", "RATE_LIMIT_LOGIN_IP", lim)


def refresh_limits(lim: Limiter | None = None):
    """Per-user limit plus the per-IP ceiling for /auth/refresh (with the
    `refresh_account` dependency)."""
    return _account_and_ip_limits(
        "RATE_LIMIT_REFRESH_ACCOUNT", "RATE_LIMIT_REFRESH_IP", lim
    )
