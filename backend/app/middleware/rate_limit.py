"""Request rate limits (slowapi).

* Auth routes are limited per client IP (see endpoints/auth.py).
* Routes that call the LLM, run NLI verification or process uploads are
  limited per signed-in user (`user_or_ip`): one account cannot use up the
  shared LLM quota or the CPU for everyone else. FastAPI resolves
  authentication before the limit is checked, so requests without a valid
  session are rejected (401) without using anyone's allowance.

Client IP (`client_ip`): behind a reverse proxy the socket address is the
proxy's, so every client would share one bucket. With TRUSTED_PROXY_HOPS = n
(the number of proxies in front of the backend that each *append* the
address they received from to X-Forwarded-For), the client is the n-th
entry from the right. Entries further left were supplied by the client and
are ignored, so a forged X-Forwarded-For cannot change the key. Uvicorn's
own --forwarded-allow-ips="*" is deliberately not used: it takes the
leftmost (client-controlled) entry. With 0 (the default) the header is
ignored.

Counters live in process memory: correct for the single-worker deployment
(embedded Chroma requires --workers 1); they reset on restart and are never
shared between workers. Memory storage cannot fail, so there is no
fail-open or fail-closed case to configure.
"""

import ipaddress

from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.requests import Request

from app.core.config import settings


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


limiter = Limiter(key_func=client_ip)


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
    return limiter.limit(lambda: settings.RATE_LIMIT_LLM, key_func=user_or_ip)


def upload_limit():
    return limiter.limit(lambda: settings.RATE_LIMIT_UPLOAD, key_func=user_or_ip)


def verify_limit():
    return limiter.limit(lambda: settings.RATE_LIMIT_VERIFY, key_func=user_or_ip)
