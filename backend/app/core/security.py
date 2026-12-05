import hashlib
import hmac
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

_DENYLIST_PREFIX = "rt_deny"  # Redis key: chronolegal:rt_deny:<jti>


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def credential_stamp(hashed_password: str | None) -> str:
    """Fingerprint of a user's current credentials, carried in every token
    as the "cs" claim.

    Changing the password changes the stamp, so every access and refresh
    token issued before the change stops being accepted, without a database
    column or the Redis denylist. An HMAC (keyed by the JWT secret) is used,
    so the token reveals nothing about the password hash. Accounts without a
    password (Google sign-in only) share the empty-password stamp, which
    changes once a password is set.
    """
    return hmac.new(
        settings.JWT_SECRET_KEY.encode(),
        (hashed_password or "").encode(),
        hashlib.sha256,
    ).hexdigest()[:32]


def stamp_matches(payload: dict[str, Any], stamp: str | None) -> bool:
    """True when a decoded token carries the user's current credential stamp.
    A token without the claim (issued before stamps existed) never matches."""
    claim = payload.get("cs")
    return bool(claim) and stamp is not None and hmac.compare_digest(claim, stamp)


def create_access_token(
    subject: str | Any,
    expires_delta: timedelta | None = None,
    stamp: str | None = None,
) -> str:
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    payload = {"sub": str(subject), "exp": expire, "type": "access"}
    if stamp is not None:
        payload["cs"] = stamp
    return jwt.encode(
        payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM
    )


def create_refresh_token(subject: str | Any, stamp: str | None = None) -> str:
    """Create a refresh token with a unique jti claim for denylist support."""
    expire = datetime.now(timezone.utc) + timedelta(
        days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS
    )
    payload = {
        "sub": str(subject),
        "exp": expire,
        "type": "refresh",
        "jti": str(
            uuid.uuid4()
        ),  # unique token ID — used to invalidate on logout/rotation
    }
    if stamp is not None:
        payload["cs"] = stamp
    return jwt.encode(
        payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM
    )


def decode_token(token: str) -> dict[str, Any]:
    try:
        payload = jwt.decode(
            token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM]
        )
        return payload
    except JWTError as e:
        raise ValueError(f"Invalid token: {e}") from e


def access_token_payload(token: str) -> dict[str, Any]:
    """Decoded access token; raises ValueError unless it is a valid access
    token with a subject. Callers check the "cs" stamp against the user."""
    payload = decode_token(token)
    if payload.get("type") != "access":
        raise ValueError("Not an access token")
    if not payload.get("sub"):
        raise ValueError("Token missing subject")
    return payload


def verify_access_token(token: str) -> str:
    return access_token_payload(token)["sub"]


# ── Refresh tokens: single use, recorded in Redis ───────────────────────────
#
# Each refresh token has a unique jti. Using it (rotation) or logging out
# writes "rt_deny:<jti>" to Redis until the token would have expired anyway.
# Rotation is one atomic SET NX, so two requests racing with the same token
# cannot both succeed. Redis failures never count as success: the caller gets
# SessionStoreUnavailable and must refuse (the endpoint answers 503).


class RefreshTokenReused(ValueError):
    """The refresh token was already used (rotated) or revoked."""


def refresh_token_claims(token: str) -> dict[str, Any]:
    """Decoded refresh token (signature and expiry checked); raises ValueError
    unless it is a refresh token with a subject and a jti."""
    payload = decode_token(token)
    if payload.get("type") != "refresh":
        raise ValueError("Not a refresh token")
    if not payload.get("sub"):
        raise ValueError("Token missing subject")
    if not payload.get("jti"):
        raise ValueError("Token missing jti")
    return payload


def _remaining_lifetime(claims: dict[str, Any]) -> int:
    """Seconds until the token expires, plus a small margin: the Redis
    record only has to outlive the token itself."""
    return max(1, int(claims.get("exp", 0)) - int(time.time()) + 60)


async def consume_refresh_token(claims: dict[str, Any]) -> None:
    """Mark the token used, atomically. Raises RefreshTokenReused if it was
    already used or revoked, SessionStoreUnavailable if Redis cannot be
    reached (the token is then neither consumed nor accepted)."""
    from app.core.redis import cache

    created = await cache.set_strict(
        f"{_DENYLIST_PREFIX}:{claims['jti']}",
        _remaining_lifetime(claims),
        only_if_absent=True,
    )
    if not created:
        raise RefreshTokenReused("Refresh token already used or revoked")


async def deny_refresh_token(token: str) -> None:
    """Revoke a refresh token (logout). Raises ValueError for a token that is
    not a valid refresh token, SessionStoreUnavailable if Redis cannot be
    written: the token is then still valid until it expires."""
    claims = refresh_token_claims(token)
    from app.core.redis import cache

    await cache.set_strict(
        f"{_DENYLIST_PREFIX}:{claims['jti']}", _remaining_lifetime(claims)
    )


async def verify_refresh_token(token: str) -> str:
    """Read-only check: the subject of a valid refresh token that has not been
    used or revoked. Fails CLOSED (ValueError) when Redis cannot answer. The
    refresh endpoint uses consume_refresh_token, which checks and marks in
    one atomic step."""
    claims = refresh_token_claims(token)
    from app.core.redis import cache

    try:
        denied = await cache.exists_strict(f"{_DENYLIST_PREFIX}:{claims['jti']}")
    except Exception as e:
        raise ValueError("Refresh token verification unavailable") from e
    if denied:
        raise RefreshTokenReused("Refresh token has been revoked")
    return claims["sub"]
