"""Per-user rate limits on expensive routes (master plan A3).

The test suite disables the shared limiter (tests/conftest.py); these tests
switch it on, with low limits, and restore it afterwards."""

import uuid

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.api.v1.endpoints.auth import get_current_user
from app.core.config import settings
from app.core.security import create_access_token
from app.middleware import rate_limit
from app.middleware.rate_limit import client_ip, limiter, user_or_ip


def _request(headers=None, client=("203.0.113.7", 5000)):
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/",
        "query_string": b"",
        "headers": [
            (k.lower().encode(), v.encode()) for k, v in (headers or {}).items()
        ],
        "client": client,
    }
    return Request(scope)


def test_key_is_the_user_for_a_valid_token_and_the_ip_otherwise():
    uid = str(uuid.uuid4())
    token = create_access_token(uid)
    assert user_or_ip(_request({"Authorization": f"Bearer {token}"})) == f"user:{uid}"
    assert (
        user_or_ip(_request({"Authorization": "Bearer not-a-jwt"})) == "ip:203.0.113.7"
    )
    assert user_or_ip(_request()) == "ip:203.0.113.7"


def test_every_expensive_route_is_limited():
    limited = {name.rsplit(".", 1)[-1] for name in limiter._dynamic_route_limits}
    assert {
        "chat",
        "chat_stream",
        "generate_summary",
        "compare_cases",
        "get_case_timeline",
        "extract",
        "extract_entities",
        "verify",
        "upload_document",
    } <= limited


@pytest.fixture
def limited_client(monkeypatch):
    from app.main import app

    class U:
        id = uuid.uuid4()
        is_active = True
        is_admin = False

    app.dependency_overrides[get_current_user] = lambda: U()
    monkeypatch.setattr(settings, "RATE_LIMIT_VERIFY", "2/minute")
    limiter.reset()
    limiter.enabled = True
    try:
        yield TestClient(app, base_url="http://localhost:8000")
    finally:
        limiter.enabled = False
        limiter.reset()
        app.dependency_overrides.pop(get_current_user, None)


def _verify(client, token):
    return client.post(
        "/api/v1/verify/",
        json={
            "answer": "The State was ordered to pay compensation.",
            "passages": [
                {"doc_number": 1, "text": "The State was ordered to pay compensation."}
            ],
            "use_nli": False,  # lexical check: no model download
        },
        headers={"Authorization": f"Bearer {token}"},
    )


def test_one_user_hitting_the_limit_does_not_block_another(limited_client):
    a, b = create_access_token(str(uuid.uuid4())), create_access_token(
        str(uuid.uuid4())
    )
    assert [_verify(limited_client, a).status_code for _ in range(2)] == [200, 200]
    over = _verify(limited_client, a)
    assert over.status_code == 429
    assert over.json() == {"detail": "Rate limit exceeded. Please slow down."}
    assert _verify(limited_client, b).status_code == 200


def test_limits_come_from_settings():
    assert rate_limit.settings is settings
    for name in ("RATE_LIMIT_LLM", "RATE_LIMIT_UPLOAD", "RATE_LIMIT_VERIFY"):
        count, _, period = getattr(settings, name).partition("/")
        assert int(count) > 0 and period in {"second", "minute", "hour", "day"}


# -- Client IP behind a proxy (A3) -------------------------------------------

PROXY = ("10.0.0.2", 443)  # the socket peer is the reverse proxy


def test_forwarded_header_is_ignored_without_trusted_proxies(monkeypatch):
    monkeypatch.setattr(settings, "TRUSTED_PROXY_HOPS", 0)
    r = _request({"X-Forwarded-For": "198.51.100.9"}, client=PROXY)
    assert client_ip(r) == "10.0.0.2"


def test_client_cannot_choose_its_address_behind_one_proxy(monkeypatch):
    """nginx appends the address it saw; anything to its left was sent by
    the client and must not affect the key."""
    monkeypatch.setattr(settings, "TRUSTED_PROXY_HOPS", 1)
    honest = _request({"X-Forwarded-For": "203.0.113.7"}, client=PROXY)
    forged = _request(
        {"X-Forwarded-For": "1.2.3.4, 5.6.7.8, 203.0.113.7"}, client=PROXY
    )
    assert client_ip(honest) == client_ip(forged) == "203.0.113.7"
    assert user_or_ip(forged) == "ip:203.0.113.7"


def test_two_proxies_take_the_second_entry_from_the_right(monkeypatch):
    monkeypatch.setattr(settings, "TRUSTED_PROXY_HOPS", 2)
    r = _request({"X-Forwarded-For": "9.9.9.9, 203.0.113.7, 10.0.0.5"}, client=PROXY)
    assert client_ip(r) == "203.0.113.7"


@pytest.mark.parametrize("header", [None, "", "not-an-ip", "203.0.113.7, <script>"])
def test_missing_or_malformed_header_falls_back_to_the_peer(monkeypatch, header):
    monkeypatch.setattr(settings, "TRUSTED_PROXY_HOPS", 1)
    headers = {} if header is None else {"X-Forwarded-For": header}
    assert client_ip(_request(headers, client=PROXY)) == "10.0.0.2"


def test_too_few_entries_fall_back_to_the_peer(monkeypatch):
    monkeypatch.setattr(settings, "TRUSTED_PROXY_HOPS", 2)
    r = _request({"X-Forwarded-For": "203.0.113.7"}, client=PROXY)
    assert client_ip(r) == "10.0.0.2"


def test_forged_header_cannot_escape_the_limit(monkeypatch):
    """End to end: anonymous clients rotating a forged X-Forwarded-For
    prefix still share one bucket."""
    from app.main import app

    monkeypatch.setattr(settings, "TRUSTED_PROXY_HOPS", 1)
    monkeypatch.setattr(settings, "RATE_LIMIT_VERIFY", "2/minute")

    class U:
        id = uuid.uuid4()
        is_active = True
        is_admin = False

    app.dependency_overrides[get_current_user] = lambda: U()
    limiter.reset()
    limiter.enabled = True
    try:
        client = TestClient(app, base_url="http://localhost:8000")
        codes = [
            client.post(
                "/api/v1/verify/",
                json={
                    "answer": "x",
                    "passages": [{"doc_number": 1, "text": "x"}],
                    "use_nli": False,
                },
                headers={"X-Forwarded-For": f"192.0.2.{i}, 203.0.113.7"},
            ).status_code
            for i in range(3)
        ]
    finally:
        limiter.enabled = False
        limiter.reset()
        app.dependency_overrides.pop(get_current_user, None)
    assert codes == [200, 200, 429]
