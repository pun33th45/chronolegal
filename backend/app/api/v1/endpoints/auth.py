from urllib.parse import urlencode, urlparse

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.redis import SessionStoreUnavailable
from app.core.security import (
    RefreshTokenReused,
    consume_refresh_token,
    create_access_token,
    create_refresh_token,
    credential_stamp,
    deny_refresh_token,
    refresh_token_claims,
    stamp_matches,
    verify_password,
)
from app.middleware.rate_limit import (
    limiter,
    login_account,
    login_form_account,
    login_limits,
    refresh_account,
    refresh_limits,
)
from app.models.user import User
from app.schemas.user import (
    ChangePasswordRequest,
    GoogleExchangeRequest,
    GoogleLinkRequest,
    RefreshTokenRequest,
    TokenResponse,
    UserCreate,
    UserLogin,
    UserRead,
)
from app.services.legal import google_auth_service as google_auth
from app.services.legal.user_service import UserService

router = APIRouter()
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


async def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    from app.core.exceptions import credentials_exception
    from app.core.security import access_token_payload

    try:
        claims = access_token_payload(token)
    except ValueError:
        raise credentials_exception
    user_id = claims["sub"]

    from app.core import user_cache

    # Cached for up to 60 s (see app/core/user_cache.py), saving the users
    # lookup round trip on most requests.
    hit = await user_cache.get_attached_with_stamp(user_id, db)
    if hit is None:
        user = await UserService(db).get_by_id(user_id)
        if not user:
            raise credentials_exception
        user_cache.put(user)
        stamp = credential_stamp(user.hashed_password)
    else:
        user, stamp = hit
    # A token issued before the last password change (or before credential
    # stamps existed) is no longer accepted.
    if not stamp_matches(claims, stamp):
        raise credentials_exception
    if not user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    return user


async def get_current_admin(
    current_user: User = Depends(get_current_user),
) -> User:
    if not current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )
    return current_user


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
@limiter.limit(lambda: settings.RATE_LIMIT_REGISTER_IP)
async def register(
    request: Request, payload: UserCreate, db: AsyncSession = Depends(get_db)
):
    svc = UserService(db)
    existing = await svc.get_by_email(payload.email)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered",
        )
    existing_username = await svc.get_by_username(payload.username)
    if existing_username:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username already taken",
        )
    user = await svc.create(payload)
    return user


# Per account (normalised email) plus a per-IP ceiling: many visitors can
# share one apparent IP behind the proxy (app/middleware/rate_limit.py).
@router.post(
    "/login", response_model=TokenResponse, dependencies=[Depends(login_account)]
)
@login_limits()
async def login(
    request: Request, payload: UserLogin, db: AsyncSession = Depends(get_db)
):
    svc = UserService(db)
    user = await svc.authenticate(payload.email, payload.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
        )
    await svc.update_last_login(user.id)
    return _issue_tokens(user)


@router.post(
    "/login/form",
    response_model=TokenResponse,
    dependencies=[Depends(login_form_account)],
)
@login_limits()
async def login_form(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = Depends(get_db),
):
    svc = UserService(db)
    user = await svc.authenticate(form_data.username, form_data.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect credentials",
        )
    await svc.update_last_login(user.id)
    return _issue_tokens(user)


@router.post(
    "/refresh", response_model=TokenResponse, dependencies=[Depends(refresh_account)]
)
@refresh_limits()
async def refresh_token(
    request: Request,
    payload: RefreshTokenRequest,
    db: AsyncSession = Depends(get_db),
):
    invalid = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or revoked refresh token",
    )
    try:
        claims = refresh_token_claims(payload.refresh_token)
    except ValueError:
        raise invalid
    svc = UserService(db)
    user = await svc.get_by_id(claims["sub"])
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive",
        )
    # A refresh token issued before the last password change is rejected.
    if not stamp_matches(claims, credential_stamp(user.hashed_password)):
        raise invalid
    # Rotation: each refresh token works once (atomic in Redis).
    try:
        await consume_refresh_token(claims)
    except RefreshTokenReused:
        logger.warning(f"Rejected reuse of a refresh token: user_id={user.id}")
        raise invalid
    except SessionStoreUnavailable:
        logger.error("Refresh refused: the session store (Redis) is unavailable")
        raise _session_store_down()
    return _issue_tokens(user)


def _session_store_down() -> HTTPException:
    # 503, not 401: the session may well be valid. The frontend keeps the
    # user signed in and retries later (services/api.ts, refreshSession).
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Session service temporarily unavailable. Please try again shortly.",
        headers={"Retry-After": "30"},
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(payload: RefreshTokenRequest):
    """Revoke the refresh token so it cannot be used after logout. The
    client discards its tokens whatever the answer."""
    try:
        await deny_refresh_token(payload.refresh_token)
    except SessionStoreUnavailable:
        # Not revoked: the token stays valid until it expires. Say so.
        logger.error("Logout could not revoke the refresh token: Redis unavailable")
        raise _session_store_down()
    except ValueError:
        pass  # not a valid refresh token: nothing to revoke


# ─── Google Sign-In ──────────────────────────────────────────────────────────
# See app/services/legal/google_auth_service.py for the protocol details.
# Every path ends in _issue_tokens(), i.e. the same JWTs password login issues.


def _issue_tokens(user: User, stamp: str | None = None) -> TokenResponse:
    """Access and refresh tokens for `user`, both carrying the stamp of the
    user's current credentials (see security.credential_stamp)."""
    if stamp is None:
        stamp = credential_stamp(user.hashed_password)
    return TokenResponse(
        access_token=create_access_token(str(user.id), stamp=stamp),
        refresh_token=create_refresh_token(str(user.id), stamp=stamp),
        expires_in=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserRead.model_validate(user),
    )


def _allowed_frontend_origin(origin: str | None) -> str | None:
    """`origin` if it is one of this deployment's own frontends (the CORS
    allow-list, e.g. the Vercel site and localhost dev), else None — so the
    sign-in can return to the site it started from without becoming an open
    redirect."""
    if not origin:
        return None
    origin = origin.rstrip("/")
    allowed = [o.rstrip("/") for o in settings.cors_origins_list if o != "*"]
    return origin if origin in allowed and origin.startswith(("http://", "https://")) else None


def _frontend_redirect(
    path: str,
    query: dict[str, str] | None = None,
    fragment: dict[str, str] | None = None,
    origin: str | None = None,
) -> RedirectResponse:
    # Destination is settings.FRONTEND_URL, or an allow-listed frontend origin
    # recorded when the flow started — never an arbitrary URL from the request.
    url = (_allowed_frontend_origin(origin) or settings.FRONTEND_URL).rstrip("/") + path
    if query:
        url += "?" + urlencode(query)
    if fragment:
        url += "#" + urlencode(fragment)
    response = RedirectResponse(url, status_code=status.HTTP_302_FOUND)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@router.get("/providers")
async def auth_providers():
    """Which sign-in methods are configured — lets the frontend hide the
    Google button when no Google client is set up."""
    return {"password": True, "google": settings.google_oauth_enabled}


@router.get("/google")
@limiter.limit(lambda: settings.RATE_LIMIT_GOOGLE_IP)
async def google_login(request: Request, return_to: str | None = None, hop: int = 0):
    origin = _allowed_frontend_origin(return_to)
    if not settings.google_oauth_enabled:
        return _frontend_redirect("/login", query={"oauth_error": "not_configured"}, origin=origin)
    # Google returns to GOOGLE_REDIRECT_URI's host. If this request arrived on
    # another host (e.g. localhost dev while the callback is the public URL),
    # restart there first so the state cookie lives where the callback reads it.
    # `hop` marks the restarted request, so a proxy that rewrites the Host
    # header can never cause a redirect loop.
    callback = urlparse(settings.GOOGLE_REDIRECT_URI)
    if request.url.netloc != callback.netloc and not hop:
        restart = f"{callback.scheme}://{callback.netloc}{request.url.path}?" + urlencode(
            {**({"return_to": origin} if origin else {}), "hop": 1}
        )
        response = RedirectResponse(restart, status_code=status.HTTP_302_FOUND)
        response.headers["Cache-Control"] = "no-store"
        return response
    authorization_url, state_cookie = google_auth.build_authorization_request(origin)
    response = RedirectResponse(authorization_url, status_code=status.HTTP_302_FOUND)
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        google_auth.STATE_COOKIE,
        state_cookie,
        max_age=google_auth.STATE_TTL_SECONDS,
        path=google_auth.STATE_COOKIE_PATH,
        httponly=True,
        secure=settings.GOOGLE_REDIRECT_URI.startswith("https://"),
        # Lax is sent on the top-level GET redirect back from Google.
        samesite="lax",
    )
    return response


@router.get("/google/callback")
@limiter.limit(lambda: settings.RATE_LIMIT_GOOGLE_IP)
async def google_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    origin = google_auth.return_origin_from_state_cookie(request.cookies.get(google_auth.STATE_COOKIE))
    try:
        if not settings.google_oauth_enabled:
            raise google_auth.GoogleAuthError("not_configured")
        if error:
            # access_denied = the user cancelled on Google's consent screen.
            raise google_auth.GoogleAuthError(
                "cancelled" if error == "access_denied" else "failed",
                f"Google returned error={error[:50]}",
            )
        nonce, code_verifier = google_auth.read_state_cookie(
            request.cookies.get(google_auth.STATE_COOKIE), state
        )
        if not code:
            raise google_auth.GoogleAuthError("failed", "callback without code")

        identity = await google_auth.exchange_code_for_identity(code, code_verifier, nonce)
        outcome, user = await google_auth.resolve_google_user(db, identity)

        if outcome == "link":
            response = _frontend_redirect(
                "/login",
                fragment={
                    "google_link": google_auth.issue_link_code(identity, str(user.id)),
                    "email": user.email,
                },
                origin=origin,
            )
        else:
            await UserService(db).update_last_login(user.id)
            await db.commit()  # the user must exist before the frontend redeems the code
            response = _frontend_redirect(
                "/auth/google/callback",
                fragment={"code": google_auth.issue_exchange_code(str(user.id))},
                origin=origin,
            )
    except google_auth.GoogleAuthError as e:
        logger.warning(f"Google sign-in failed: {e.code} ({e.log_detail})")
        response = _frontend_redirect("/login", query={"oauth_error": e.code}, origin=origin)

    response.delete_cookie(google_auth.STATE_COOKIE, path=google_auth.STATE_COOKIE_PATH)
    return response


@router.post("/google/exchange", response_model=TokenResponse)
@limiter.limit(lambda: settings.RATE_LIMIT_GOOGLE_IP)
async def google_exchange(
    request: Request, payload: GoogleExchangeRequest, db: AsyncSession = Depends(get_db)
):
    user_id = google_auth.redeem_exchange_code(payload.code)
    user = await UserService(db).get_by_id(user_id) if user_id else None
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google sign-in expired. Please try again.",
        )
    return _issue_tokens(user)


@router.post("/google/link", response_model=TokenResponse)
@limiter.limit("10/minute")
async def google_link(
    request: Request, payload: GoogleLinkRequest, db: AsyncSession = Depends(get_db)
):
    """Links a Google account to an existing email/password account after
    the user proves they know that account's password. The Google identity
    and the target account both come from the server-side link request
    created by the callback — the browser supplies only the code and the
    password."""
    pending = google_auth.get_link_request(payload.link_code)
    if pending is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This Google sign-in has expired. Please continue with Google again.",
        )
    identity, user_id = pending
    svc = UserService(db)
    user = await svc.get_by_id(user_id)
    if not user or not user.is_active:
        google_auth.consume_link_code(payload.link_code)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This account is not available.",
        )
    if not verify_password(payload.password, user.hashed_password):
        google_auth.record_failed_link_attempt(payload.link_code)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect password",
        )
    if user.google_subject_id or await svc.get_by_google_subject_id(identity.subject_id):
        google_auth.consume_link_code(payload.link_code)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This account or Google account is already linked.",
        )

    google_auth.consume_link_code(payload.link_code)
    await svc.link_google(user, identity.subject_id, identity.avatar_url)
    await svc.update_last_login(user.id)
    await db.commit()
    logger.info(f"Google account linked to user id={user.id}")
    return _issue_tokens(user)


@router.get("/me", response_model=UserRead)
async def get_me(current_user=Depends(get_current_user)):
    return current_user


@router.post("/change-password", response_model=TokenResponse)
async def change_password(
    payload: ChangePasswordRequest,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Change the password. All earlier sessions (every token issued before
    this call, on any device) stop working; the session that made the change
    receives fresh tokens in the response."""
    svc = UserService(db)
    new_hash = await svc.change_password(
        current_user.id, payload.current_password, payload.new_password
    )
    # Commit before returning and drop the cached entry afterwards: the
    # bulk-update hook clears the cache before commit, so a concurrent
    # request could otherwise re-cache the old stamp for up to 60 s.
    await db.commit()
    from app.core import user_cache

    user_cache.invalidate(current_user.id)
    return _issue_tokens(current_user, stamp=credential_stamp(new_hash))
