# =============================================================================
# ChronoLegal - Makefile
# =============================================================================

.PHONY: help setup dev prod down logs test test-db lint clean data-pipeline test-e2e test-perf backup restore

help:
	@echo "ChronoLegal Make targets:"
	@echo "  make setup         - First-time setup: copy .env and build containers"
	@echo "  make dev           - Start development stack"
	@echo "  make prod          - Start production stack"
	@echo "  make down          - Stop all containers"
	@echo "  make logs          - Follow container logs"
	@echo "  make test          - Run backend unit tests (no database, no Redis)"
	@echo "  make test-db       - Run the full suite against an isolated test database"
	@echo "  make lint          - Run linters"
	@echo "  make clean         - Remove containers and volumes"
	@echo "  make data-pipeline - Download, preprocess and embed dataset"
	@echo "  make pull-model    - Pull Ollama LLM model"
	@echo "  make create-admin  - Create admin user"
	@echo "  make test-e2e      - Run Playwright end-to-end tests"
	@echo "  make test-perf     - Run Locust load tests (headless, 60s)"
	@echo "  make backup        - Create a pg_dump backup into ./backups"
	@echo "  make restore       - Restore: make restore BACKUP=<file> DB=<target_db> [FORCE=--force]"

setup:
	@cp -n .env.example .env || true
	@echo "→ Edit .env before continuing"

dev:
	docker compose up --build -d
	@echo "→ Frontend: http://localhost:5173"
	@echo "→ Backend:  http://localhost:8000"
	@echo "→ API Docs: http://localhost:8000/api/docs"

prod:
	docker compose -f docker-compose.yml -f docker-compose.prod.yml --profile production up --build -d

down:
	docker compose down

logs:
	docker compose logs -f

# Unit tests only, in the local backend environment (never inside the running
# backend container, whose DATABASE_URL is the application database). The
# test guard (backend/tests/_db_guard.py) also points the process at
# unroutable database/Redis URLs unless database tests are explicitly enabled.
test:
	cd backend && CHRONOLEGAL_TEST_DATABASE= python -m pytest tests/unit --cov=app --cov-report=term-missing

# Full suite, including tests that create and drop tables. Requires an
# explicitly configured, disposable local PostgreSQL test database (see
# docs/installation.md). Refuses to run without CHRONOLEGAL_TEST_DATABASE=1 and
# TEST_DATABASE_URL; the guard then validates the target before any DDL.
test-db:
	@if [ "$$CHRONOLEGAL_TEST_DATABASE" != "1" ] || [ -z "$$TEST_DATABASE_URL" ]; then \
		echo "Refusing: set CHRONOLEGAL_TEST_DATABASE=1 and TEST_DATABASE_URL to a disposable local test database (see docs/installation.md)."; \
		exit 1; \
	fi
	cd backend && python -m pytest --cov=app --cov-report=term-missing

lint:
	docker compose exec backend black . && isort . && flake8 .

clean:
	docker compose down -v --remove-orphans
	docker system prune -f

pull-model:
	docker compose exec ollama ollama pull $(MODEL)

create-admin:
	docker compose exec backend python /app/../scripts/setup/create_admin.py

test-e2e:
	cd tests/e2e && npm install && npx playwright install chromium && npm test

test-perf:
	cd tests/performance && locust -f locustfile.py --host http://localhost:8000 \
		--users 50 --spawn-rate 5 --run-time 60s --headless \
		--html reports/load_report.html --csv reports/load_stats

data-pipeline:
	docker compose exec backend python /app/../scripts/data/01_download_dataset.py
	docker compose exec backend python /app/../scripts/data/02_preprocess.py
	docker compose exec backend python /app/../scripts/data/03_ingest_to_db.py
	docker compose exec backend python /app/../scripts/data/04_generate_embeddings.py

backup:
	set -a && . ./.env && set +a && bash scripts/backup/backup_db.sh

restore:
	@test -n "$(BACKUP)" || (echo "Usage: make restore BACKUP=<file> DB=<target_db> [FORCE=--force]" && exit 1)
	@test -n "$(DB)" || (echo "Usage: make restore BACKUP=<file> DB=<target_db> [FORCE=--force]" && exit 1)
	set -a && . ./.env && set +a && bash scripts/backup/restore_db.sh "$(BACKUP)" "$(DB)" $(FORCE)
