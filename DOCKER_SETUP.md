# Running ChronoLegal with Docker on Windows

**Normal use:**
1. Double-click **`START_CHRONOLEGAL.bat`**.
2. Wait for `READY`. The browser opens **http://localhost:8180** by itself.

> **Port:** the site is published on `127.0.0.1:8180` (the launcher default,
> `APP_PORT`). Don't use 8080 on this laptop: Windows reserves port ranges at
> boot (it has reserved 8044–8143, which includes 8080), and Tailscale Funnel
> targets `http://127.0.0.1:8180`. Whatever port you choose, Funnel must point
> at the same one (`tailscale funnel --bg <port>`).
3. When you've finished, double-click **`STOP_CHRONOLEGAL.bat`**. Your data
   is kept.

## What runs
`docker-compose.deploy.yml`, Compose project `chronolegal`, starts three
containers:

| Service | What it does | Reachable from |
|---|---|---|
| `web` | nginx: serves the website, and forwards `/api`, `/ws` and `/health` to the backend | **This computer only**, at `127.0.0.1:8180` (`APP_PORT`) |
| `backend` | FastAPI: LegalBERT + BM25 retrieval, reranker, Groq LLM, NLI claim verifier. The AI models are built into the image; nothing is downloaded at start. | Docker network only |
| `redis` | Sessions and rate limits, password-protected | Docker network only |

**Outside Docker:**
- **Database:** your hosted PostgreSQL (Neon), from `DATABASE_URL`.
- **Language model:** Groq.

**You need an internet connection for:** sign-in, chat answers, and
anything else that reads the database.

**The retrieval settings are unchanged from the evaluated configuration:**
`TOP_K_RETRIEVAL=6`, `HYBRID_BM25_CANDIDATES=10`, `TOP_K_RERANKED=5`,
`SIMILARITY_THRESHOLD=0.6`. Experimental case detection isn't part of this
code.

## First-time setup (once per computer)
1. **Install Docker Desktop.** Give it at least 6 GB of memory (Settings →
   Resources). The backend needs about 4 GB.
2. **Create `backend\.env`** from `docker.env.example` in the project root,
   and fill in each `<...>`:
   - `SECRET_KEY`, `JWT_SECRET_KEY`, `REDIS_PASSWORD` and `POSTGRES_PASSWORD`:
     long random strings. Production mode refuses defaults and empty values.
   - `DATABASE_URL`: your Neon **direct** endpoint, as
     `postgresql+asyncpg://...`, with `DATABASE_SSL=verify-full`. See
     `docs/deployment.md`, "Formatting the Neon `DATABASE_URL`".
   - `GROQ_API_KEY`: from console.groq.com. The free tier has a daily token
     quota; one chat answer uses roughly 2,000–4,000 tokens.
   - **Optional:** the Google Sign-In values. Leave them empty to use email
     and password only.

   Never commit `backend\.env`, and never share it.
3. **Check the database migration first.** The backend runs
   `alembic upgrade head` against `DATABASE_URL` on **every** start.
   - The launcher allows only the migrations it was verified with, up to
     `0003`. If the code ever gains another one, it stops.
   - For a new or different database, follow `docs/demo-deployment.md` §4
     first.
4. **First launch:** double-click `START_CHRONOLEGAL.bat`. If the images
   don't exist yet, Docker builds them once. That downloads several GB
   (PyTorch and the models; the backend image is about 10 GB), so expect a
   long wait. After that, a start took 60–75 s in testing.

**Judgments:** the vector index is in `backend\chroma_data` (1,362 passages
from 5 judgments, counted 2026-12-10; the research evaluation used a frozen
snapshot of 1,486 passages from 6).
- **Who can see them:** they were uploaded by two existing accounts, and an
  uploaded judgment is visible only to the account that uploaded it. **A
  new account starts with an empty library** and gets "not sufficient
  evidence" answers until it uploads judgments.
- **For the demo:** sign in with an account that uploaded them.

## Everyday use
| Task | How |
|---|---|
| Start | Double-click `START_CHRONOLEGAL.bat`. If Docker Desktop isn't running, the script starts it. |
| Start after code changes | In a terminal in the project folder: `START_CHRONOLEGAL.bat rebuild` |
| Stop | Double-click `STOP_CHRONOLEGAL.bat` |
| Status | `docker compose -p chronolegal -f docker-compose.deploy.yml ps` |
| Logs | `docker compose -p chronolegal -f docker-compose.deploy.yml logs -f backend` |

**What the start script checks, in order:**
1. Docker is installed and running.
2. `backend\.env` exists. The script never reads or prints it.
3. The database migrations are unchanged.
4. All three containers are **healthy**: `docker compose up --wait`, with a
   15-minute timeout.
5. The website answers.
6. The website reaches the backend.
7. Inside the backend: the database (migration revision and judgment count),
   Redis, and the vector index.

It opens the browser only when every check passes. Otherwise it prints the
container status, the last backend log lines and what to try.

**Running it again is safe.** It reuses the same three containers and
never creates duplicates.

**After a Docker Desktop restart or a reboot,** the containers start again
by themselves (`restart: unless-stopped`), unless you stopped them with
`STOP_CHRONOLEGAL.bat`. In that case, run `START_CHRONOLEGAL.bat`.

## Where your data lives
| Data | Location | Survives stop, restart and rebuild |
|---|---|---|
| Vector index | `backend\chroma_data` (bind mount) | Yes |
| Uploaded judgment files | `backend\uploads` (bind mount) | Yes |
| Benchmark results | `benchmark_results\` (bind mount) | Yes |
| Users, judgments' metadata, chat history | The hosted database | Yes (not on this computer) |
| Session and rate-limit state | Docker volume `chronolegal_redis_data` | Yes |

`STOP_CHRONOLEGAL.bat` runs `docker compose stop`. It never removes
containers or volumes.

**Never run `docker compose down -v`.** It deletes the Redis volume.

## Troubleshooting
| Symptom | What to do |
|---|---|
| "docker command was not found" | Install Docker Desktop, then sign out and back in to Windows. |
| "Docker Engine did not become ready" | Open Docker Desktop. If it's stuck, use its menu: Troubleshoot → Restart. Then run the start script again. |
| "backend\.env is missing" | See First-time setup, step 2. |
| "[STOP] … database migrations" | New migration code: review it first (`docs/demo-deployment.md` §4). |
| Containers not healthy / timed out | Check the backend log. A missing variable or a blocked startup is shown there; production mode explains insecure defaults. |
| "database not reachable" | Check the internet connection, and that the Neon project isn't paused or out of quota. |
| "ports are not available … access a socket in a way forbidden" / launcher says "Windows has reserved ports" | Windows (Hyper-V / WSL) reserved a port range that includes the chosen port (8044–8143 has been reserved on this laptop, so 8080 fails); the ranges change after a restart (`netsh interface ipv4 show excludedportrange protocol=tcp` lists them). Easiest: use a free port outside the reserved ranges — `set APP_PORT=127.0.0.1:<port>`, run `START_CHRONOLEGAL.bat`, then point Funnel at it: `tailscale funnel --bg <port>`. Or reserve the port for good, in **Command Prompt as Administrator**: `net stop winnat`, then `netsh int ipv4 add excludedportrange protocol=tcp startport=<port> numberofports=1`, then `net start winnat`. The public Vercel site works on any port as long as Funnel targets the same one. |
| "port is already allocated" | Something else uses the port (8180 by default); the launcher names the program. Close it, or run `set APP_PORT=127.0.0.1:<other port>` and then `START_CHRONOLEGAL.bat` in the same terminal, and point Funnel at it (`tailscale funnel --bg <other port>`). |
| Answers say "AI model is busy" / rate limited | Groq quota or per-minute limit. Wait 60 s and ask again. |
| The page loads but sign-in fails | Usually the database: see "database not reachable". |

## Relation to the public demo site
The public site uses this laptop as its backend, through Tailscale Funnel
to `http://127.0.0.1:8180` — the same port as `APP_PORT`. See `docs/demo-deployment.md`.
**Never point Funnel at 8080 on this laptop** (reserved by Windows; nothing listens
there). Check with `tailscale funnel status` or `bash scripts/demo/healthcheck.sh`.
- **Starting ChronoLegal here** also makes the backend available to that site.
- **Stopping it** takes the public site's backend offline.
- **The scripts don't change** Funnel, Vercel or any production setting.

**Start it with `START_CHRONOLEGAL.bat`, not a bare `docker compose up`.**
The launcher sets two variables that a hand-typed command would leave at
their defaults:

| Variable | Launcher value | Default without it |
|---|---|---|
| `APP_PORT` | `127.0.0.1:8180` (this computer only) | `8080` on every network interface — and 8080 may be reserved by Windows, so the start fails |
| `CORS_ORIGINS` | `http://localhost:<port>`, `http://127.0.0.1:<port>` (from `APP_PORT`), plus the 8080 pair, plus `https://chronolegal.vercel.app` | localhost only, so the public Vercel site's requests are refused |

To start the stack by hand, set both variables first, then run:

```bat
docker compose -p chronolegal -f docker-compose.deploy.yml up -d --wait
```
