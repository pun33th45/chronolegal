from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

# Values shipped in .env.example — forbidden in production
_DEFAULT_SECRETS: frozenset[str] = frozenset(
    {
        "your-super-secret-key-change-in-production-min-32-chars",
        "your-jwt-secret-key-change-in-production",
        "chronolegal_password",
        "redis_password",
        "",
    }
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    APP_NAME: str = "ChronoLegal"
    APP_ENV: Literal["development", "staging", "production"] = "development"
    APP_VERSION: str = "1.0.0"
    APP_PORT: int = 8000
    APP_HOST: str = "0.0.0.0"
    SECRET_KEY: str
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"

    # Database
    POSTGRES_HOST: str = "postgres"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "chronolegal"
    POSTGRES_USER: str = "chronolegal_user"
    POSTGRES_PASSWORD: str = "chronolegal_password"
    DATABASE_URL: str = ""
    # TLS for the PostgreSQL connection (see app/core/database.ssl_connect_args):
    # "" = asyncpg default, "require", or "verify-full" (hosted Postgres such as Neon).
    DATABASE_SSL: str = ""
    # Supabase's session pooler allows 15 clients for this project, shared by
    # every process using it (this backend, scripts, migrations). 5 + 3 leaves
    # 7 slots free; going over fails with EMAXCONNSESSION. No request needs
    # more than one connection.
    DATABASE_POOL_SIZE: int = 5
    DATABASE_MAX_OVERFLOW: int = 3
    # Opening a connection to the pooler takes 6-10 s from this backend (one
    # query round trip is ~0.45 s), so connections are opened at startup and
    # kept in use rather than reopened on demand.
    DATABASE_POOL_WARM: int = 3  # connections opened at startup
    DATABASE_KEEPALIVE_SECONDS: int = 60  # ping idle pooled connections; 0 = off
    DATABASE_POOL_RECYCLE: int = 1800  # replace connections older than this

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def build_database_url(cls, v: str, info) -> str:
        if v:
            return v
        data = info.data
        # URL.create() percent-encodes each component itself — plain
        # f-string concatenation (the previous approach) breaks whenever a
        # credential contains a URL-reserved character (e.g. a password
        # containing "@" gets misparsed as the user:password@host
        # separator, silently producing the wrong host).
        return URL.create(
            drivername="postgresql+asyncpg",
            username=data.get("POSTGRES_USER"),
            password=data.get("POSTGRES_PASSWORD"),
            host=data.get("POSTGRES_HOST"),
            port=data.get("POSTGRES_PORT"),
            database=data.get("POSTGRES_DB"),
        ).render_as_string(hide_password=False)

    # ChromaDB
    # "http": connect to an external Chroma server (self-hosted Docker
    # Compose default — unchanged). "embedded": run Chroma in-process against
    # local disk (CHROMA_PERSIST_DIRECTORY) — for hosts with no separate
    # Chroma service, e.g. a free-tier PaaS demo deployment.
    CHROMA_MODE: Literal["http", "embedded"] = "http"
    CHROMA_HOST: str = "chromadb"
    CHROMA_PORT: int = 8001
    CHROMA_COLLECTION_NAME: str = "legal_documents"
    CHROMA_PERSIST_DIRECTORY: str = "/data/chromadb"

    # Redis
    REDIS_HOST: str = "redis"
    REDIS_PORT: int = 6379
    REDIS_PASSWORD: str = "redis_password"
    REDIS_DB: int = 0
    REDIS_URL: str = ""
    CACHE_TTL_SECONDS: int = 3600
    # Bounds on every Redis call, so an unreachable Redis costs seconds, not
    # minutes. Refresh-token rotation fails closed (503) when it times out.
    REDIS_CONNECT_TIMEOUT_SECONDS: float = Field(default=3.0, gt=0, le=30)
    REDIS_SOCKET_TIMEOUT_SECONDS: float = Field(default=3.0, gt=0, le=30)
    # Production refuses to start unless REDIS_URL is rediss:// (TLS with
    # certificate verification). Set for a managed Redis reached over the
    # internet (render.yaml); not needed for the private compose network.
    REDIS_REQUIRE_TLS: bool = False

    @field_validator("REDIS_URL", mode="before")
    @classmethod
    def build_redis_url(cls, v: str, info) -> str:
        if v:
            return v
        data = info.data
        # Same reserved-character hazard as build_database_url above.
        return URL.create(
            drivername="redis",
            username="",
            password=data.get("REDIS_PASSWORD"),
            host=data.get("REDIS_HOST"),
            port=data.get("REDIS_PORT"),
            database=str(data.get("REDIS_DB")),
        ).render_as_string(hide_password=False)

    # JWT
    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    @field_validator("JWT_SECRET_KEY", mode="before")
    @classmethod
    def use_secret_key_fallback(cls, v: str, info) -> str:
        return v or info.data.get("SECRET_KEY", "")

    # Google Sign-In (OAuth 2.0 authorization-code flow + OpenID Connect).
    # Disabled unless both client values are set. GOOGLE_REDIRECT_URI is this
    # backend's own callback (.../api/v1/auth/google/callback) and must match
    # the Google Cloud Console entry exactly; FRONTEND_URL is where the browser
    # is sent afterwards. Both come only from configuration, never from the
    # request, so the flow cannot be used as an open redirect.
    # GOOGLE_CLIENT_SECRET is backend-only — never give it a VITE_ name.
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/api/v1/auth/google/callback"
    FRONTEND_URL: str = "http://localhost:5173"

    @property
    def google_oauth_enabled(self) -> bool:
        return bool(self.GOOGLE_CLIENT_ID and self.GOOGLE_CLIENT_SECRET)

    # LLM
    LLM_PROVIDER: Literal["ollama", "openai", "anthropic", "huggingface", "groq"] = (
        "ollama"
    )
    LLM_MODEL: str = "llama3.1:8b"
    LLM_BASE_URL: str = "http://ollama:11434"
    LLM_TEMPERATURE: float = 0.1
    LLM_MAX_TOKENS: int = 2048
    LLM_TIMEOUT_SECONDS: int = 120

    OLLAMA_HOST: str = "ollama"
    OLLAMA_PORT: int = 11434
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-haiku-4-5-20251001"
    GROQ_API_KEY: str = ""
    # openai/gpt-oss-20b: verified via a real, live Groq API call (not just
    # constructibility) as of this writing — llama-3.1-8b-instant, the
    # previous default, no longer exists in Groq's live model catalog.
    # gpt-oss is a reasoning model but keeps its chain-of-thought in a
    # separate response field (unlike e.g. qwen/qwen3.6-27b, which was
    # also tested and inlines raw <think> tags into the visible answer
    # content — unsuitable here). Groq's hosted-model lineup changes over
    # time; confirm this is still current before relying on live inference.
    GROQ_MODEL: str = "openai/gpt-oss-20b"
    # gpt-oss is a reasoning model: before answering it writes an internal
    # chain-of-thought that Groq bills and times like regular output tokens,
    # and defaults to "medium" effort when unset. That reasoning pass (not
    # retrieval) is what was making even single-digit-chunk queries take
    # 15-40+ seconds. "low" cuts that internal reasoning pass down
    # drastically for straightforward QA/extraction prompts like these,
    # without changing the model or any RAG pipeline logic.
    GROQ_REASONING_EFFORT: Literal["low", "medium", "high"] = "low"

    # Embeddings
    # "huggingface": load EMBEDDING_MODEL locally via sentence-transformers
    # (self-hosted default — unchanged). "openai": call OpenAI's embedding
    # API instead — avoids loading a ~1.3GB model into process memory, for
    # hosts with a tight RAM ceiling, e.g. a free-tier PaaS demo deployment.
    # "legalbert": load EMBEDDING_MODEL as a bare HuggingFace encoder
    # (transformers.AutoModel, not sentence-transformers — LegalBERT
    # checkpoints aren't packaged with an ST pooling head) and mean-pool
    # token embeddings ourselves; see LegalBertEmbeddings.
    EMBEDDING_PROVIDER: Literal["huggingface", "openai", "legalbert"] = "huggingface"
    EMBEDDING_MODEL: str = "BAAI/bge-large-en-v1.5"
    EMBEDDING_BACKUP_MODEL: str = "nlpaueb/legal-bert-base-uncased"
    EMBEDDING_DIMENSION: int = 768
    EMBEDDING_BATCH_SIZE: int = 32
    EMBEDDING_DEVICE: str = "cpu"
    OPENAI_EMBEDDING_MODEL: str = "text-embedding-3-small"

    # RAG
    CHUNK_SIZE: int = 512
    CHUNK_OVERLAP: int = 128
    # Dense (LegalBERT) candidates per query when a question is not scoped to
    # one case. With HYBRID_BM25_CANDIDATES below, this sizes the pool the
    # cross-encoder scores — and the cross-encoder is ~80% of retrieval time,
    # ~15 ms per passage on the dev laptop's CPU. 6 dense + 10 BM25 (13.7
    # passages on average, was 12 + 12 = 20.3) gave identical Recall@5,
    # Recall@10 and MRR@10 on the labelled benchmark, on both its tuning and
    # held-out halves (sweep: benchmark_results/latency_2026-10-26/).
    TOP_K_RETRIEVAL: int = 6
    # When a query is scoped to one case (filters.case_id), the candidate
    # pool is already narrowed to that case's own chunks by the Chroma
    # metadata filter, so retrieving a wider pre-rerank set costs little and
    # gives the cross-encoder more real candidates to choose from — matters
    # once a judgment has more chunks than TOP_K_RETRIEVAL would otherwise
    # let through. Sized so a typical judgment is reranked in full: with 50,
    # dense retrieval ranked D.K. Basu's arrest-safeguard passages 56th and
    # 73rd of 186 for a plain question, the cross-encoder never saw them and
    # the answer was refused. Chroma returns min(n, chunks in the case), and
    # the bound caps rerank cost for very large judgments.
    TOP_K_RETRIEVAL_SCOPED: int = 200
    # How many of that scoped pool's candidates the cross-encoder scores, in
    # fused (dense + BM25, RRF) order. Reranking is ~15 ms per passage on the
    # demo laptop's CPU, so scoring a whole judgment (median 186 passages)
    # took ~2.6 s per case-scoped question. Swept on both labelled sets at
    # judgment scope (artifacts/RETRIEVAL_LATENCY_FINAL_REPORT.md): 25 and 30
    # clearly lost Recall@10 and nDCG@10 on v1; 60 kept Recall@5/10, MRR@10
    # and nDCG@10 within +/-0.004 of reranking everything (59 questions
    # pooled), the same top 5 for 52 of 59 questions and no change in the
    # evidence gate's decisions, at roughly a third of the time. 40 is faster
    # still but averaged -0.032 Recall@10 on v1. 0 = rerank the whole pool.
    TOP_K_RERANK_SCOPED: int = 60
    TOP_K_RERANKED: int = 5
    SIMILARITY_THRESHOLD: float = 0.6
    # Search page: the LLM query rewrite (median ~0.6 s, up to ~2.4 s cold)
    # is abandoned after this and the original query is used alone.
    QUERY_REWRITE_TIMEOUT_SECONDS: float = 1.5
    # A rewrite that misses that deadline is not cancelled: it may finish in
    # the background for up to this long, so its result is cached for the next
    # identical query (the request was already sent and its tokens spent).
    # The search that timed out still uses the original query. 0 = cancel.
    QUERY_REWRITE_BACKGROUND_SECONDS: float = 15.0
    # Timeline extraction (map step): at most this many chunk LLM calls at
    # once. Groq's free tier allows 8,000 tokens per minute and one ~8k-char
    # chunk is ~2,400 tokens, so firing every chunk at once (the previous
    # behaviour) made most of a long judgment's chunks fail with 429.
    TIMELINE_MAX_CONCURRENCY: int = 2
    # A chunk refused with 429 is retried this many times, waiting the
    # provider's suggested delay (capped below) before each retry.
    TIMELINE_RATE_LIMIT_RETRIES: int = 3
    TIMELINE_RETRY_MAX_WAIT_SECONDS: float = 30.0
    # Whole-request budget: no retry wait or new chunk call starts after it,
    # so a rate-limited timeline returns (flagged partial) before the
    # frontend's 120 s request timeout (frontend/src/services/api.ts).
    TIMELINE_TOTAL_BUDGET_SECONDS: float = 75.0  # + ~10 s for calls already in flight
    # In-app retrieval benchmarks (app/services/benchmark_runs.py): where
    # datasets and run outputs live ("" = <repo>/benchmark_results), and
    # whether only admins may start runs (viewing needs any signed-in user).
    BENCHMARK_RESULTS_DIR: str = ""
    BENCHMARK_RUNS_ADMIN_ONLY: bool = False
    RERANKER_MODEL: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    # Run the reranker with dynamic int8 weights (same model). Measured on the
    # 30-question benchmark: general-search median ~25% lower, Recall@10
    # 0.6739 -> 0.6672, MRR@10 0.8111 -> 0.8028, Recall@5 unchanged; scores
    # shift (median 0.125), which moved 1/30 questions below the 0.6 evidence
    # gate. false = the fp32 baseline configuration.
    RERANKER_INT8: bool = True

    # Temporal knowledge graph + reasoning (app/services/temporal). Graphs are
    # derived from the indexed passages and stored as JSON files here (no DB
    # tables). Reasoning runs for questions with a temporal intent.
    TEMPORAL_DATA_DIR: str = "./temporal_data"
    TEMPORAL_REASONING_ENABLED: bool = True
    # Max event passages added to the LLM context for a temporal question.
    TEMPORAL_MAX_EVIDENCE_PASSAGES: int = 6

    # Claim-level evidence verification (app/services/verification). The NLI
    # cross-encoder scores entailment between each answer claim and the
    # retrieved passages; with VERIFIER_USE_NLI=false (or if the model cannot
    # load) a lexical/key-fact verifier is used and reported as such.
    CLAIM_VERIFICATION_ENABLED: bool = True
    VERIFIER_USE_NLI: bool = True
    VERIFIER_NLI_MODEL: str = "cross-encoder/nli-deberta-v3-small"
    # Remove claims judged UNSUPPORTED from the displayed answer (the
    # original draft is kept in the verification record).
    VERIFIER_CORRECT_ANSWER: bool = True

    # Hybrid search (BM25 + dense fused with Reciprocal Rank Fusion)
    HYBRID_SEARCH: bool = True
    HYBRID_RRF_K: int = 60  # RRF constant; higher = smoother rank fusion
    # BM25's own top-N passages (per query: the question and its rewrite) are
    # added to the dense candidates before RRF and reranking (0 = dense pool
    # only). Chosen on the tuning half of the labelled retrieval benchmark
    # (benchmark_results/): with dense candidates alone every missed relevant
    # passage was lost before ranking; 12 was the smallest setting that beat
    # the BM25 baseline there without making any tuning question worse (with
    # 12 dense candidates). With TOP_K_RETRIEVAL=6, 10 matches 12 + 12 exactly
    # on both halves; fewer lost recall (see TOP_K_RETRIEVAL).
    HYBRID_BM25_CANDIDATES: int = 10

    # Dataset
    CHRONOLEGAL_DATA_PATH: str = "/data/chronolegal"
    PROCESSED_DATA_PATH: str = "/data/processed"
    EMBEDDINGS_BATCH_SIZE: int = 64

    # Rate Limiting
    # Per signed-in user (per client IP when there is no valid token), on the
    # routes that call the LLM or do heavy work. slowapi limit strings.
    RATE_LIMIT_LLM: str = "20/minute"  # chat, stream, summary, compare, timeline, temporal, NER
    RATE_LIMIT_UPLOAD: str = "10/hour"
    RATE_LIMIT_VERIFY: str = "30/minute"  # NLI verification on CPU
    # Sign-in routes (app/api/v1/endpoints/auth.py). Behind nginx + Tailscale
    # Funnel many visitors can share one apparent IP, so brute-force
    # protection is per ACCOUNT (normalised email / refresh-token subject)
    # and the per-IP limits are only coarse abuse ceilings, high enough for
    # a room of people signing in at once. Every attempt counts, success or
    # failure.
    RATE_LIMIT_LOGIN_ACCOUNT: str = "10/minute;100/hour"
    RATE_LIMIT_LOGIN_IP: str = "60/minute"
    RATE_LIMIT_REFRESH_ACCOUNT: str = "20/minute"
    RATE_LIMIT_REFRESH_IP: str = "120/minute"
    RATE_LIMIT_REGISTER_IP: str = "20/minute"
    RATE_LIMIT_GOOGLE_IP: str = "60/minute"
    # Where rate-limit counters live. "memory": this process only (correct
    # for one worker; reset on restart). "redis": shared through REDIS_URL by
    # every worker and instance; if Redis becomes unreachable the same limits
    # are enforced per process until it recovers (app/middleware/rate_limit.py).
    RATE_LIMIT_STORAGE: Literal["memory", "redis"] = "memory"
    # Number of reverse proxies in front of the backend that each append the
    # client address to X-Forwarded-For (nginx in docker-compose.deploy.yml:
    # 1). The client IP for rate limits is that many entries from the right;
    # 0 ignores the header. Never larger than the real number of proxies:
    # the extra entries would be client-supplied (app/middleware/rate_limit.py).
    TRUSTED_PROXY_HOPS: int = Field(default=0, ge=0, le=5)
    RATE_LIMIT_PER_MINUTE: int = 60
    RATE_LIMIT_PER_HOUR: int = 500
    RATE_LIMIT_PER_DAY: int = 2000

    # CORS
    CORS_ORIGINS: str = "http://localhost:3000,http://localhost:5173"
    CORS_ALLOW_CREDENTIALS: bool = True

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    # Document privacy (app/services/legal/access.py). A judgment a user
    # uploads is readable only by that user. Uploads by the accounts listed
    # here (comma-separated user ids) are published: readable by every
    # signed-in user. Use it for a curated set of public judgments; empty by
    # default, so nothing is shared unless configured.
    PUBLIC_UPLOADER_IDS: str = ""

    @property
    def public_uploader_ids(self) -> frozenset[str]:
        return frozenset(u.strip().lower() for u in self.PUBLIC_UPLOADER_IDS.split(",") if u.strip())

    # Storage
    # Original uploaded judgment files (kept so "View Source" can show the PDF).
    UPLOAD_DIR: str = "./uploads"
    MAX_UPLOAD_SIZE_MB: int = 50

    # Monitoring
    ENABLE_METRICS: bool = True
    METRICS_PORT: int = 9090

    # Startup — skips the embedding-model/reranker warmup in app startup's
    # lifespan (see app/main.py). The models are never pre-baked into the
    # Docker image, so a cold container downloads them from HuggingFace on
    # first boot, which can take minutes; CI's Docker runtime smoke test
    # (verifying migrations/Redis/health wiring, not model loading) sets
    # this to skip that download entirely. Defaults to False so normal
    # deployments still get the first-request latency benefit of warmup.
    SKIP_MODEL_WARMUP: bool = False

    # Demo-data bootstrap at startup (CHROMA_MODE=embedded only): seeds the
    # sample judgments from database/seeds/01_sample_cases.sql into an empty
    # legal_cases table, and re-embeds every case (resetting is_embedded) when
    # the vector collection is empty. Off unless explicitly enabled: on a real
    # database an empty table or an empty collection is not a reason to insert
    # demo data or rewrite existing rows.
    DEMO_DATA_SEEDING_ENABLED: bool = False

    @model_validator(mode="after")
    def _production_defaults(self) -> "Settings":
        """Safer defaults that apply only in production and only when the
        setting was not given explicitly (development keeps its defaults).
        Benchmark runs are CPU-heavy (and bill LLM calls in rewrite=llm
        mode), so in production only administrators may start or cancel them
        unless BENCHMARK_RUNS_ADMIN_ONLY=false is set on purpose."""
        if self.APP_ENV == "production" and "BENCHMARK_RUNS_ADMIN_ONLY" not in self.model_fields_set:
            self.BENCHMARK_RUNS_ADMIN_ONLY = True
        return self

    @model_validator(mode="after")
    def _validate_production_secrets(self) -> "Settings":
        if self.APP_ENV != "production":
            return self
        insecure: list[str] = []
        checks = {
            "SECRET_KEY": self.SECRET_KEY,
            "JWT_SECRET_KEY": self.JWT_SECRET_KEY,
            "POSTGRES_PASSWORD": self.POSTGRES_PASSWORD,
            "REDIS_PASSWORD": self.REDIS_PASSWORD,
        }
        for name, value in checks.items():
            if value in _DEFAULT_SECRETS:
                insecure.append(name)
        if insecure:
            raise ValueError(
                f"Production startup blocked — insecure default values detected for: "
                f"{', '.join(insecure)}. Update these in your .env file."
            )

        # CORSMiddleware reflects the request's actual Origin back (rather than
        # a literal "*") whenever allow_credentials=True, so this combination
        # isn't "insecure but functional" like a default secret — it's "any
        # site on the internet, with credentials". Block it outright.
        if "*" in self.cors_origins_list and self.CORS_ALLOW_CREDENTIALS:
            raise ValueError(
                'Production startup blocked — CORS_ORIGINS="*" combined with '
                "CORS_ALLOW_CREDENTIALS=true allows credentialed requests from "
                "any origin. Set CORS_ORIGINS to the exact production domain(s)."
            )

        # The OAuth callback carries a one-time authorization code and the
        # state cookie, and the frontend hand-off carries a one-time login
        # code — none of these may travel over plain HTTP in production.
        if self.google_oauth_enabled and not (
            self.GOOGLE_REDIRECT_URI.startswith("https://")
            and self.FRONTEND_URL.startswith("https://")
        ):
            raise ValueError(
                "Production startup blocked — Google Sign-In is configured but "
                "GOOGLE_REDIRECT_URI and FRONTEND_URL must both use https://."
            )

        if self.REDIS_REQUIRE_TLS:
            # redis-py lets options in the URL override the code's TLS
            # settings (app/core/redis.py, client_options), so no ssl_*
            # option may appear in it at all. The URL is never echoed.
            from urllib.parse import parse_qs, urlsplit

            parts = urlsplit(self.REDIS_URL)
            ssl_options = [k for k in parse_qs(parts.query) if k.lower().startswith("ssl")]
            if parts.scheme.lower() != "rediss" or ssl_options:
                raise ValueError(
                    "Production startup blocked — REDIS_REQUIRE_TLS=true but "
                    "REDIS_URL is not a rediss:// URL, or it overrides TLS "
                    "verification with an ssl_* option. Use the provider's TLS "
                    "(rediss://) URL without ssl_* options."
                )

        # DEBUG isn't a secret so it isn't in _DEFAULT_SECRETS, but it isn't
        # cosmetic either: it enables SQL echo (database.py) and loguru
        # diagnose/backtrace (logging.py), both of which can write request
        # data and local variable values (potentially including PII or
        # hashed credentials) into server-side logs.
        if self.DEBUG:
            raise ValueError(
                "Production startup blocked — DEBUG=true enables SQL statement "
                "echo and verbose exception logging, both of which can write "
                "sensitive data to server logs. Set DEBUG=false in production."
            )

        return self

    @property
    def is_development(self) -> bool:
        return self.APP_ENV == "development"

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    @property
    def ollama_base_url(self) -> str:
        return f"http://{self.OLLAMA_HOST}:{self.OLLAMA_PORT}"


@lru_cache
def get_settings() -> Settings:
    # pydantic-settings' BaseSettings.__init__ populates required fields
    # (e.g. SECRET_KEY) from environment variables / .env at runtime; mypy
    # can't see that without the pydantic.mypy plugin, which was tested and
    # caused mypy to hang (2min+, vs ~20s normally) on this codebase.
    return Settings()  # type: ignore[call-arg]


settings = get_settings()
