import asyncio
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from loguru import logger
from slowapi.errors import RateLimitExceeded

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.database import keep_pool_warm, run_migrations, warm_pool
from app.core.exceptions import AppException
from app.core.logging import setup_logging
from app.core.redis import (
    close_redis,
    get_redis,
    mark_redis_host_unresolvable,
    redis_host_resolves,
    watch_redis_host,
)
from app.middleware.rate_limit import limiter
from app.middleware.security import SecurityMiddleware


async def _warmup_models() -> None:
    """Load the embedding model and reranker, run one forward pass through each,
    and build the lexical BM25 index, so the first request pays none of it
    (measured on the dev laptop: ~0.6 s first LegalBERT pass, ~0.4 s first
    cross-encoder pass, ~0.15 s index build for 1,362 passages)."""
    loop = asyncio.get_event_loop()
    try:
        from app.services.ai.embedding_service import _get_embedding_model

        model = await loop.run_in_executor(None, _get_embedding_model)
        await loop.run_in_executor(None, model.embed_query, "warm up")
        logger.info("Embedding model warmed up")
    except Exception as exc:
        logger.warning(f"Embedding model warmup failed (non-fatal): {exc}")
    try:
        from app.services.ai.reranker import _get_cross_encoder

        encoder = await loop.run_in_executor(None, _get_cross_encoder)
        await loop.run_in_executor(None, lambda: encoder.predict([["warm up", "warm up"]], show_progress_bar=False))
        logger.info("Reranker warmed up")
    except Exception as exc:
        logger.warning(f"Reranker warmup failed (non-fatal): {exc}")
    if settings.HYBRID_SEARCH and settings.HYBRID_BM25_CANDIDATES > 0:
        try:
            from app.services.ai import lexical_index
            from app.services.ai.embedding_service import get_collection

            ms = await loop.run_in_executor(None, lambda: lexical_index.warm(get_collection()))
            logger.info(f"Lexical candidate index warmed up ({ms:.0f} ms)")
        except Exception as exc:
            logger.warning(f"Lexical index warmup failed (non-fatal): {exc}")
    try:
        # Build the LLM client now (imports the provider SDK and constructs
        # the client: ~0.6 s measured). Otherwise the first search after a
        # restart pays it inside its 1.5 s query-rewrite budget. No request
        # is sent, so no tokens are used.
        from app.services.ai.llm_provider import get_llm

        await loop.run_in_executor(None, get_llm)
        logger.info("LLM client built")
    except Exception as exc:
        logger.warning(f"LLM client warmup failed (non-fatal): {exc}")
    if settings.CLAIM_VERIFICATION_ENABLED and settings.VERIFIER_USE_NLI:
        try:
            from app.services.verification.nli import get_nli

            # Startup waits for this before the port is bound: if the model is
            # not in HF_HOME it is downloaded here, so log before and after.
            logger.info(f"Loading NLI claim verifier: {settings.VERIFIER_NLI_MODEL}")
            started = time.perf_counter()
            nli = await loop.run_in_executor(None, get_nli)
            if nli is not None:
                await loop.run_in_executor(None, lambda: nli.score([("warm up", "warm up")]))
                logger.info(f"NLI claim verifier warmed up ({time.perf_counter() - started:.1f} s)")
            else:
                logger.warning("NLI claim verifier unavailable; claim verification uses the lexical method")
        except Exception as exc:
            logger.warning(f"NLI verifier warmup failed (non-fatal): {exc}")


async def _ensure_demo_data_ready(session_factory=None) -> None:
    """CHROMA_MODE=embedded only. Many free-tier hosts wipe local disk
    between deploys/restarts, which silently empties the embedded Chroma
    collection even though Postgres still has cases flagged is_embedded —
    so search/chat would otherwise return nothing after any such restart.
    Reseed the small sample dataset if Postgres is empty, and re-embed all
    cases if the vector collection is empty, reusing the existing sample
    seed file and per-case embedding logic (no new dataset invented).

    session_factory defaults to the app's real AsyncSessionLocal; tests
    inject one bound to an isolated per-test engine instead (the global
    engine is a process-wide singleton bound to whichever event loop first
    used it, which breaks under pytest-asyncio's per-test event loops).

    Does nothing unless DEMO_DATA_SEEDING_ENABLED is true; the check is here
    rather than at the call site so no caller can bypass it."""
    if not settings.DEMO_DATA_SEEDING_ENABLED:
        logger.info(
            "Demo data bootstrap disabled (DEMO_DATA_SEEDING_ENABLED is not set)"
        )
        return

    from sqlalchemy import text as sa_text

    from app.core.database import AsyncSessionLocal
    from app.services.ai.embedding_service import EmbeddingService
    from app.services.legal.case_service import CaseService

    session_factory = session_factory or AsyncSessionLocal

    seed_path = (
        Path(__file__).resolve().parents[2]
        / "database"
        / "seeds"
        / "01_sample_cases.sql"
    )

    async with session_factory() as db:
        case_count = (
            await db.execute(sa_text("SELECT COUNT(*) FROM legal_cases"))
        ).scalar_one()
        if case_count == 0 and seed_path.exists():
            await db.execute(sa_text(seed_path.read_text(encoding="utf-8")))
            await db.commit()
            logger.info("Demo mode: seeded sample legal cases (table was empty)")

    embedder = EmbeddingService()
    vector_count = await embedder.get_collection_count()
    if vector_count > 0:
        return

    logger.info(
        "Demo mode: embedded Chroma collection is empty — re-embedding sample cases"
    )
    async with session_factory() as db:
        await db.execute(
            sa_text("UPDATE legal_cases SET is_embedded = FALSE, chunk_count = 0")
        )
        await db.commit()
        cases = await CaseService(db).get_unembedded(limit=1000)
        for case in cases:
            try:
                chunk_count = await embedder._embed_case(case)
                case.is_embedded = True
                case.chunk_count = chunk_count
            except Exception as exc:
                logger.warning(f"Demo mode: failed to embed case {case.case_id}: {exc}")
        await db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    logger.info(
        f"Starting {settings.APP_NAME} v{settings.APP_VERSION} [{settings.APP_ENV}]"
    )

    await run_migrations()
    logger.info("Database migrations applied")

    warm = await warm_pool(settings.DATABASE_POOL_WARM)
    logger.info(f"Database pool warmed: {warm}/{settings.DATABASE_POOL_WARM} connections")
    keepalive = (
        asyncio.create_task(keep_pool_warm(settings.DATABASE_KEEPALIVE_SECONDS))
        if settings.DATABASE_KEEPALIVE_SECONDS > 0
        else None
    )

    if settings.CHROMA_MODE == "embedded":
        try:
            await _ensure_demo_data_ready()
        except Exception as exc:
            logger.warning(f"Demo data bootstrap failed (non-fatal): {exc}")

    redis_watch = None
    if not await redis_host_resolves():
        mark_redis_host_unresolvable()
        redis_watch = asyncio.create_task(watch_redis_host())
    else:
        try:
            redis = await get_redis()
            await redis.ping()
            logger.info("Redis connection verified")
        except Exception as e:
            from app.core.redis import _note_failure

            _note_failure(e)  # open the cache circuit breaker before the first request
            logger.warning(f"Redis not available: {e}")

    if settings.SKIP_MODEL_WARMUP:
        logger.info("Skipping model warmup (SKIP_MODEL_WARMUP=true)")
    else:
        await _warmup_models()

    yield

    for task in (keepalive, redis_watch):
        if task:
            task.cancel()
    await close_redis()
    logger.info("ChronoLegal shutdown complete")


app = FastAPI(
    title=settings.APP_NAME,
    description="AI-powered Legal Research Platform — ChronoLegal",
    version=settings.APP_VERSION,
    docs_url="/api/docs" if settings.is_development else None,
    redoc_url="/api/redoc" if settings.is_development else None,
    openapi_url="/api/openapi.json" if settings.is_development else None,
    lifespan=lifespan,
)

# --- Middleware (order matters) ---
app.add_middleware(SecurityMiddleware)
# No SlowAPIMiddleware: route limits are applied by the decorators; the
# middleware only adds default limits (none are set) and would ping Redis
# on the event loop during an outage (app/middleware/rate_limit.py).
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=settings.CORS_ALLOW_CREDENTIALS,
    allow_methods=["*"],
    allow_headers=["*"],
    # Lets the browser read the partial-timeline flag (see endpoints/timeline.py).
    expose_headers=["X-Timeline-Incomplete"],
)

app.state.limiter = limiter


# --- Exception Handlers ---
@app.exception_handler(AppException)
async def app_exception_handler(request: Request, exc: AppException):
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.message, "type": type(exc).__name__},
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    # exc.errors() can embed a raw exception instance in ctx.error (e.g. a
    # ValueError raised by a Pydantic @field_validator, such as the password
    # strength check) — plain json.dumps can't serialize that and this
    # handler would itself crash into a generic 500, hiding the real
    # validation message. jsonable_encoder sanitizes it the same way
    # FastAPI's own default handler does.
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": jsonable_encoder(exc.errors()), "type": "ValidationError"},
    )


@app.exception_handler(RateLimitExceeded)
async def rate_limit_handler(request: Request, exc: RateLimitExceeded):
    return JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        content={"detail": "Rate limit exceeded. Please slow down."},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception(f"Unhandled exception: {exc}")
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal server error"},
    )


# --- Routes ---
app.include_router(api_router, prefix="/api/v1")
# The WebSocket chat route (app/api/websocket.py) is deliberately not mounted:
# unused by the frontend and without the REST chat's limits (see that module).


@app.get("/health", tags=["Health"])
async def health_check():
    return {
        "status": "healthy",
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "environment": settings.APP_ENV,
    }


@app.get("/health/redis", tags=["Health"])
@limiter.limit("6/minute")
async def redis_health(request: Request):
    """Post-deploy check of the session store and rate-limit storage. Not the
    platform health check: Redis being down must not restart the service,
    and pinging on every health probe would use up a metered Redis plan."""
    from app.core.redis import cache
    from app.middleware.rate_limit import storage_status

    ok = await cache.ping_strict()
    return JSONResponse(
        status_code=status.HTTP_200_OK if ok else status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "session_store": "ok" if ok else "unavailable",
            "rate_limit_storage": storage_status(),
        },
    )


@app.get("/", tags=["Root"])
async def root():
    return {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "docs": "/api/docs",
    }
