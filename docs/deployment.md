# ChronoLegal — Production Deployment Guide

---

## Overview

ChronoLegal ships as a fully Dockerised stack. Production deployment is a three-step process:

1. Provision a Linux server
2. Run `init_production.sh`
3. Configure domain + SSL

---

## Before launch

Known gaps to close before real users rely on this deployment:

- [ ] **Real Redis in production** — or make token refresh not depend on it.
  Without a reachable Redis the refresh-token denylist fails closed, so every
  refresh is rejected and users are signed out hourly (when the 60-minute
  access token expires). See "Redis" below.
- [ ] **Re-calibrate the relevance cut-offs** (High ≥ 0.8, Medium ≥ 0.2 in
  `frontend/src/lib/relevance.ts`) once 20–30 judgments are indexed — they
  were calibrated on a single-judgment corpus. Re-run
  `backend/scripts/calibrate_relevance.py` with on/off-topic queries suited
  to the new corpus.
- [ ] **Database region.** The database moved from Supabase (Sydney; about
  0.45–0.5 s per round trip from India) to Neon on 2 Dec 2026. Re-measure
  latency on the deployed stack before setting targets.
- [ ] **Client addresses behind the proxy.** Set `TRUSTED_PROXY_HOPS` to the
  number of proxies in front of the backend that append to
  `X-Forwarded-For` (`docker-compose.deploy.yml` and `render.yaml` set
  1). The client address is taken that many entries from the right, so a
  client cannot forge it. Do **not** set uvicorn's `FORWARDED_ALLOW_IPS`
  to `*`: it trusts the leftmost, client-supplied entry. With 0 (the
  default) every client behind the proxy shares one address, and the per-IP
  auth rate limits (for example 5 registrations a minute) apply to all users
  together. **On Render this has not been verified:** after the first
  deploy, check in the logs that two networks get different addresses; if
  Render adds more than one entry, raise the value.
- [ ] **Publish the shared judgments.** Set `PUBLIC_UPLOADER_IDS` to the user
  ids whose uploads every signed-in user may read. Without it, each library
  shows only the user's own uploads.
- [ ] **Keep uploads on persistent storage** (`UPLOAD_DIR` on the disk;
  `render.yaml` uses `/var/data/uploads`).
- [ ] **Add keyword / hybrid search.** Retrieval is semantic + rerank only;
  the Hybrid / Semantic / Keyword selector is hidden until keyword (BM25)
  search exists.

### Security behaviour to know before launch

- **Deploying this release signs everyone out once.** Tokens issued before
  it carry no credential fingerprint and are refused, so every user must
  sign in again after the deploy. Announce this before deploying.
- **Sessions end when the password changes.** Every token carries a
  fingerprint of the user's credentials. After a password change, all
  earlier access and refresh tokens are refused on every device, and an
  open chat websocket is closed at its next question. The session that made
  the change receives new tokens. Known limitation: other open tabs of the
  same browser are signed out at their next request, and that sign-out
  clears the saved session, so the tab that made the change is also signed
  out if it is reloaded. Close other tabs before changing the password.
- **Per-user rate limits** apply to the routes that call the LLM or do heavy
  work. Override them with environment variables:

  | Setting | Default | Routes |
  |---|---|---|
  | `RATE_LIMIT_LLM` | `20/minute` | chat, chat stream, summary, compare, timeline, temporal extraction, NER |
  | `RATE_LIMIT_UPLOAD` | `10/hour` | upload |
  | `RATE_LIMIT_VERIFY` | `30/minute` | claim verification |

  Counters are kept in process memory, not Redis: correct for the required
  single worker, and reset on restart.
- **Redis is still required** for refresh tokens (see above). It is not yet
  configured in any verified deployment.

---

## Server Requirements

| Resource | Minimum | Recommended |
|----------|---------|-------------|
| vCPUs | 4 | 8 |
| RAM | 16 GB | 32 GB |
| Disk | 100 GB SSD | 200 GB NVMe |
| OS | Ubuntu 22.04 LTS | Ubuntu 22.04 LTS |
| GPU | None (slower LLM) | NVIDIA A10 / T4 |

**Recommended providers**: AWS EC2 (g4dn.xlarge), GCP (n2-standard-8), Hetzner (AX52).

---

## 1. Server Preparation

```bash
# Update system
sudo apt update && sudo apt upgrade -y

# Install Docker
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER
newgrp docker

# Install make and other tools
sudo apt install make git curl unzip -y

# Clone the repository
git clone https://github.com/your-org/chronolegal.git
cd chronolegal
```

---

## 2. Production Environment Configuration

```bash
cp .env.example .env
nano .env
```

Required production values:

```dotenv
# === SECURITY (MUST change) ===
SECRET_KEY=<64-char random hex — python3 -c "import secrets; print(secrets.token_hex(32))">
JWT_SECRET_KEY=<another 64-char random hex>

# === Database ===
POSTGRES_DB=chronolegal_prod
POSTGRES_USER=chronolegal
POSTGRES_PASSWORD=<very-strong-password>

# === Redis ===
REDIS_PASSWORD=<strong-redis-password>

# === Domain ===
DOMAIN=yourdomain.com
CORS_ORIGINS=https://yourdomain.com

# === LLM (choose one) ===
LLM_PROVIDER=ollama
LLM_MODEL=llama3.1:8b

# OR cloud LLM for faster responses:
# LLM_PROVIDER=openai
# LLM_MODEL=gpt-4o-mini
# OPENAI_API_KEY=sk-...

# === Environment ===
APP_ENV=production
DEBUG=false
LOG_LEVEL=INFO
```

`APP_ENV` (not `ENVIRONMENT`) is the setting the backend actually reads
(`backend/app/core/config.py`). It gates two things: the insecure-default-secret
validator that refuses to boot with placeholder `SECRET_KEY`/`JWT_SECRET_KEY`/
`POSTGRES_PASSWORD`/`REDIS_PASSWORD` values, and whether `/api/docs`,
`/api/redoc`, `/api/openapi.json` are exposed at all (only in non-production).
Getting the variable name wrong means both silently do nothing (the config
model ignores unknown keys) — the container boots with `APP_ENV=development`
regardless of what you set `ENVIRONMENT` to, insecure defaults are accepted,
and the API docs stay exposed.

---

## 3. One-Command Production Init

```bash
chmod +x scripts/setup/init_production.sh
sudo scripts/setup/init_production.sh
```

This script:
1. Creates the Docker network
2. Starts all services in production mode
3. Runs Alembic migrations
4. Creates the admin user (prompts for email/password)
5. Pulls the Ollama model
6. Runs the data pipeline
7. Validates all services are healthy

---

## 4. SSL Certificate Setup

`nginx/default.conf` expects real certs at `/etc/nginx/ssl/fullchain.pem` and
`/etc/nginx/ssl/privkey.pem` inside the container, mounted read-only from
`./nginx/ssl` on the host (see the `nginx` service's volumes in
`docker-compose.yml`). `nginx/Dockerfile` bakes in a self-signed placeholder
at that same path purely so the image works out of the box in local dev —
the volume mount below shadows it, so **populate `nginx/ssl/` before
starting the `nginx` service**, or it will boot with the placeholder (or,
once the mount is in place, fail to start if `nginx/ssl/` is empty).

### Option A — Let's Encrypt (recommended for public servers)

```bash
# Install certbot
sudo apt install certbot -y

# Stop nginx temporarily (no-op if it isn't running yet)
docker compose stop nginx

# Issue certificate
sudo certbot certonly --standalone -d yourdomain.com -d www.yourdomain.com

# Copy certs into the volume nginx actually mounts
mkdir -p nginx/ssl
sudo cp /etc/letsencrypt/live/yourdomain.com/fullchain.pem nginx/ssl/fullchain.pem
sudo cp /etc/letsencrypt/live/yourdomain.com/privkey.pem nginx/ssl/privkey.pem

# Start/restart nginx
docker compose -f docker-compose.yml -f docker-compose.prod.yml --profile production up -d nginx

# Auto-renewal (add to cron)
echo "0 3 * * * certbot renew --quiet && docker compose restart nginx" | sudo crontab -
```

### Option B — Self-signed (internal/staging only)

```bash
mkdir -p nginx/ssl
openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout nginx/ssl/privkey.pem \
  -out nginx/ssl/fullchain.pem \
  -subj "/CN=yourdomain.com"
```

---

## 5. Nginx Configuration

Update `nginx/default.conf` — replace `server_name _` with your domain:

```nginx
server_name yourdomain.com www.yourdomain.com;
```

Then reload:
```bash
docker compose exec nginx nginx -s reload
```

---

## 6. Start Production Stack

```bash
make prod
# OR
docker compose -f docker-compose.yml -f docker-compose.prod.yml --profile production up -d
```

---

## 7. Verify Deployment

```bash
# All services healthy?
docker compose ps

# Backend health endpoint (proxied by nginx at /health, not /api/health)
curl https://yourdomain.com/health

# Expected
# {"status":"healthy","app":"ChronoLegal","version":"1.0.0","environment":"production"}
```

Note: `/health` is a liveness check only — it confirms the backend process is
up and responding, not that Postgres/Redis/ChromaDB are reachable. A "healthy"
response does not by itself prove the database or cache are connected; check
`docker compose ps` (service healthchecks) and `docker compose logs backend`
for that.

Open in browser: `https://yourdomain.com`

---

## 8. GitHub Actions CI/CD

The `.github/workflows/cd.yml` pipeline automates deployment on every push to `main`.

### Setup

1. Add repository secrets in GitHub Settings → Secrets:

| Secret | Value |
|--------|-------|
| `GHCR_TOKEN` | GitHub Personal Access Token (write:packages) |
| `SSH_HOST` | Your server IP / hostname |
| `SSH_USER` | SSH username |
| `SSH_KEY` | Private SSH key (no passphrase) |
| `SSH_PORT` | SSH port (usually 22) |

2. The pipeline runs:
   - **CI** (`ci.yml`): lint → test → build (every push)
   - **CD** (`cd.yml`): build Docker images → push to GHCR → SSH into server → `docker compose pull && docker compose up -d` (on merge to `main`)

### SSH Key Setup
```bash
# Generate deployment key (on your local machine)
ssh-keygen -t ed25519 -f deploy_key -N ""

# Add public key to server
ssh-copy-id -i deploy_key.pub user@your-server

# Add private key to GitHub Secrets as SSH_KEY
cat deploy_key
```

---

## Monitoring

### Application Logs
```bash
# Live logs from all services
docker compose logs -f

# Backend only
docker compose logs -f backend

# Search for errors
docker compose logs backend | grep ERROR
```

### Container Resource Usage
```bash
docker stats
```

### Database Size
```bash
docker compose exec postgres psql -U chronolegal -d chronolegal_prod \
  -c "SELECT pg_size_pretty(pg_database_size('chronolegal_prod'));"
```

### ChromaDB Embedding Count
```bash
curl http://localhost:8001/api/v1/collections/legal_cases | python3 -m json.tool
```

---

## Backup & Restore

`scripts/backup/backup_db.sh` and `scripts/backup/restore_db.sh` wrap
PostgreSQL's own `pg_dump`/`pg_restore` (custom format, `-Fc` — compressed,
supports selective/parallel restore) via `docker compose exec postgres`, so
no extra tooling is required on the host or in any application image; the
`postgres:16-alpine` image already ships both binaries. This is a genuine,
tested capability — see `backend/tests/integration/test_backup_restore.py`
(full pg_dump → pg_restore round trip against disposable databases, verifying
both schema and data survive) and `backend/tests/unit/test_backup_retention.py`
(retention edge cases: zero/one/multiple backups, and the guarantee that the
newest backup is never deleted).

Those scripts target the docker-compose `postgres` service only. For a remote
database such as Supabase, use `scripts/backup/backup_supabase.sh` (below).

### Backing up a Supabase database

The free Supabase plan keeps **no restorable backups**, so back the database up
yourself. `scripts/backup/backup_supabase.sh` runs the host's `pg_dump`
(read-only) and writes a custom-format archive of the `public` schema —
ChronoLegal's tables plus `alembic_version`; Supabase's own `auth`/`storage`
schemas are not included. It never restores anything and never prints the
connection URL.

Prerequisites: the PostgreSQL client tools (`pg_dump`, `pg_restore`) at the
same or a newer major version than the server (Supabase dashboard →
Settings → Infrastructure shows the Postgres version).

```bash
# libpq URL: Supabase dashboard → Connect → Session pooler (port 5432).
# Not the app's postgresql+asyncpg:// URL, and not port 6543.
export CHRONOLEGAL_BACKUP_DATABASE_URL='postgresql://USER:PASSWORD@HOST:5432/postgres'
bash scripts/backup/backup_supabase.sh          # → backups/supabase/chronolegal_supabase_<UTC>.dump
unset CHRONOLEGAL_BACKUP_DATABASE_URL
```

The script exits non-zero and leaves no file if `pg_dump` fails, the dump is
empty, or `pg_restore --list` cannot read it. Keep copies off this machine
(`backups/` is local only).

**Verify a backup** (reads the file only):
```bash
pg_restore --list backups/supabase/chronolegal_supabase_<UTC>.dump | grep -E "TABLE (DATA )?public"
```

**Restore** — always into a new, empty database or Supabase project first,
check it, then point the app at it. Never restore over the live database
without a fresh backup of it:
```bash
pg_restore --no-owner --no-privileges --dbname='postgresql://USER:PASSWORD@NEW_HOST:5432/postgres' \
  backups/supabase/chronolegal_supabase_<UTC>.dump
```
Afterwards confirm `SELECT version_num FROM alembic_version` is the expected
head and the table row counts look right. Chroma vectors live outside
PostgreSQL (see "ChromaDB" below) and are not part of this backup.

### Backfills (data fixes for already-indexed judgments)

Three scripts in `backend/scripts/` correct judgments indexed before the
matching extraction fix. Each is a **dry run by default** (prints what would
change, writes nothing) and writes only with `--apply`. Run them from
`backend/`, in this order, and preview each one first:

1. **Back up both stores.** PostgreSQL with `scripts/backup/backup_supabase.sh`
   (above). Chroma: stop the backend, then copy the whole
   `CHROMA_PERSIST_DIRECTORY` folder (e.g. `backend/chroma_data`) somewhere
   safe.
2. **Judgment dates** — `scripts/backfill_judgment_dates.py`: decision date from
   the judgment's own header / "Decided on" / signature block instead of the
   first date found in the text.
3. **Judges** — `scripts/backfill_judges.py`: strips honorifics and merges
   duplicate mentions of one judge (e.g. "Dr. Anand, J." into "A.S. Anand").
4. **Passage dates** — `scripts/backfill_chunk_dates.py`: copies each case
   record's date (as `YYYY-MM-DD`) into its Chroma vectors' `date` metadata,
   without re-embedding. It reads the case records, so it must run **after**
   step 2. Keep the backend stopped while it runs with `--apply` (embedded
   Chroma must not be written by two processes at once).

```bash
.venv/Scripts/python.exe scripts/backfill_judgment_dates.py           # preview
.venv/Scripts/python.exe scripts/backfill_judgment_dates.py --apply   # write
# …then the same for backfill_judges.py and backfill_chunk_dates.py
```

### Creating a backup
```bash
make backup
# or directly:
set -a; source .env; set +a
bash scripts/backup/backup_db.sh
```
Writes a timestamped `.dump` file to `./backups` (override with
`BACKUP_DIR=/path make backup`), refusing to leave a partial file behind if
`pg_dump` fails or produces empty output. Retention defaults to 14 days
(`BACKUP_RETENTION_DAYS=0` disables pruning); the single most recent backup
is never deleted, even if every backup is older than the retention window.

### Listing backups
```bash
ls -lh backups/
```

### Restoring a backup
**Never restore over the live production database to "test" a backup.**
Always verify a backup by restoring into a fresh, disposable database name
first:
```bash
make restore BACKUP=backups/chronolegal_20260101T020000Z.dump DB=chronolegal_restore_check
```
`restore_db.sh` refuses to run if the target database already exists,
unless `FORCE=--force` is explicitly passed — that flag exists only for the
genuine disaster-recovery case (the real database is gone or corrupted and
must be rebuilt in place), not for routine verification.

### Verifying a restore
After restoring into a disposable database, confirm it's actually usable —
don't trust a `pg_restore` exit code alone:
```bash
docker compose exec -T -e PGPASSWORD="$POSTGRES_PASSWORD" postgres \
  psql -U "$POSTGRES_USER" -d chronolegal_restore_check -c "\dt"
docker compose exec -T -e PGPASSWORD="$POSTGRES_PASSWORD" postgres \
  psql -U "$POSTGRES_USER" -d chronolegal_restore_check \
  -c "SELECT version_num FROM alembic_version;"   # must show the current head
docker compose exec -T -e PGPASSWORD="$POSTGRES_PASSWORD" postgres \
  psql -U "$POSTGRES_USER" -d chronolegal_restore_check \
  -c "SELECT COUNT(*) FROM legal_cases;"
```
Then drop the disposable database once satisfied:
```bash
docker compose exec -T -e PGPASSWORD="$POSTGRES_PASSWORD" postgres \
  psql -U "$POSTGRES_USER" -d postgres -c "DROP DATABASE chronolegal_restore_check;"
```

### Recovering from a failed deployment or real data loss
1. Stop the backend so nothing writes to the database mid-restore:
   `docker compose stop backend`.
2. Restore the most recent good backup with `FORCE=--force` **into the real
   database name** (only once you've already verified that exact backup file
   restores cleanly into a disposable database, per above).
3. Run `docker compose exec backend alembic current` to confirm the restored
   database is still at the expected head revision before restarting traffic.
4. `docker compose start backend`.

### ChromaDB
ChromaDB persists to the `chromadb_data` Docker volume. It rebuilds from
`legal_cases`/`case_chunks` via the data pipeline (`make data-pipeline`), so
it is not part of the PostgreSQL backup above; a raw volume snapshot remains
an option if re-embedding from scratch is too slow to be an acceptable
recovery path:
```bash
docker run --rm -v chronolegal_chromadb_data:/data -v $(pwd)/backups:/backup \
  alpine tar czf /backup/chromadb_$(date +%Y%m%d).tar.gz /data
```

### Automating backups (cron)
No automated schedule is installed by anything in this repository — the
script above must be wired into cron (or a systemd timer) yourself:
```cron
0 2 * * * cd /path/to/chronolegal && set -a && . ./.env && set +a && bash scripts/backup/backup_db.sh >> /var/log/chronolegal-backup.log 2>&1
```

### Backup security
Treat backup files as sensitive production data — they contain full
database contents (including hashed passwords and any stored personal
data), not sanitized exports:
- `backups/` is gitignored (`.gitignore`); never commit a `.dump` file.
- Nothing in `docker-compose.yml`/nginx mounts or serves `backups/` — it is
  not reachable over HTTP by nginx, the frontend, or any other container.
- `backup_db.sh` writes backups `chmod 600` and the directory `chmod 700`.
- Database credentials are read from the environment (`.env`) at run time
  and are never written into a script, a backup filename, or a log line.

### Off-host replication (`sync_offhost.sh`)
**A backup living only in `./backups` on the same host as the database is
not disaster-recovery coverage** — it protects against database/container
corruption or an operator mistake, but not against loss of the host itself
(disk failure, accidental deletion, host compromise, the VM/server being
destroyed).

`scripts/backup/sync_offhost.sh` closes this gap without committing to any
specific cloud provider: it's plain `rsync` over SSH to any remote host you
already control (a second server, a NAS, a storage-only VPS, etc.) — no new
SDK or cloud subscription required. It is **disabled by default** (a no-op,
exit 0) unless you set:
```bash
OFFHOST_BACKUP_HOST=backup-user@backup-host.example.com
OFFHOST_BACKUP_PATH=/remote/path/to/store/backups
# optional:
OFFHOST_SSH_KEY=/path/to/private_key
```
Chain it after a backup in cron:
```cron
0 2 * * * cd /path/to/chronolegal && set -a && . ./.env && set +a && bash scripts/backup/backup_db.sh && bash scripts/backup/sync_offhost.sh >> /var/log/chronolegal-backup.log 2>&1
```
It never deletes a local backup — it only ever adds a remote copy — so a
failed sync (network issue, remote host down, wrong path) leaves local
backups completely intact; it just means off-host coverage is stale until
the next successful run. `rsync --checksum` verifies each transferred file
by content hash, not just size/timestamp, so a corrupted transfer gets
re-copied rather than silently accepted.

**As shipped, no off-host destination is configured** — this script is the
mechanism, not a working destination. You must point `OFFHOST_BACKUP_HOST`/
`OFFHOST_BACKUP_PATH` at real infrastructure you control before off-host
replication is actually happening.

---

## Redis

The backend reads `REDIS_URL`; when it is not set, the URL is built from
`REDIS_HOST` (default `redis`, the docker-compose service name),
`REDIS_PORT`, `REDIS_PASSWORD` and `REDIS_DB`. There is no setting that turns
Redis off — so on a machine without that host (e.g. local development
outside Docker) the backend logs one warning at startup:

```
Redis host 'redis:6379' does not resolve. Caching falls back to this process's memory …
```

and then never tries Redis on a request (a failed lookup costs ~2.7 s on
Windows); it re-checks in the background every 30 minutes and switches back
once the host resolves. That is fine for a single local process.

**Production needs a reachable Redis.** Point `REDIS_URL` (or `REDIS_HOST`
and friends) at a real instance. Without one:

- caches (query rewrites, query embeddings, suggestions) are per process, so
  each worker warms its own and nothing survives a restart;
- the refresh-token denylist fails closed, so every token refresh is
  rejected and users must sign in again when their access token expires
  (60 minutes) — and revocations cannot be shared between workers.

---

## Scaling

### Multiple Backend Workers
```yaml
# docker-compose.override.yml
services:
  backend:
    deploy:
      replicas: 4
```

Update Nginx upstream to round-robin across replicas.

### External LLM (recommended for production)
Switch from local Ollama to OpenAI/Anthropic for:
- Faster responses (no local GPU required)
- Better answer quality
- No model management overhead

```dotenv
LLM_PROVIDER=openai
LLM_MODEL=gpt-4o-mini
OPENAI_API_KEY=sk-...
```

Cost estimate at gpt-4o-mini: ~$0.002 per query.

### Managed Databases
For production at scale, replace Docker-hosted databases:
- PostgreSQL → AWS RDS / Supabase / Neon
- Redis → AWS ElastiCache / Upstash
- ChromaDB → Qdrant Cloud / Weaviate Cloud

Update connection strings in `.env`.

---

## Updating ChronoLegal

```bash
# Pull latest changes
git pull origin main

# Rebuild and restart
docker compose up --build -d

# Run any new migrations
docker compose exec backend alembic upgrade head
```

---

## Rollback

```bash
# Roll back to previous image (if using GHCR tags)
docker compose pull backend:v1.2.0
docker compose up -d

# Roll back database migration
docker compose exec backend alembic downgrade -1
```

---

## College Demo Deployment (Free-Tier: Render + Supabase + Groq)

This is a separate, additive deployment path for a low-traffic college
demonstration — it does not replace anything above. The self-hosted Docker
Compose stack documented in the rest of this file remains the primary,
fully-featured deployment; nothing in this section changes it.

```
                    ┌─────────────────┐
                    │ Render Static   │
                    │ React + Vite    │
                    └────────┬────────┘
                             │
                             ▼
                    ┌─────────────────┐
                    │ Render Backend  │
                    │ FastAPI         │
                    │                 │
                    │ RAG             │
                    │ ├─ Chroma       │
                    │ ├─ Embeddings   │
                    │ ├─ Retrieval    │
                    │ └─ Reranker     │
                    └──────┬─────┬────┘
                           │     │
                   ┌───────┘     └────────┐
                   ▼                       ▼
             ┌─────────────┐        ┌───────────┐
             │  Supabase   │        │   Groq    │
             │ PostgreSQL  │        │    LLM    │
             └─────────────┘        └───────────┘
```

The judgment cases are the knowledge base: they're chunked, embedded with a
HuggingFace model, and stored in an embedded Chroma vector index. A user
question is embedded the same way, matched against that index (with
optional BM25 hybrid fusion and cross-encoder reranking), and only the
retrieved judgment chunks — never the model's general knowledge — are
handed to Groq to generate an answer. Citations returned alongside the
answer point back to the exact retrieved case/chunk. None of this pipeline
changes for this deployment path; only *where* it runs does.

No Redis, no Ollama, no nginx, no Kubernetes, no microservices. Nothing here
makes OpenAI mandatory — Groq is the LLM provider for this path, and the
existing OpenAI/Anthropic/Ollama providers remain fully intact and
selectable via `LLM_PROVIDER` for anyone self-hosting instead.

`render.yaml` at the repo root is a Render Blueprint that creates both
services (backend + frontend) in one step — see it for the exact, currently
correct field values; this section explains the reasoning.

### A free-tier-specific config choice: EMBEDDING_MODEL

The app's default embedding model, `BAAI/bge-large-en-v1.5`, is a
335M-parameter model (~1.3GB of weights alone). Render's free web service
has a hard **512MB RAM** ceiling — the default model would very likely crash
the service during startup warmup. `render.yaml` overrides
`EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2` instead: still a
real, standard model through the exact same `EMBEDDING_PROVIDER=huggingface`
code path (no code change), and the same model already proven to correctly
retrieve relevant legal text in this repo's real (non-mocked) RAG retrieval
integration test (`backend/tests/integration/test_embedding_retrieval.py`).
This is a configuration choice for the free tier, not an architecture
change — self-hosted Docker Compose deployments keep the larger default
model untouched.

### Required environment variables

See `render.yaml` for the authoritative list (most are pre-filled by the
Blueprint). The values that must be entered manually, never committed:

```
POSTGRES_HOST      <- from Supabase, Session Pooler (see below)
POSTGRES_PORT      <- from Supabase, Session Pooler
POSTGRES_DB        <- from Supabase, Session Pooler
POSTGRES_USER      <- from Supabase, Session Pooler
POSTGRES_PASSWORD  <- from Supabase, Session Pooler
GROQ_API_KEY       <- from console.groq.com
CORS_ORIGINS       <- the actual Render Static Site URL, once known
VITE_API_BASE_URL  <- the actual Render backend URL + /api/v1, once known
```

`VITE_WS_BASE_URL` is intentionally not introduced — the frontend has no
WebSocket client code; chat streaming uses Server-Sent Events over a plain
`fetch()` call, not a WebSocket.

### Where secrets are entered

Never in this repo. The Render Blueprint wizard prompts for every
`sync: false` value in `render.yaml` (the `POSTGRES_*` values and
`GROQ_API_KEY`) at Blueprint-apply time; `SECRET_KEY`/`JWT_SECRET_KEY`/
`REDIS_PASSWORD` are auto-generated (`generateValue: true`) and never seen
by anyone. `VITE_API_BASE_URL` goes into the frontend static site's own
environment variables in the Render dashboard.

### Deploying via the Blueprint

1. In the Render dashboard: New → Blueprint → connect this GitHub repo. It
   reads `render.yaml` and creates both `chronolegal-backend` (Docker web
   service) and `chronolegal-frontend` (static site).
2. Fill in the prompted values: the five `POSTGRES_*` fields (from
   Supabase's Session Pooler, not Direct Connection — see below) and
   `GROQ_API_KEY`.
3. Apply. Once the backend has a URL, set `CORS_ORIGINS` on it and
   `VITE_API_BASE_URL` on the frontend to each other's real URLs, then
   redeploy both.
4. Confirm `GET https://<your-backend>.onrender.com/health` returns
   `{"status": "healthy", ...}`.

### Connecting Supabase PostgreSQL

The application already expects generic `POSTGRES_HOST` / `POSTGRES_PORT` /
`POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` (see
`backend/app/core/config.py`'s `Settings.build_database_url`), which already
assembles the correct `postgresql+asyncpg://...` URL SQLAlchemy's async
engine and Alembic both need — no database-layer code change was required
or made for this.

**Use the Session Pooler, not the Direct Connection.** Supabase's Direct
Connection host requires IPv6, which Render (like most PaaS hosts) does not
support for outbound connections — the connection will simply fail. The
Session Pooler is Supabase's own documented recommendation for exactly this
situation (a persistent, long-running, IPv4-only backend process — as
opposed to the Transaction Pooler, aimed at short-lived serverless
functions). Get it from Supabase's dashboard: Project Settings → Database →
Connect → "Session pooler" tab. It has a different host
(`aws-0-<region>.pooler.supabase.com`), a different username format
(`postgres.<project-ref>`), but the same `POSTGRES_HOST`/`PORT`/`DB`/`USER`/
`PASSWORD` shape the app already expects — no code change needed.

Standard Postgres extensions this app's own init script normally creates
(`uuid-ossp`, `pg_trgm`, `btree_gin` — see
`database/migrations/001_initial_schema.sql`) do not run automatically
against a managed database like Supabase. Create them once, manually, via
Supabase's SQL Editor, if not already present:

```sql
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";
CREATE EXTENSION IF NOT EXISTS "btree_gin";
```

Then let the backend's own startup (`run_migrations()` in
`backend/app/core/database.py`) apply Alembic migrations as it already does
on every boot.

### Configuring CORS

Set `CORS_ORIGINS` on the backend to the exact Render Static Site URL once
it's known (not `*` — `Settings._validate_production_secrets` already
blocks `CORS_ORIGINS=*` combined with `CORS_ALLOW_CREDENTIALS=true` in
production).

### Limitations of this free/low-cost hosted architecture

- **Cold starts**: Render's free web services spin down after 15 minutes of
  inactivity and take roughly a minute to wake back up on the next request.
  Acceptable for a demo; not something this architecture tries to
  eliminate.
- **Embedded Chroma is ephemeral**: `CHROMA_MODE=embedded` persists to local
  disk (`CHROMA_PERSIST_DIRECTORY`), which Render's free tier does not
  guarantee to retain across restarts/redeploys/spin-downs. The existing
  demo bootstrap (`_ensure_demo_data_ready()` in `backend/app/main.py`)
  already handles this: on startup, if `legal_cases` is empty it reseeds
  the small sample dataset, and if the Chroma collection is empty it
  re-embeds everything — using the existing seed file and embedding
  pipeline, nothing new invented for this.
- **HuggingFace embeddings and free-tier RAM**: see the EMBEDDING_MODEL
  section above — the free-tier deployment uses a smaller real model
  specifically because the production default does not fit in 512MB.
- **Redis is intentionally not provisioned**: rate limiting is already
  in-memory (no Redis dependency), and every caching call site already
  degrades gracefully without it. The one real, disclosed trade-off: the
  refresh-token revocation denylist (`backend/app/core/security.py`) fails
  closed by design — without Redis, `/auth/refresh` always fails, so demo
  users stay logged in for the access token's natural lifetime
  (`JWT_ACCESS_TOKEN_EXPIRE_MINUTES`, 60 minutes by default) and then need
  to log in again. This is not a weakened security behavior; it's the
  existing fail-closed design doing exactly what it's supposed to when
  Redis isn't there.
- **Demo dataset**: the seeded dataset is the existing small set of landmark
  cases in `database/seeds/01_sample_cases.sql` (six cases) — enough to
  demonstrate search/RAG/chat, not a production-scale corpus.
