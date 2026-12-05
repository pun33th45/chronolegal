import hashlib
import hmac
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

_DENYLIST_PREFIX = "rt_deny"
_DENYLIST_TTL = (
    settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS * 86_400
)  # same lifetime as token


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


async def deny_refresh_token(token: str) -> None:
    """Add a refresh token's jti to the Redis denylist so it can never be reused."""
    payload = decode_token(token)
    jti = payload.get("jti")
    if not jti:
        return
    from app.core.redis import cache

    await cache.set(f"{_DENYLIST_PREFIX}:{jti}", 1, ttl=_DENYLIST_TTL)


async def verify_refresh_token(token: str) -> str:
    """Verify a refresh token; raise ValueError if it's on the denylist.

    The denylist check fails CLOSED: CacheService.exists() fails open
    (returns False on any Redis error), which is fine for ordinary caching
    but wrong here — a Redis outage must not be silently treated as "this
    token was never revoked", or every rotated-out/logged-out refresh
    token becomes valid again for the outage's duration. exists_strict()
    propagates the error instead, and it's turned into a rejected refresh
    below rather than a 500.
    """
    payload = decode_token(token)
    if payload.get("type") != "refresh":
        raise ValueError("Not a refresh token")
    sub = payload.get("sub")
    if not sub:
        raise ValueError("Token missing subject")

    jti = payload.get("jti")
    if jti:
        from app.core.redis import cache

        try:
            denied = await cache.exists_strict(f"{_DENYLIST_PREFIX}:{jti}")
        except Exception as e:
            raise ValueError("Refresh token verification unavailable") from e
        if denied:
            raise ValueError("Refresh token has been revoked")

    return sub
