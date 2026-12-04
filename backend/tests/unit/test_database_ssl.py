"""DATABASE_SSL: optional TLS for hosted PostgreSQL (e.g. Neon). The default
keeps asyncpg's own behaviour, so existing deployments are unchanged."""

import ssl

import pytest

from app.core.database import ssl_connect_args


def test_default_is_unchanged():
    assert ssl_connect_args("") == {}


def test_verify_full_checks_certificate_and_host():
    ctx = ssl_connect_args("verify-full")["ssl"]
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname is True


def test_require_encrypts_without_verification():
    ctx = ssl_connect_args("require")["ssl"]
    assert ctx.verify_mode == ssl.CERT_NONE and ctx.check_hostname is False


def test_unknown_mode_is_rejected():
    with pytest.raises(ValueError):
        ssl_connect_args("prefer-maybe")
