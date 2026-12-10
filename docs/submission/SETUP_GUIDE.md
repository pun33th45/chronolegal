# ChronoLegal: setup guide

Two ways to run ChronoLegal: Docker on Windows, which is how the demo runs, or a local development setup. Detailed references: `DOCKER_SETUP.md` (Docker) and `README.md` (development).

## Requirements

- An external PostgreSQL database. The demo uses Neon; any PostgreSQL 14+ works.
- A Groq API key, for answer generation.
- For Docker: Docker Desktop with at least 6 GB of memory. The backend image is about 10 GB; the first build downloads PyTorch and the models.
- For development: Python 3.11 (also run on 3.13) and Node.js 20+.

## Configuration

1. Copy `docker.env.example` (Docker) or `.env.example` (development) to `backend/.env`.
2. Fill in:
   - `SECRET_KEY` and `JWT_SECRET_KEY`: long random strings. Production mode refuses defaults.
   - `REDIS_PASSWORD`: a long random string.
   - `DATABASE_URL`: `postgresql+asyncpg://…`. For Neon, use the direct endpoint with `DATABASE_SSL=verify-full`.
   - `GROQ_API_KEY`.
   - Optional: the Google Sign-In values. Leave them empty to use email and password only.
3. Never commit `backend/.env`. It is ignored by Git.

## Run with Docker (Windows)

```bat
START_CHRONOLEGAL.bat            :: start
START_CHRONOLEGAL.bat rebuild    :: rebuild images after code changes, then start
STOP_CHRONOLEGAL.bat             :: stop; data is kept
```

- The launcher runs `docker compose -p chronolegal -f docker-compose.deploy.yml up -d --wait`. It then checks the database, Redis and the vector index.
- It serves the app at `http://127.0.0.1:8180`. Set `APP_PORT` to change the port.
- The backend runs `alembic upgrade head` on every start. The launcher stops if it finds a migration newer than `0003`.
- Nothing is deleted. Vectors live in `backend/chroma_data`, uploads in `backend/uploads`, and Redis data in the `chronolegal_redis_data` volume.

Health check (Git Bash):

```bash
bash scripts/demo/healthcheck.sh
```

## Run for development

```bash
# backend
cd backend
python -m venv .venv
.venv/Scripts/activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8000

# frontend (new terminal)
cd frontend
npm install
npm run dev
```

## Tests

```bash
# backend unit tests (no database needed)
cd backend
PYTHONPATH=. .venv/Scripts/python.exe -m pytest -q tests/unit

# API and integration tests: need a disposable PostgreSQL test database (CI provides one)
PYTHONPATH=. .venv/Scripts/python.exe -m pytest -q tests/api tests/integration

# frontend
cd frontend
npx vitest run src
npx tsc --noEmit -p .
npx eslint src --max-warnings=0
```

## Data and accounts

- **Judgments are private.** An uploaded judgment is visible only to the account that uploaded it. A new account starts with an empty library and gets "not sufficient evidence" answers until it uploads judgments.
- **The current demo index** holds 1,362 passages from 5 judgments. The research evaluation used a frozen snapshot of 1,486 passages from 6 judgments; see `KNOWN_LIMITATIONS.md`.
- **To demo the Rudul Sah judgment**, sign in with the account that uploaded it.
