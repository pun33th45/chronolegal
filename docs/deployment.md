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

- [ ] **Real Redis in production.** No Redis is configured in any verified
  deployment yet. Without one, every token refresh is refused (503, fails
  closed) and users must sign in again when the 60-minute access token
  expires. The code is ready; follow "Managed Redis (Upstash) on Render"
  below, then run its verification steps.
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
  the change receives new tokens. Other open tabs of the same browser pick
  up those tokens from the shared saved session at their next refresh.
- **Each refresh token works once.** Tabs of one browser share the saved
  session: a tab refreshes with the newest saved token, and if another tab
  used it a moment earlier, it adopts that tab's new tokens instead of
  signing out (`frontend/src/services/api.ts`).
- **Per-user rate limits** apply to the routes that call the LLM or do heavy
  work. Override them with environment variables:

  | Setting | Default | Routes |
  |---|---|---|
  | `RATE_LIMIT_LLM` | `20/minute` | **one budget per user, shared** by chat, chat stream, summary, compare, timeline, temporal extraction and NER |
  | `RATE_LIMIT_UPLOAD` | `10/hour` | upload |
  | `RATE_LIMIT_VERIFY` | `30/minute` | claim verification |

  Counters are kept in process memory by default (`RATE_LIMIT_STORAGE=memory`):
  correct for one worker, reset on restart. `render.yaml` and
  `docker-compose.deploy.yml` set `RATE_LIMIT_STORAGE=redis`, which shares
  them through Redis (see "Redis" below).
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

### What Redis is used for

| Use | Keys | If Redis is unreachable |
|---|---|---|
| Single-use refresh tokens: each refresh token works once; logout revokes it | `chronolegal:rt_deny:<jti>`, kept until the token would expire | **Fails closed.** `/auth/refresh` answers 503 (`Retry-After: 30`) and the token is not used up; `/auth/logout` answers 503 (the token stays valid until it expires). The frontend keeps the user signed in on a 503 and tries again on the next request. |
| Rate-limit counters, when `RATE_LIMIT_STORAGE=redis` | `LIMITS:*` | The **same limits** are enforced from each process's memory (never no limit), with a warning in the log; Redis is re-checked with back-off and used again once it answers. |
| Caches (query rewrites, embeddings, suggestions, answers) | `chronolegal:*` | Each process uses its own memory, with a 5-minute circuit breaker so requests do not wait on Redis. |

A refresh-token check never waits for that circuit breaker: each one asks
Redis again, bounded by `REDIS_CONNECT_TIMEOUT_SECONDS` and
`REDIS_SOCKET_TIMEOUT_SECONDS` (3 s each), so refresh works again as soon as
Redis does.

Rotation is a single atomic `SET NX` per refresh, so two requests racing
with the same refresh token cannot both succeed. Rate-limit counting is one
atomic Lua script per request (INCR and EXPIRE together). That client is
synchronous, so with Redis storage the check runs in a worker thread: a
slow Redis delays only the limited request, not other requests or
streams. Keys name the endpoint, never the URL (so a different case id does
not get a fresh allowance).

Why rate limits fall back to memory instead of refusing requests: the
deployment runs one process (embedded Chroma), so during an outage the
in-memory limits are exactly as strict as the shared ones, per user and
per IP as before. With N processes they would be at most N times looser,
never absent. Refusing instead would turn a Redis outage into a total
outage, sign-in included.

### Settings

| Variable | Production value | Notes |
|---|---|---|
| `REDIS_URL` | `rediss://default:<password>@<endpoint>:6379` | Secret: enter it in the dashboard, never in a file. `rediss://` is TLS; the app requires the certificate to be valid **and** issued for that host name (redis-py 5 does not check the host name by default). |
| `REDIS_REQUIRE_TLS` | `true` (`render.yaml`) | Production startup refuses a `redis://` URL, or any `ssl_*` option in the URL (such options would override the checks above). The URL is never printed. |
| `RATE_LIMIT_STORAGE` | `redis` | `memory` (the default) keeps counters per process. |
| `REDIS_CONNECT_TIMEOUT_SECONDS`, `REDIS_SOCKET_TIMEOUT_SECONDS` | `3` (default) | Upper bound on any single Redis call. |
| `REDIS_PASSWORD` | generated (`render.yaml`) | Only satisfies the production default-secret check; the connection uses `REDIS_URL`. |

Without `REDIS_URL`, the URL is built from `REDIS_HOST` (default `redis`, the
compose service name), `REDIS_PORT`, `REDIS_PASSWORD` and `REDIS_DB`. On a
machine where that host does not resolve (local development outside
Docker), the backend logs one warning at startup, keeps caches in memory,
and refuses token refresh at once (no timeout) until the host resolves; it
re-checks every 30 minutes.

### Choosing a provider

Compared on 5 Dec 2026 from the providers' own pages; check them again
before signing up, because free tiers change.

| | Upstash Redis (free) | Redis Cloud (free, 30 MB) |
|---|---|---|
| Memory | 256 MB | 30 MB |
| Usage cap | 500,000 commands a month; 10 GB bandwidth | 100 ops/s; 5 GB bandwidth |
| Connections | up to 10,000 | 30 |
| TLS | yes | **not available on the free plan** |
| Persistence | yes (block storage) | no backups on free |
| Eviction | off by default | — |
| Inactivity | archived after 30 days unused (with warning emails; data kept as a backup) | free databases may be deleted when inactive |
| Availability | no SLA on free or pay-as-you-go | best effort |

**Recommendation: Upstash.** It is the only one of the two whose free tier
has TLS, which a connection from Render over the internet needs. Its
standard Redis protocol works with redis-py and the rate-limit library
(including Lua scripts). The free tier's 500,000 commands a month is
enough for a demo. Each refresh, logout or rate-limited request is one
command, and a chat question makes a few cache calls. If usage grows,
pay-as-you-go ($0.20 per 100,000 commands) removes the cap without
changing anything here. Render Key Value is the alternative if you want
Redis inside Render's private network; its free instance has no
persistence.

Sources: https://upstash.com/pricing/redis, https://upstash.com/docs/redis/overall/pricing,
https://upstash.com/docs/redis/help/faq, https://redis.io/pricing/,
https://redis.io/docs/latest/operate/rc/subscriptions/view-essentials-subscription/essentials-plan-details/,
https://redis.io/docs/latest/operate/rc/security/database-security/tls-ssl/,
https://render.com/docs/key-value.

### Managed Redis (Upstash) on Render

Needs your approval: creating the account and the database, and entering
the secret. None of this has been done or verified.

1. In Upstash, create a Redis database in the region closest to the
   Render service's region (each rate-limited request waits for one Redis
   round trip). Leave **eviction off**: an evicted refresh-token record
   would let that token be used again. Every key the app writes has a TTL,
   so memory stays bounded.
2. Copy the database's TLS connection string (`rediss://default:...@...:6379`).
3. In the Render dashboard, set `REDIS_URL` to it (Environment, as a secret).
   `REDIS_REQUIRE_TLS=true` and `RATE_LIMIT_STORAGE=redis` come from
   `render.yaml`. Redeploy.
4. Do not paste the URL into chat, tickets, logs or files in the repository.

### Verifying after deployment

1. **Connectivity.** The startup log shows `Redis connection verified`.
   Then call the backend's `GET /health/redis` (on Render, the service URL;
   with `docker-compose.deploy.yml`, `docker compose exec backend curl -s
   localhost:8000/health/redis`, because nginx proxies only `/health`).
   Expected: `200 {"session_store": "ok", "rate_limit_storage": "redis"}`.
   The platform health check stays `/health`: a Redis outage must not
   restart the service, and pinging Redis on every probe would use up the
   free command quota.
2. **Refresh works.** Sign in, then in the browser's developer tools call
   `POST /api/v1/auth/refresh` with the stored refresh token: expect 200 and
   new tokens. Send the *same* old token again: expect 401. Or wait more
   than 60 minutes on an open page: you should stay signed in.
3. **Logout revokes.** Sign in, note the refresh token, sign out, then
   refresh with that token: expect 401.
4. **Shared rate limits.** In Upstash's data browser, keys starting with
   `LIMITS` appear after a chat question. Across a restart, the count
   continues: with `RATE_LIMIT_LLM` temporarily set to `2/minute`, ask two
   questions, restart the service, and the third question within the minute
   gets 429. Restore the setting afterwards. (The backend runs one worker,
   so "shared across workers" means across restarts and instances; the
   unit tests cover several workers.)

### When Redis is unavailable

- **Symptoms:** `/health/redis` answers 503; the log shows `Refresh
  refused: the session store (Redis) is unavailable` and `Rate limit storage
  unreachable - falling back to in-memory storage`. Users stay signed in
  until their access token expires (up to 60 minutes), then see errors
  until Redis is back; they are not signed out by a 503.
- **Recovery:** check the provider's status page and the database (quota
  reached? archived for inactivity?). Once Redis answers, refresh and
  shared counters resume by themselves, without a restart. If the
  database was recreated, update `REDIS_URL` and redeploy.
- **Data loss:** see the next section.
- **Quota:** if the Upstash free quota runs out, writes fail, and refresh
  fails closed as above. Switch the database to pay-as-you-go.

### Redis data loss

Single use is only as durable as Redis. If Redis loses its records (data
lost, database recreated or flushed, restored from an older backup):

| Token | After the loss |
|---|---|
| A refresh token already rotated (used) | **Accepted once more**, until it expires (up to 30 days). Whoever holds a copy gets a new, working session. |
| A refresh token revoked by logout | **Accepted again** until it expires. |
| Any token issued before a password change | Still refused: the password fingerprint is checked against the database, not Redis. |
| Any token of a deactivated account | Still refused (checked against the database). |
| Access tokens | Unaffected (they never used Redis; they expire after 60 minutes). |

So the guarantee is "each refresh token works once while Redis keeps its
data", not exactly-once under arbitrary data loss. The exposure matters only
to someone who already holds a copy of an old refresh token (for example
from a shared or stolen device).

How likely: Upstash keeps data on persistent storage, but the free tier has
no SLA, and a free database unused for 30 days is archived (restorable from
a backup, which may be older). `docker-compose.deploy.yml` keeps an
append-only file on the `redis_data` volume (up to about one second of
writes can be lost in a crash); deleting that volume loses everything.

What to do after a known loss: rotate `JWT_SECRET_KEY` (needs your
approval). Every token becomes invalid and all users sign in again, which
closes the gap completely.

Stronger protection, proposed but **not implemented**: a "session epoch"
kept in Redis, a random id written once (`SET NX`) and carried as a claim
in every refresh token. After a data loss the epoch is new, so every
refresh token issued before it is refused: users sign in again instead of
old tokens working. No database migration. The cost: issuing tokens needs
Redis (sign-in would have to tolerate an outage by issuing tokens that
cannot be refreshed). Alternatively, a refresh-session table in Postgres
removes the dependency on Redis durability, but needs a migration.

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

## Hosted Deployment (Render + Neon + Upstash + Vercel)

`render.yaml` at the repo root is a Render Blueprint for the **backend
only**; it is the authoritative list of settings. Nothing in this section
has been deployed or verified yet.

```
   Browser ──► Vercel (React + Vite build, frontend/)
                  │  HTTPS, VITE_API_URL
                  ▼
           Render web service "chronolegal-backend" (Docker, Singapore)
           FastAPI, one process; LegalBERT + reranker baked into the image
           Persistent disk /var/data: Chroma index + uploaded files
              │                    │                       │
              ▼                    ▼                       ▼
     Neon PostgreSQL        Upstash Redis (TLS)       Groq (LLM)
     DATABASE_URL,          REDIS_URL: single-use
     verify-full TLS        refresh tokens, shared
                            rate-limit counters
```

The self-hosted path (`docker-compose.deploy.yml`) is described earlier in
this file and is unaffected.

### The backend service

| Setting | Value (from `render.yaml`) |
|---|---|
| Name, branch | `chronolegal-backend`, deployed from `ui-revamp` |
| Runtime | Docker: production stage of `backend/Dockerfile` (context `backend/`); no build command |
| Start | the Dockerfile's command: `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --loop uvloop` |
| Plan, region, instances | `standard` (paid), `singapore`, 1 |
| Health check | `/health` (does not touch Redis or the database) |
| Disk | `chroma-data` at `/var/data`, 1 GB (paid): `CHROMA_PERSIST_DIRECTORY=/var/data/chroma`, `UPLOAD_DIR=/var/data/uploads` |

Why `standard` and one instance: LegalBERT, the reranker and torch need
about 1-1.3 GB of RAM, persistent disks are not available on the free
plan, and embedded Chroma must be opened by a single process.

### Values entered in the Render dashboard

Never committed. The Blueprint prompts for every `sync: false` key:

| Variable | Where it comes from |
|---|---|
| `DATABASE_URL` | Neon: the **direct** endpoint, as `postgresql+asyncpg://...` with **no query string** (see "Formatting the Neon `DATABASE_URL`" below) |
| `REDIS_URL` | Upstash: the TLS URL `rediss://default:<password>@<endpoint>:6379` (see "Managed Redis (Upstash) on Render") |
| `GROQ_API_KEY` | console.groq.com |
| `CORS_ORIGINS` | the exact Vercel origin, e.g. `https://chronolegal.vercel.app` (no trailing slash; never `*`) |
| `PUBLIC_UPLOADER_IDS` | the user ids whose uploads every signed-in user may read (the demo corpus) |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`, `FRONTEND_URL` | optional; leave all empty to deploy without Google sign-in. If set, production requires `https://` for the redirect and frontend URLs. |

`SECRET_KEY`, `JWT_SECRET_KEY`, `REDIS_PASSWORD` and `POSTGRES_PASSWORD`
are generated by Render (`generateValue: true`). The last two only satisfy
the production check that refuses built-in default secrets; the
connections use `REDIS_URL` and `DATABASE_URL`, which take precedence in
the app and in migrations.

#### Formatting the Neon `DATABASE_URL`

The connection string Neon's console shows does not work as-is. Change it
in three ways before pasting it into Render:

1. **Use the direct endpoint.** Turn off "Connection pooling" in Neon's
   connection dialog; the host name must not contain `-pooler`.
2. **Change the scheme** from `postgresql://` to `postgresql+asyncpg://`.
3. **Delete the query string**: everything from `?` onwards, including
   `sslmode=require` and `channel_binding=require`. The asyncpg driver
   rejects those parameters, so the startup migration, and with it the
   service, would fail to start.

TLS stays on: the app verifies the server certificate and host name itself,
because `render.yaml` sets `DATABASE_SSL=verify-full`. Do not change that
setting, and do not put any TLS option back into the URL.

Example (fake host and credentials):

```
Neon shows:  postgresql://app_user:example-password@ep-example-000000-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require
Enter:       postgresql+asyncpg://app_user:example-password@ep-example-000000.ap-southeast-1.aws.neon.tech/neondb
```

### Before the first deploy

1. **Push** the `ui-revamp` branch (the Blueprint deploys that branch).
2. **Neon schema.** Every start runs `alembic upgrade head` against
   `DATABASE_URL`. Confirm the Neon database is already at the latest
   revision so that the first start does not change its schema.
3. **Upstash.** The database must be in Singapore (the backend's region)
   with eviction off.

### Deploying via the Blueprint

1. Render dashboard, in the ChronoLegal project: New → Blueprint → this
   GitHub repository. It creates `chronolegal-backend` only.
2. Enter the dashboard values above, then apply. The first build bakes in
   the models and takes several minutes; startup then warms them up before
   the service answers.
3. **Seed the disk** with the existing index: copy the contents of
   `backend/chroma_data/` (about 84 MB) into `/var/data/chroma`, for
   example over Render's SSH access, then restart. Until then search and
   chat find nothing: startup does **not** rebuild an empty index. (That
   happens only with `DEMO_DATA_SEEDING_ENABLED=true`, which stays off: it
   would also load sample cases into an empty database.)
4. Google sign-in, if used: add
   `<service URL>/api/v1/auth/google/callback` as an authorised redirect URI
   in Google Cloud Console and set `GOOGLE_REDIRECT_URI` to exactly that.

### Frontend on Vercel

Set `VITE_API_URL` in the Vercel project to the Render service origin
(`https://<service>.onrender.com`; `/api/v1` is appended automatically),
then redeploy: the value is built into the bundle, and the production
build fails without it. `frontend/vercel.json` rewrites every path to
`index.html` for client-side routing. The live Vercel site still serves an
older build until it is redeployed.

### After deploying

1. `GET <service URL>/health` returns `{"status": "healthy", ...}`.
2. `GET <service URL>/health/redis` returns
   `{"session_store": "ok", "rate_limit_storage": "redis"}`.
3. Sign in on the Vercel site; ask a question and check that its citations
   open the judgment.
4. Session and rate-limit checks: "Verifying after deployment" under
   "Redis" above.
5. `TRUSTED_PROXY_HOPS=1` assumes Render adds one `X-Forwarded-For` entry;
   check in the logs that two networks get different addresses.

### Known limitations of this deployment

- **One instance.** Embedded Chroma rules out scaling out; a service with a
  disk is also briefly unavailable while a new deploy starts.
- **Every start migrates.** `alembic upgrade head` runs on each start, so a
  deploy that adds a migration changes the Neon schema immediately.
- **Paid resources:** the `standard` instance and the disk. Upstash's free
  tier has a monthly command quota (see "Choosing a provider").
- **Neon Free compute hours.** According to Neon's plan documentation, the
  Free plan includes 100 CU-hours per project per month, counted as compute
  size × hours running. Free-plan computes suspend after 5 minutes of
  inactivity (this cannot be disabled), autoscale up to 2 CU, and once the
  CU-hours run out, the compute is suspended until the next billing period
  or an upgrade. The backend runs `SELECT 1` on its pooled connections
  every 60 seconds (`DATABASE_KEEPALIVE_SECONDS`, default `60`;
  `render.yaml` does not change it). Neon's documentation does not define
  "inactivity", so it is **unverified** whether these queries prevent the
  compute from reaching 5 idle minutes while the service runs. As an
  **estimate only**: running continuously at 0.25 CU (the smallest size in
  Neon's compute table) would use about 180 CU-hours in a month (0.25 ×
  ~730 hours), more than the allowance. Actual use depends on the sizes
  Neon autoscales to and the time spent at each; time above
  0.25 CU uses the allowance faster. Before treating this as a sustainable
  free deployment, either use a paid Neon plan or decide how the database
  may suspend (for example a longer keepalive interval, or `0` to turn the
  keepalive off, at the cost of slower first requests after idle periods).
  Neither is configured today.
- **Redis data loss** reopens used refresh tokens until they expire: see
  "Redis data loss".
