# ChronoLegal — Zero-Cost Demo on Your Laptop

This guide runs the complete ChronoLegal application on your own laptop and
makes it reachable from the internet through **Tailscale Funnel**, without
paying for hosting. It uses the existing self-hosted stack,
`docker-compose.deploy.yml`, unchanged.

> **This is a demonstration setup, not production hosting.** The site is
> available only while your laptop is switched on, awake, connected to the
> internet and running the stack. The hosted deployment (Render + Neon +
> Upstash + Vercel) is described in `docs/deployment.md` and is not affected
> by anything here.

> **⚠ Every start of the backend changes the database if it is behind.**
> Each time the backend container starts, it runs `alembic upgrade head`
> against the database named by `DATABASE_URL` in `backend/.env`. There is
> no setting to skip this. **Do not start the stack until step 4 shows the
> database is already up to date.**

## What runs where

```
Visitor's browser ──HTTPS──► https://<machine>.<tailnet>.ts.net   (Tailscale Funnel)
                                   │  TLS ends on your laptop
                                   ▼  http://127.0.0.1:8180 (this laptop only; = APP_PORT)
Your laptop (Docker Desktop), docker-compose.deploy.yml:
  web      nginx: the built frontend; passes /api, /ws and /health to the backend
  backend  FastAPI, one process (no published port)
  redis    sign-in sessions and rate-limit counters (Docker volume redis_data)

backend ──► the database in DATABASE_URL (Neon, over TLS)      backend ──► Groq
Search index and uploaded files: backend/chroma_data and backend/uploads on your disk
```

The website and the API share one address, so browsers make no cross-site
requests and Vercel is not used for the demo.

## Order of steps

| Step | Gate |
|---|---|
| 1. Prerequisites | |
| 2. Back up the index and uploads | Stack stopped |
| 3. Check `backend/.env` | All required checks `True` |
| 4. Check the migration state | **Database up to date, or stop** |
| 5. Start the stack on `127.0.0.1` only | |
| 6. Rule out local-network access | **Must pass before Funnel** |
| 7. Local health checks | |
| 8. `CORS_ORIGINS` | Not needed |
| 9. Publish with Funnel | |
| 10. Test, including the rate-limit test | |
| 11. Groq limits | |
| 12. Stop | Never `-v` |
| 13. Restore from a backup | |
| 14. Keep the laptop on | |
| 15. Limitations and security | |

## 1. Prerequisites

| Requirement | Notes |
|---|---|
| Windows laptop with spare RAM | The backend needs about 1.5 GB once its models are loaded; `docker-compose.deploy.yml` suggests allowing about 4 GB for it. |
| Free disk space | The first build downloads PyTorch and the search models (about 530 MB of models) and needs several GB. |
| **Docker Desktop** | Install from docker.com and start it. Free for personal and education use. Check: `docker --version` and `docker compose version`. |
| **Tailscale** | Install, sign in, and check: `tailscale version`. Funnel must be allowed for your tailnet (step 9). |
| A second device | A phone, for the local-network test (step 6) and the internet tests (step 10). A third device on another network helps with the rate-limit test. |
| Internet connection | Needed during the demo: the backend calls the database and Groq. |
| This repository on the `ui-revamp` branch | Run every command below from the repository root (the folder containing `docker-compose.deploy.yml`) in **PowerShell**. |

**OneDrive:** if the repository is inside a OneDrive folder, pause OneDrive
syncing while the stack runs and while you take backups. The search index is
a database file that the app writes to; syncing it at the same time can
produce conflicting copies.

**Never run `docker compose ... config`** for this stack: it prints the
values loaded from `backend/.env`, including passwords and keys.

## 2. Back up the search index and uploads (before every demo)

`backend/chroma_data` (the search index) and `backend/uploads` (uploaded
judgment files) exist only on this laptop: they are not in Git and not in
the database. Back them up with the stack **stopped**, so the index is not
being written during the copy. The script below stops the stack first and
copies nothing if that fails:

```powershell
& {
  # 0. Stop the stack. The backup must not start unless this succeeded.
  if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Warning "The docker command was not found. Is Docker Desktop installed and running? Nothing was copied."
    return
  }
  docker compose -f docker-compose.deploy.yml down   # stops the stack if it is running
  $downExit = $LASTEXITCODE
  if ($downExit -ne 0) {
    Write-Warning "docker compose down FAILED (exit code $downExit). The stack may still be running. Nothing was copied."
    return
  }

  # 1. The source must exist.
  $required = "backend\chroma_data\chroma.sqlite3", "backend\uploads"
  $missing  = $required | Where-Object { -not (Test-Path $_) }
  if ($missing) { Write-Warning "Not found: $($missing -join ', '). Stop and find out why before continuing."; return }

  # 2. The parent folder for all backups. -Force leaves an existing folder
  #    and its contents as they are.
  $root = "$HOME\chronolegal-backups"
  try {
    New-Item -ItemType Directory -Path $root -Force -ErrorAction Stop | Out-Null
  } catch {
    Write-Warning "Could not create ${root}: $($_.Exception.Message). Nothing was copied."
    return
  }

  # 3. A new, unused destination. An existing folder is never touched.
  $dest = Join-Path $root (Get-Date -Format 'yyyyMMdd-HHmmss')
  if (Test-Path $dest) { Write-Warning "$dest already exists. Nothing was changed; wait a second and run this again."; return }

  # Marks only a folder that THIS run created; never an existing backup.
  $markIncomplete = {
    try {
      Rename-Item $dest "$(Split-Path $dest -Leaf)-INCOMPLETE" -ErrorAction Stop
      Write-Warning "The partial copy is marked -INCOMPLETE. Do not use it; delete it and take the backup again."
    } catch {
      Write-Warning "Could not mark $dest as incomplete. Do not use it; delete it yourself and take the backup again."
    }
  }

  # 4. Copy. Any error stops the script; nothing below runs after a failure.
  $created = $false
  try {
    New-Item -ItemType Directory -Path $dest -ErrorAction Stop | Out-Null
    $created = $true
    Copy-Item -Recurse backend\chroma_data "$dest\chroma_data" -ErrorAction Stop
    Copy-Item -Recurse backend\uploads     "$dest\uploads"     -ErrorAction Stop
  } catch {
    Write-Warning "Backup FAILED: $($_.Exception.Message)"
    if ($created) { & $markIncomplete }
    return
  }

  # 5. Basic checks of the copy.
  $ok = Test-Path "$dest\chroma_data\chroma.sqlite3"
  if (-not $ok) { Write-Warning "The backup has no chroma.sqlite3." }
  foreach ($d in "chroma_data", "uploads") {
    $a = (Get-ChildItem -Recurse -File "backend\$d" | Measure-Object).Count
    $b = (Get-ChildItem -Recurse -File "$dest\$d"   | Measure-Object).Count
    "{0}: {1} files in the original, {2} in the backup" -f $d, $a, $b
    if ($a -ne $b) { $ok = $false }
  }
  if ($ok) {
    "Backup written to $dest (basic checks passed)"
  } else {
    Write-Warning "Basic checks FAILED."
    & $markIncomplete
  }
}
```

The script reports success only if both copies finished without an error,
the copied `chroma.sqlite3` exists and the file counts match. These are
**basic checks only**: matching counts show that each folder has the same
number of files, not that the files are identical or that the copied Chroma
database is intact. What keeps the copy consistent is taking it while the
stack is stopped. A backup marked `-INCOMPLETE` must not be restored.

Keep at least the latest good backup outside the repository folder (the
example uses `C:\Users\<you>\chronolegal-backups`).

## 3. Check the configuration without revealing secrets

**Which file is used.** `docker-compose.deploy.yml` loads **only
`backend/.env`** (`env_file: ./backend/.env`, for both the `backend` and
`redis` containers). No other file is read, including `backend/.env.neon`.
The compose file itself fixes these variables, which override
`backend/.env`: `APP_ENV` (production), `DEBUG` (false), `CHROMA_MODE`,
`CHROMA_PERSIST_DIRECTORY`, `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL`,
`UPLOAD_DIR`, `BENCHMARK_RESULTS_DIR`, `REDIS_HOST`, `REDIS_PORT`,
`REDIS_URL`, `RATE_LIMIT_STORAGE`, `ANONYMIZED_TELEMETRY`,
`TRUSTED_PROXY_HOPS` and `CORS_ORIGINS`. Everything else comes from
`backend/.env`.

**Never print, paste or screenshot `backend/.env`.** The command below
prints only `True`/`False` for each check, never a value:

```powershell
$f = "backend\.env"
if (-not (Test-Path $f)) { Write-Warning "backend\.env does not exist." }
function Has($p) { [bool](Select-String -Path $f -Pattern $p -Quiet) }
[ordered]@{
  "SECRET_KEY is set"                     = Has '^\s*SECRET_KEY\s*=\s*\S'
  "SECRET_KEY is not the default"         = -not (Has 'your-super-secret-key-change-in-production')
  "JWT_SECRET_KEY is set"                 = Has '^\s*JWT_SECRET_KEY\s*=\s*\S'
  "JWT_SECRET_KEY is not the default"     = -not (Has 'your-jwt-secret-key-change-in-production')
  "POSTGRES_PASSWORD is not the default"  = (Has '^\s*POSTGRES_PASSWORD\s*=\s*\S') -and -not (Has '^\s*POSTGRES_PASSWORD\s*=\s*"?chronolegal_password"?\s*$')
  "REDIS_PASSWORD is not the default"     = (Has '^\s*REDIS_PASSWORD\s*=\s*\S') -and -not (Has '^\s*REDIS_PASSWORD\s*=\s*"?redis_password"?\s*$')
  "DATABASE_URL points at Neon"           = Has '^\s*DATABASE_URL\s*=.*neon\.tech'
  "DATABASE_URL uses postgresql+asyncpg"  = Has '^\s*DATABASE_URL\s*=\s*"?postgresql\+asyncpg://'
  "DATABASE_URL has no ?query string"     = -not (Has '^\s*DATABASE_URL\s*=.*\?')
  "DATABASE_SSL is verify-full"           = Has '^\s*DATABASE_SSL\s*=\s*"?verify-full'
  "LLM_PROVIDER is groq"                  = Has '^\s*LLM_PROVIDER\s*=\s*"?groq'
  "GROQ_API_KEY is set"                   = Has '^\s*GROQ_API_KEY\s*=\s*\S'
  "REDIS_REQUIRE_TLS is not true"         = -not (Has '^\s*REDIS_REQUIRE_TLS\s*=\s*"?true')
  "DEMO_DATA_SEEDING_ENABLED is not true" = -not (Has '^\s*DEMO_DATA_SEEDING_ENABLED\s*=\s*"?true')
  "Google client ID and secret both set"  = (Has '^\s*GOOGLE_CLIENT_ID\s*=\s*\S') -and (Has '^\s*GOOGLE_CLIENT_SECRET\s*=\s*\S')
  "GOOGLE_REDIRECT_URI is https"          = Has '^\s*GOOGLE_REDIRECT_URI\s*=\s*"?https://'
  "FRONTEND_URL is https"                 = Has '^\s*FRONTEND_URL\s*=\s*"?https://'
} | Format-Table -AutoSize
```

**Every line down to "DEMO_DATA_SEEDING_ENABLED is not true" must be
`True`.** If one is `False`, do not start the stack. Correct `backend/.env`
yourself in a text editor (it is never committed), then run the check
again. Why these matter:

- **`DATABASE_URL points at Neon`:** the backend connects to, and migrates,
  whatever database `DATABASE_URL` names. If this is `False`, do not
  continue until you know which database the file points at.
- **Secrets:** production mode refuses to start with the built-in default
  `SECRET_KEY`, `JWT_SECRET_KEY`, `POSTGRES_PASSWORD` or `REDIS_PASSWORD`.
  `POSTGRES_PASSWORD` is checked even though the connection uses
  `DATABASE_URL`. The Redis container also refuses to start without
  `REDIS_PASSWORD`.
- **`DATABASE_URL` format:** it must be `postgresql+asyncpg://...` with no
  `?sslmode=...` part; TLS comes from `DATABASE_SSL=verify-full`. See
  "Formatting the Neon `DATABASE_URL`" in `docs/deployment.md`.
- **`REDIS_REQUIRE_TLS`** is for the hosted Upstash setup. With the local
  Redis container it would stop the backend from starting.
- **`DEMO_DATA_SEEDING_ENABLED`:** if `true`, startup may load sample cases
  into an empty database or rebuild an empty index. Leave it off.
- **Google sign-in (optional).** If "Google client ID and secret both set"
  is `True`, production mode also requires `GOOGLE_REDIRECT_URI` and
  `FRONTEND_URL` to start with `https://`, or the backend will not start.
  Two options:
  - **Without Google (simplest):** leave `GOOGLE_CLIENT_ID` and
    `GOOGLE_CLIENT_SECRET` empty. Email and password registration and
    sign-in work on their own, and the sign-in page hides the Google button.
  - **With Google:** set both URLs to your Funnel address (step 9), for
    example `GOOGLE_REDIRECT_URI=https://<machine>.<tailnet>.ts.net/api/v1/auth/google/callback`
    and `FRONTEND_URL=https://<machine>.<tailnet>.ts.net`, and register that
    callback address in Google Cloud Console.

## 4. Check the migration state — STOP if the database is behind

> **⚠ Starting the backend runs `alembic upgrade head` against the database
> in `DATABASE_URL`, every time, automatically.** If that database is
> behind the code, the start **changes its schema** with no further prompt.

Do this before the first demo start, and again whenever you pull code:

1. **The code's latest migration.** These are the files in
   `backend\db_migrations\versions\`:

   ```powershell
   Select-String -Path backend\db_migrations\versions\*.py -Pattern '^(down_)?revision'
   ```

   The latest is the revision that no other file names as its
   `down_revision`. Today the chain is `0001` → `0002` → `0003`, so the
   latest is **`0003`**.
2. **The database's recorded migration.** In the **Neon console's SQL
   Editor**, on the database named in `DATABASE_URL`, run this read-only
   query:

   ```sql
   SELECT version_num FROM alembic_version;
   ```

3. **Decide. Only one outcome allows you to continue:**

   | The database shows | Meaning | What to do |
   |---|---|---|
   | The same revision as step 1 | Up to date: starting changes nothing | **Continue to step 5.** |
   | An older revision | Starting would apply the pending migration(s) to the database | **STOP. Do not start the stack.** The pending migration must first be reviewed separately and explicitly approved, with a database backup taken, before anything starts the backend. |
   | A revision not in the code, an error, or no `alembic_version` table | Wrong database, or code older than the database | **STOP. Do not start the stack.** Find out which database `DATABASE_URL` names. |

Steps 5 and 13 start the backend. Never run them without a "Continue"
result from this step for the code you are about to start.

## 5. Start the stack, reachable from this laptop only

By default the compose file publishes the website on port 8080 of **every**
network interface (`ports: "${APP_PORT:-8080}:80"`), so other devices on the
same network could open it over plain HTTP. Restrict it to this laptop by
setting `APP_PORT` **in the same PowerShell window, before every `up`**.

> **Use 8180, not 8080, on this laptop.** Windows (Hyper-V / WSL) reserves
> TCP port ranges at boot — 8044–8143 has been reserved here, which includes
> 8080, so the stack cannot bind it. The demo uses `127.0.0.1:8180`; this is
> also `START_CHRONOLEGAL.bat`'s default. List the reserved ranges with
> `netsh interface ipv4 show excludedportrange protocol=tcp`. If you pick
> another port, use it everywhere below **and** in the Funnel command (step 9).


```powershell
# Only after step 4 says "Continue".
$env:APP_PORT = "127.0.0.1:8180"
docker compose -f docker-compose.deploy.yml up --build -d
```

This makes the port mapping `127.0.0.1:8180:80`: the site should be
reachable only from this laptop, including by Tailscale Funnel. No file
changes. If you open a new PowerShell window, set `$env:APP_PORT` again
before any `up`.

- `--build` builds the images (needed the first time and after code
  changes); `-d` runs in the background.
- The first build takes a long time. Then the backend runs the migration
  check, loads its models and becomes healthy; the website container starts
  only after that, which can take a few minutes. Follow it with:

  ```powershell
  docker compose -f docker-compose.deploy.yml logs -f backend
  ```

  Ctrl+C stops following; the stack keeps running.

## 6. Rule out local-network access (required before Funnel)

**Do not start Funnel until all three checks below pass.**

**A. What Docker publishes (primary check):**

```powershell
docker compose -f docker-compose.deploy.yml ps
docker compose -f docker-compose.deploy.yml port web 80
```

- In `ps`, the `web` service's ports must read `127.0.0.1:8180->80/tcp`.
- `port web 80` must print `127.0.0.1:8180`.
- If either shows `0.0.0.0:<port>` or `[::]:<port>`, or no address, the port is
  open to your network: run `docker compose -f docker-compose.deploy.yml
  down`, set `$env:APP_PORT` as in step 5, and start again.

**B. From another device on the same Wi-Fi (required):**

1. On the laptop, find its Wi-Fi address: run `ipconfig` and note the
   `IPv4 Address` under the Wi-Fi adapter.
2. Check that `http://127.0.0.1:8180` **does** open on the laptop.
3. On a phone connected to the **same Wi-Fi**, open
   `http://<laptop's Wi-Fi IPv4 address>:8180`. It must **not** open (it
   should time out or be refused).

Some networks, such as many college and hotel Wi-Fi networks, block
devices from reaching each other at all. There, a failed connection proves
nothing. Run this test on a network where devices can reach each other, such
as a home network or a phone hotspot that both devices join.

**C. Supplementary diagnostics (not proof on its own):**

```powershell
netstat -ano | findstr ":8180"
```

On Docker Desktop, the listening process may belong to Docker rather than
the stack, so this output can be misleading. Use it only alongside A and B.
If it shows `0.0.0.0:<port>` or `[::]:<port>`, investigate before continuing.

If check A or B fails, run `docker compose -f docker-compose.deploy.yml
down` and **do not publish the site**.

## 7. Check that it works locally

```powershell
curl.exe -sS http://127.0.0.1:8180/health
docker compose -f docker-compose.deploy.yml exec backend curl -sS -w "\nHTTP %{http_code}\n" http://127.0.0.1:8000/health/redis
```

What the code returns:

- **`/health`** (through nginx): `"status": "healthy"` and
  `"environment": "production"`, plus `"app"` and `"version"` (from
  `APP_NAME` and `APP_VERSION`). This check touches neither Redis nor the
  database.
- **`/health/redis`** (backend only; nginx does not pass this path):
  - `HTTP 200` with `"session_store": "ok"`: Redis is reachable. Expected.
  - `HTTP 503` with `"session_store": "unavailable"`: Redis is not
    reachable. Sign-in renewal fails until it is fixed. Do not demo.
  - `"rate_limit_storage"` should be `"redis"`; `"memory (redis
    unreachable)"` means the limits are running from memory.
  - It is limited to 6 requests a minute.

Then open http://127.0.0.1:8180 in your browser on the laptop.

## 8. `CORS_ORIGINS`: not needed

nginx serves the website and the API from the same address, so browsers
make no cross-origin requests and `CORS_ORIGINS` does not need your Funnel
address. Leave it unset (the compose file then uses its localhost default).

## 9. Publish the site with Tailscale Funnel

Only after step 6 has passed.

One-time setup: Funnel needs MagicDNS, HTTPS certificates and permission for
this device in your tailnet's settings. See
https://tailscale.com/kb/1223/funnel. If something is missing, the command
below reports it.

Start Funnel in its own PowerShell window and leave it open:

```powershell
tailscale funnel 8180
```

(Or `tailscale funnel --bg 8180` to run it in the background; stop that with
`tailscale funnel reset`.) The port **must be the one in `APP_PORT`** (step 5).
**Do not run `tailscale funnel 8080` on this laptop**: 8080 is in a
Windows-reserved range, nothing listens there, and the public site would get
502 errors.

This publishes `http://127.0.0.1:8180` at
`https://<machine>.<tailnet>.ts.net`; the window shows the address. Ctrl+C
stops publishing. To see what is published:

```powershell
tailscale funnel status
```

`tailscale funnel status` must show `|-- / proxy http://127.0.0.1:8180`.
`bash scripts/demo/healthcheck.sh` checks this for you (it reads the same
`APP_PORT`, default 8180).

A new public address can take up to 10 minutes to start working.

## 10. Test before the audience arrives

Test from **another network**, for example a phone on mobile data:

1. `https://<machine>.<tailnet>.ts.net/health` shows `"status":"healthy"`.
2. The site opens; **register and sign in** with email and password.
3. **Search** returns results.
4. **Chat (streaming):** ask a question. The answer should appear
   gradually as it is generated. If it appears only at the end, or the
   request fails, streaming does not work through Funnel on your setup:
   do not rely on chat in the demo until this is resolved.
5. Open a **citation**; the judgment opens.
6. Sign out and sign in again.

WebSockets: the backend has a WebSocket route (`/ws/`), but the frontend
does not use it; chat streaming is tested in point 4.

### Do visitors share the sign-in limits? (test it)

Sign-in is limited to 10 attempts a minute **per visitor address**, and
registration to 5. How the backend decides a visitor's address in this
setup:

- The backend uses the **last** entry of the `X-Forwarded-For` header
  (`TRUSTED_PROXY_HOPS: "1"` in `docker-compose.deploy.yml`).
- nginx adds that last entry itself: the address of the connection *it*
  received.
- With Funnel, that connection comes from Tailscale on the laptop, through
  Docker, not from the visitor.

So **every visitor is expected to share one allowance** (10 sign-ins a
minute in total). This has not been confirmed on a running stack. Confirm it
with two devices on **two different networks** (for example phone A on
mobile data, device B on Wi-Fi):

1. On device A, use the site's sign-in form with an email that has **no
   account** (for example `limit-test@example.com`) and any password. Submit
   11 times within one minute. The first 10 attempts fail with an
   incorrect-email-or-password error; the 11th should be refused with a
   different, too-many-requests error.
2. Within that same minute, on device B, try one sign-in.
   - **Refused as too many requests:** visitors share the allowance.
   - **Normal incorrect-password error:** each network has its own.
3. Wait one minute before anyone signs in again.

If visitors share the allowance, create the demo accounts in advance and
have visitors sign in a few at a time. Limits counted per signed-in user,
such as 20 AI requests a minute, are not affected. Do not change
`TRUSTED_PROXY_HOPS` to work around this.

## 11. Check your Groq limits (the day before)

Every chat, summary, comparison and timeline calls Groq. Open the limits
page in your Groq console and note the requests-per-minute,
tokens-per-minute and per-day limits for the model set in `GROQ_MODEL`. For
comparison, Groq's published base limits for `openai/gpt-oss-20b` on the
**Developer** plan are 30 requests/minute, 1,000 requests/day, 8,000
tokens/minute and 200,000 tokens/day; free accounts may be lower.

A chat request sends the retrieved passages and allows up to
`LLM_MAX_TOKENS` tokens of answer, so a low tokens-per-minute limit can
allow only a few chats per minute. When Groq refuses, the app shows an
error instead of an answer. On the demo day: do not run benchmarks, plan a
few questions in advance, and pause between them if limits are tight.

## 12. Stop safely after the demo

1. Stop publishing: Ctrl+C in the Funnel window, then confirm with
   `tailscale funnel status`. If you started Funnel with `--bg`, run
   `tailscale funnel reset`.
2. Stop the stack:

   ```powershell
   docker compose -f docker-compose.deploy.yml down
   ```

**Never add `-v`.** It deletes the Redis volume (`redis_data`), which holds
the record of used and signed-out sessions; deleting it lets old sign-in
tokens work again until they expire (see "Redis data loss" in
`docs/deployment.md`).

Stop the stack when you are not demonstrating. While it runs, the backend
sends a query to the database every 60 seconds. Neon's documentation does
not say whether such queries count as activity, so it is **unverified**
whether they stop Neon from reaching its 5-minute inactivity threshold and
suspending. If they do, the database stays running, and uses Neon's monthly
compute allowance, for as long as the stack is up. That is possible, not
certain; stopping the stack avoids it either way.

## 13. Restore the index and uploads from a backup

Replace `<stamp>` with the name of the backup folder to restore (for
example `20261206-143000`). The script checks the backup first, then stops
the stack itself, and changes nothing if any check fails:

```powershell
& {
  $src = "$HOME\chronolegal-backups\<stamp>"     # the backup to restore
  $src = $src.TrimEnd('\', '/')

  # 1. Check the backup before touching anything.
  if ($src -like '*<stamp>*') { Write-Warning "Replace <stamp> with the backup folder name first. Nothing was changed."; return }
  if ((Split-Path $src -Leaf) -match '-INCOMPLETE$') {
    Write-Warning "$src is marked -INCOMPLETE and must not be restored. Nothing was changed."; return }
  if (-not (Test-Path "$src\chroma_data" -PathType Container) -or
      -not (Test-Path "$src\chroma_data\chroma.sqlite3" -PathType Leaf) -or
      -not (Test-Path "$src\uploads" -PathType Container)) {
    Write-Warning "Backup incomplete or not found: $src. Nothing was changed."; return }

  # 2. Earlier originals must not be overwritten.
  foreach ($d in "chroma_data", "uploads") {
    if (Test-Path "backend\$d.before-restore") {
      Write-Warning "backend\$d.before-restore already exists; move it away first. Nothing was changed."; return }
  }

  # 3. Stop the stack. Nothing is renamed or copied unless this succeeded.
  if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Warning "The docker command was not found. Is Docker Desktop installed and running? Nothing was changed."
    return
  }
  docker compose -f docker-compose.deploy.yml down
  $downExit = $LASTEXITCODE
  if ($downExit -ne 0) {
    Write-Warning "docker compose down FAILED (exit code $downExit). The stack may still be running. Nothing was changed."
    return
  }

  # 4. Move the current folders aside (never deleted).
  $moved = @()
  $reportOriginals = {
    if ($moved.Count) { Write-Warning "Your original data is in: $($moved -join ', ')" }
    else              { Write-Warning "No original folders were moved." }
  }
  try {
    foreach ($d in "chroma_data", "uploads") {
      if (Test-Path "backend\$d") {
        Rename-Item "backend\$d" "$d.before-restore" -ErrorAction Stop
        $moved += "backend\$d.before-restore"
      }
    }
  } catch {
    Write-Warning "Could not move the current folders aside: $($_.Exception.Message.TrimEnd('.')). Nothing was copied."
    & $reportOriginals
    Write-Warning "Rename any .before-restore folder listed above back to its original name before starting the stack."
    return
  }
  # A backup must never be copied INTO an existing folder.
  foreach ($d in "chroma_data", "uploads") {
    if (Test-Path "backend\$d") {
      Write-Warning "backend\$d still exists after moving it aside. Nothing was copied."
      & $reportOriginals
      return
    }
  }

  # 5. Copy the backup in.
  try {
    foreach ($d in "chroma_data", "uploads") {
      Copy-Item -Recurse "$src\$d" "backend\$d" -ErrorAction Stop
    }
  } catch {
    Write-Warning "Restore FAILED: $($_.Exception.Message)"
    & $reportOriginals
    Write-Warning "backend\chroma_data and backend\uploads may be incomplete. Do not start the stack."
    return
  }

  # 6. Check the result.
  if (-not (Test-Path "backend\chroma_data\chroma.sqlite3" -PathType Leaf) -or
      -not (Test-Path "backend\uploads" -PathType Container)) {
    Write-Warning "Restore FAILED: the restored folders are not complete."
    & $reportOriginals
    Write-Warning "Do not start the stack."
    return
  }
  "Restored from $src"
  if ($moved.Count) { "Your previous data is kept in: $($moved -join ', ')" }
}
```

If the script reports a failure, do not start the stack. Your previous data
is in the `.before-restore` folders it names. To go back to it, remove any
partly restored `backend\chroma_data` or `backend\uploads` folder yourself,
then rename the `.before-restore` folders back to `chroma_data` and
`uploads`.

Then start again exactly as in step 5, including `$env:APP_PORT`, **only
if step 4 still says "Continue"**, and repeat step 6.

The current folders are renamed, not deleted, so the restore can be undone.
Delete the `.before-restore` folders yourself once the restored version
works. Users, cases and chat history are in the database, not on the
laptop, and are not affected.

## 14. Keep the laptop on

- Keep it plugged in. In Windows power settings, set sleep to **Never**
  while plugged in. If closing the lid makes the laptop sleep, the site goes
  offline.
- Keep Docker Desktop and the Funnel window running.
- Pause Windows Update restarts for the demo day.
- After a restart: start Docker Desktop, then repeat steps 5, 6, 7 and 9.

## 15. Limitations and security

**Demo limitations (not production capabilities):**

| Area | In this demo |
|---|---|
| Availability | Only while the laptop is on, awake, online and running the stack. No uptime guarantee; Tailscale Funnel is in beta. |
| Capacity | One laptop, one backend process, your internet connection. Groq limits apply (step 11). |
| Sign-in limits | Probably shared by all visitors; confirm with the test in step 10. |
| Users, cases, chat history | In the database named by `DATABASE_URL`: survive restarts. Demo accounts are stored there. |
| Search index, uploaded files | On the laptop's disk: survive restarts, **not backed up** unless you run step 2. |
| Sign-in sessions, rate-limit counters | Local Redis volume: survive restarts; lost with `down -v` (never use it). |

**Security:**

- The same protections as production apply: production mode, sign-in,
  per-user access to uploaded documents, rate limits and TLS to the
  database. Nothing is switched off for the demo.
- The website's port is bound to `127.0.0.1` (steps 5 and 6) and published
  to the internet only through Funnel. The backend and Redis have no
  published port.
- Treat the Funnel address as public: anyone who has it can reach the
  sign-in page and register.
- Use demo accounts without real personal data. Uploads are visible only to
  their uploader, except for the accounts listed in `PUBLIC_UPLOADER_IDS`.
- Never share `backend/.env`, screenshots of it, `docker compose config`
  output, or logs.
- After the demo: stop Funnel and the stack (step 12).
