# ChronoLegal

ChronoLegal is a legal research application that builds a searchable legal
knowledge base from uploaded judgment documents and uses
Retrieval-Augmented Generation (RAG) to answer questions about them —
grounded in retrieved evidence, with citations back to the actual source
text.

> College research/major project. Not a substitute for professional legal
> advice, and not intended for production legal use.

**Submission documents** (`docs/submission/`): [project report](docs/submission/PROJECT_REPORT.md),
[architecture](docs/submission/ARCHITECTURE.md), [setup guide](docs/submission/SETUP_GUIDE.md),
[known limitations](docs/submission/KNOWN_LIMITATIONS.md), [demo script](docs/submission/DEMO_SCRIPT.md),
[submission checklist](docs/submission/SUBMISSION_CHECKLIST.md) and the
[presentation](docs/submission/ChronoLegal_Presentation.pptx).

**Headline results** (frozen held-out set: 6 judgments, 78 retrieval questions, 45 answer
questions; labels and grades by AI annotators, **not lawyer-validated**):
- **Retrieval:** hybrid retrieval with reranking reaches Recall@10 **0.643**, against **0.562** for BM25 (+0.081, 95% CI +0.039 to +0.125).
- **Answerable questions (33):** 16 correct, 6 partly correct, 1 incorrect, 10 refused.
- **Unanswerable questions (12):** 11 declined.

Sources: `benchmark_results/heldout_2026-12-08/results/`.

---

## Demo Video

A 3-minute walkthrough: signing in, uploading a judgment, watching it get indexed,
asking questions in Legal AI Chat, and opening the cited passage in the original judgment.

[![ChronoLegal demo video: click to watch](docs/images/demo-video-thumbnail.png)](ChronoLegal%20video%20presentation%20(1).mp4)

▶️ **[Watch the demo video](ChronoLegal%20video%20presentation%20(1).mp4)** (MP4, 3:21, 20 MB)

---

## Table of Contents

- [Demo Video](#demo-video)
- [Project Objective](#project-objective)
- [Key Features](#key-features)
- [Research Extensions: Temporal Reasoning & Claim Verification](#research-extensions-temporal-reasoning--claim-verification)
- [User Interface](#user-interface)
- [Architecture](#architecture)
- [Technology Stack](#technology-stack)
- [How the RAG Pipeline Works](#how-the-rag-pipeline-works)
- [Why LegalBERT](#why-legalbert)
- [Why ChromaDB + PostgreSQL](#why-chromadb--postgresql)
- [Evidence Safety (Anti-Hallucination Gate)](#evidence-safety-anti-hallucination-gate)
- [Citations](#citations)
- [Upload Pipeline](#upload-pipeline)
- [Final Verification](#final-verification)
- [Setup](#setup)
- [Docker Deployment](#docker-deployment)
- [Embedded Chroma — Single-Process Constraint](#embedded-chroma--single-process-constraint)
- [Redis](#redis)
- [Project Structure](#project-structure)
- [Limitations](#limitations)

---

## Project Objective

Legal judgments are long, densely written, and hard to search manually —
finding the passage that actually answers a specific question usually
means reading the whole document. ChronoLegal processes an uploaded
judgment into structured, searchable knowledge (chunked text, extracted
legal entities, and vector embeddings) and lets a user ask natural-language
questions about it. Answers are generated only from retrieved passages of
that judgment, not from the model's general knowledge, and every answer
links back to the specific chunks it was built from.

This project does **not** claim zero hallucinations, 100% accuracy, or
production-grade legal reliability, and it is not a replacement for a
lawyer. It demonstrates a working, evidence-grounded RAG pipeline over
real legal text.

## Key Features

**Document ingestion**
- PDF / DOCX / TXT text extraction
- Legal-structure-aware chunking (splits on numbered paragraphs and
  headers like `JUDGMENT`, `HELD`, `FACTS` where present)
- Automatic legal entity extraction (judges, courts, acts, sections,
  parties) via an LLM-based NER call
- LegalBERT embedding generation
- Vector indexing into ChromaDB
- Structured case/chunk persistence in PostgreSQL

**Research**
- Case-scoped semantic retrieval (restrict answers to one uploaded
  judgment)
- Hybrid retrieval — dense (embedding) search fused with BM25 via
  Reciprocal Rank Fusion (enabled by default)
- Cross-encoder reranking of retrieved candidates
- An evidence-sufficiency threshold gate before generation
- Grounded LLM answers via Groq, streamed to the client
- Citation cards linking each claim back to a retrieved chunk

**Application**
- Authentication (register/login, JWT access + refresh tokens)
- Dashboard with real knowledge-base stats and recent cases
- Judgment upload with live, backend-driven processing stages
- Case Viewer (metadata, NER-extracted entities, timeline, AI summary)
- Research chat (case-scoped or corpus-wide, streaming, citations)
- Semantic search (dense retrieval of the question and its rewrite, then cross-encoder reranking) with court and date filters
- Analytics dashboard (corpus trends, top acts/courts, decision types)
- Admin panel (corpus stats, manual reindex trigger)

## Research Extensions: Temporal Reasoning & Claim Verification

Three modules added on top of the pipeline below (details: [ARCHITECTURE.md](ARCHITECTURE.md),
API: [API_DOCUMENTATION.md](API_DOCUMENTATION.md), results: [EVALUATION_REPORT.md](EVALUATION_REPORT.md)):

| Module | What it does | Where in the app |
|---|---|---|
| **A. Event extraction + temporal knowledge graph** | Rule-based extraction of legal events (filing, complaint, notice, order, hearing, affidavit, judgment, arrest, release, …) with dates at their stated precision, ordering cues and the exact source sentence/passage; NetworkX graph with BEFORE/AFTER/SIMULTANEOUS/INCLUDES/OVERLAP relations; contradiction reports | Case Viewer → **Events & Graph** tab; built automatically on upload |
| **B. Temporal reasoning** | Answers before / after / between / order / time-gap / when / sequence questions from the graph (no LLM); exact day counts only for day-precise dates; feeds its result and the events' passages into the chat answer | Research Chat (temporal questions) and the Events tab's question box |
| **C. Claim-level verification** | Splits every answer into claims, checks each against the retrieved passages with an NLI model plus date/number/name checks, labels SUPPORTED / PARTIALLY SUPPORTED / UNSUPPORTED, checks that citations point at supporting passages, and removes unsupported claims | Research Chat → *Claim-level evidence check* under each answer |

Switches (in `backend/.env`): `TEMPORAL_REASONING_ENABLED`, `CLAIM_VERIFICATION_ENABLED`,
`VERIFIER_USE_NLI`, `VERIFIER_NLI_MODEL` (default `cross-encoder/nli-deberta-v3-small`, downloaded
from Hugging Face on first use, ~350 MB), `TEMPORAL_DATA_DIR` (default `./temporal_data`).

Run the evaluation: `cd backend && python scripts/run_research_eval.py {temporal|verification|ablation|report} --out ../benchmark_results/<run>`.
The gold annotations it uses are AI-prepared drafts awaiting human review — see
[DATASET_DOCUMENTATION.md](DATASET_DOCUMENTATION.md).

## User Interface

React 19 + Vite + Tailwind with a token-based design system (light and dark themes, WCAG AA text contrast,
`prefers-reduced-motion` respected). Details of every change: [`UI_CHANGES.md`](UI_CHANGES.md); audit: [`UI_AUDIT.md`](UI_AUDIT.md).

- **Research Chat** — answers stream with citation chips; click one to open the **Evidence panel** with the full passage and
  the supporting sentence highlighted. Each claim is marked supported / partially supported (icon + label);
  unsupported claims are removed and listed with the reason. Temporal answers can be read as a timeline.
- **Timeline & graph** (case page) — events and dates read from the judgment on a proportional timeline (zoom, pan,
  minimap), a relation graph and a table; one drawer separates what the judgment states from what was inferred.
  Undated events are listed, never placed by guesswork. "View in graph" from a chat answer highlights its events.
- **Library, Search, Compare, Analytics, Dashboard** — each fetch shows a skeleton, an empty state with the next step,
  or an error with Retry. Library has grid / list views; Search shows passage cards with the query words marked
  (raw scores behind **Show scores**); Compare lines up each judgment's evidence by topic under sticky headers;
  every Analytics chart has a table view.
- **Navigation** — "Skip to content" link; the sidebar collapses to an icon rail (`[`), becomes a modal drawer on
  phones; **Ctrl/⌘ + K** opens the command palette for cases, events, pages and search.

```bash
cd frontend
npm test                 # vitest + Testing Library
npm run lint && npm run type-check
npx playwright install chromium   # once, for the e2e scripts (dev dependency)
```

### Screenshots and the test account

`frontend/e2e/` holds two scripts that drive the real app with Playwright (real backend, real data, no mocks):

1. **`test-account.mjs`** registers a throwaway non-admin account through `POST /api/v1/auth/register` (or reuses
   one), signs it in through the login form and saves the browser session. Both files must live **outside the
   repository**; the script refuses paths inside it and never prints the password.
2. **`screenshots.mjs`** captures landing, chat (factual, temporal, unanswerable), the case timeline / graph / table /
   event drawer, the case page, Library, Search, Compare, Analytics and two dark-mode views.

```bash
# backend running on :8000 with PUBLIC_UPLOADER_IDS set (see Environment Variables), frontend on :5173
cd frontend
mkdir -p ~/cl-e2e                  # outside the repository
ACCOUNT_FILE=~/cl-e2e/account.json AUTH_STATE=~/cl-e2e/state.json \
  BASE_URL=http://localhost:5173 node e2e/test-account.mjs
AUTH_STATE=~/cl-e2e/state.json CONV_FILE=~/cl-e2e/conversations.json \
  BASE_URL=http://localhost:5173 OUT=../docs/screenshots/after ASK=1 node e2e/screenshots.mjs
```

`ASK=1` asks the three chat questions once (three LLM calls) and stores the conversation links in `CONV_FILE`; later
runs (another build, `ONLY=library,search`) reopen them without new chat calls. Compare runs one real comparison.
If the LLM is rate-limited the chat captures are logged as skipped, never faked. The sign-in state is tied to the
origin, so run `test-account.mjs` once per `BASE_URL`. The committed images are in `docs/screenshots/{before,after}/`
(see [`UI_CHANGES.md`](UI_CHANGES.md) §7).

ChronoLegal is a research aid; it does not give legal advice. Always verify with official sources.

---

## Architecture

```mermaid
flowchart TD
    A[Judgment PDF / DOCX / TXT] --> B[Text Extraction]
    B --> C[LegalChunker]
    C --> D[NER via Groq]
    C --> E[LegalBERT Embeddings]
    D --> F[(PostgreSQL)]
    E --> G[(ChromaDB)]
    F --> H[Case / Chunk metadata]
    G --> I[Semantic Retrieval]
    I --> J[Hybrid Fusion: Dense + BM25 via RRF]
    J --> K[Cross-Encoder Reranking]
    K --> L{Evidence Threshold}
    L -- insufficient --> M[Insufficient-evidence response]
    L -- sufficient --> N[Groq LLM]
    N --> O[Grounded Answer + Citations]
```

| Layer | Responsibility |
|---|---|
| **Text Extraction** | Pulls raw text out of the uploaded PDF/DOCX/TXT |
| **LegalChunker** | Splits the judgment into meaningful, structure-aware passages |
| **NER (Groq)** | Extracts judges, courts, acts, sections, and parties from the full text |
| **LegalBERT** | Converts each chunk into a 768-dimensional dense vector |
| **ChromaDB** | Stores vectors, performs similarity search |
| **PostgreSQL** | Stores case metadata, chunk records, users, conversations |
| **Hybrid Fusion (RRF)** | Combines dense and BM25 keyword rankings into one candidate list |
| **Cross-Encoder Reranker** | Re-scores candidates for precise relevance ordering |
| **Evidence Threshold** | Decides whether the best-reranked score clears the bar to answer at all |
| **Groq LLM** | Generates the final answer strictly from the retrieved context |

## Technology Stack

**Frontend** — React 19 · TypeScript · Vite · Tailwind CSS · React Router ·
Zustand · TanStack Query · Axios · Framer Motion · Radix UI ·
react-markdown

**Backend** — FastAPI · Python · SQLAlchemy (async) · Alembic ·
PostgreSQL (Neon in the current deployment) · ChromaDB

**AI / RAG** — LegalBERT (`nlpaueb/legal-bert-base-uncased`, 768-dim,
via `transformers`) · `cross-encoder/ms-marco-MiniLM-L-6-v2` (reranking) ·
`rank_bm25` (hybrid keyword retrieval) · Groq (`openai/gpt-oss-20b`) via
`langchain-groq`

Only packages actually declared in `frontend/package.json` and
`backend/requirements.txt` are listed above.

## How the RAG Pipeline Works

1. The uploaded judgment is converted to plain text.
2. `LegalChunker` divides the text into meaningful, legally-structured
   chunks.
3. An LLM (Groq) call extracts legal entities (judges, courts, acts,
   sections, parties) from the full text.
4. LegalBERT converts each chunk into a 768-dimensional embedding.
5. Chroma stores the vectors for semantic retrieval; PostgreSQL stores
   the structured case and chunk records.
6. A user's question is rewritten for retrieval, then embedded the same
   way. In a conversation, the rewrite also resolves follow-ups ("When was
   that case decided?") from the earlier turns, with a deterministic
   fallback when the rewrite is unusable.
7. Chroma returns the most similar chunks by dense similarity.
8. If hybrid search is enabled (it is, by default), BM25 keyword
   candidates are added and fused with the dense ranking via Reciprocal
   Rank Fusion.
9. A cross-encoder reranker re-scores the fused candidates for final
   ordering.
10. The best reranked score is checked against `SIMILARITY_THRESHOLD`. If
    it doesn't clear the bar, the pipeline returns an insufficient-evidence
    message instead of generating an answer.
11. For a question about time (when / before / after / how long …), the
    temporal module answers from the judgment's event graph and its
    result and evidence passages are added to the prompt.
12. Otherwise, or in addition, Groq generates an answer using only the
    retrieved chunks as context.
13. Claim-level verification checks every claim of the answer against the
    passages; unsupported claims are removed and partly supported ones
    marked before the answer is shown.
14. Citations returned alongside the answer point back to the exact
    retrieved chunks.

## Why LegalBERT

LegalBERT is a BERT-family model pretrained on legal-domain text, which
makes it better suited to representing legal language than a
general-purpose sentence embedding model. This project uses
`nlpaueb/legal-bert-base-uncased` (768-dimensional output), loaded
locally via `transformers` with explicit attention-mask-weighted mean
pooling (LegalBERT checkpoints ship no sentence-transformers pooling
head). `law-ai/InLegalBERT` — pretrained specifically on Indian court
judgments — was the original choice for this Indian-law corpus, but its
weights could not be downloaded in the development environment used for
this project, so `nlpaueb/legal-bert-base-uncased` was used instead. No
benchmark comparing the two is included in this repository, so no claim
of relative accuracy is made.

## Why ChromaDB + PostgreSQL

They serve two different purposes:

- **ChromaDB** stores vector embeddings and performs the actual
  similarity search used for retrieval.
- **PostgreSQL** stores everything structured: case metadata, chunk
  records, user accounts, conversations, and messages.

Retrieval never queries Postgres for similarity; Postgres never stores
vectors. Each does the part it's suited for.

## Evidence Safety (Anti-Hallucination Gate)

Before generating any answer, the pipeline checks whether the best
reranked candidate clears `SIMILARITY_THRESHOLD` (currently `0.6`,
measured on the cross-encoder reranker's score). If it doesn't — e.g. the
uploaded judgment simply doesn't contain evidence relevant to the
question — the pipeline returns a fixed insufficient-evidence message
instead of asking the LLM to answer anyway.

This reduces the chance of a fabricated answer for questions the corpus
can't support. It is **not** described as "hallucination-proof" or "zero
hallucination" — the LLM still generates the wording of in-corpus
answers. After generation, claim-level verification (see Research
Extensions) checks each claim against the passages and removes the ones it
finds unsupported, but the verifier itself is imperfect: on the 39-claim
test set it caught about three in four unsupported claims (recall 0.77).

## Citations

Every grounded answer can include citations tied to the specific chunks
retrieved for it — case name, court, a relevance score, and the actual
excerpt of text the chunk contains. This data comes directly from the
indexed case/chunk records, not from the LLM, so a citation can always be
traced back to real, inspectable evidence rather than taken on faith.

## Upload Pipeline

Uploading a judgment moves it through six real, backend-reported
processing stages (polled by the frontend, not simulated):

| Stage | What happens |
|---|---|
| `extracting` | Text is pulled from the PDF/DOCX/TXT file |
| `chunking` | `LegalChunker` splits the text into structured passages |
| `extracting_entities` | Groq extracts judges/courts/acts/sections/parties |
| `embedding` | LegalBERT encodes each chunk into a vector |
| `indexing` | Vectors are upserted into ChromaDB and case/chunk rows are committed to PostgreSQL |
| `done` | The case is fully indexed and ready for research |

## Final Verification

### Release verification (2026-12-10)

Run on local `main`. Details: [`docs/research-readiness/P0_P1_REMEDIATION_REPORT.md`](docs/research-readiness/P0_P1_REMEDIATION_REPORT.md), section 9.

| Check | Result |
|---|---|
| Backend unit tests | 1,263 passed, 18 skipped (need `bash`), 0 failed |
| Backend API and integration tests | 40 not run locally (need a disposable test database) |
| Frontend (`vitest`) | 397 passed; `tsc` and `eslint` clean; production build succeeds |
| Docker stack on 8180, rebuilt | Healthy; `scripts/demo/healthcheck.sh` READY |
| Temporal questions on Rudul Sah (live container) | 7/7 expected answers |
| User isolation (live) | A non-uploader gets 404 on a private judgment; chat declines |
| CI | Backend lint job still fails on the style backlog (formatting commit pending) |

### Demo-sprint verification (2026-12-04)

Run on an isolated local stack (local PostgreSQL 16 copy, a copy of the
Chroma index, six public Supreme Court judgments, 1,486 passages); no
production data was used. Details: [`docs/demo-sprint/DEMO_READINESS.md`](docs/demo-sprint/DEMO_READINESS.md).

| Check | Result |
|---|---|
| Backend unit tests | 917 passed, 18 skipped, 0 failed |
| Browser: login, dashboard, library, upload, chat with citations and claim verification, View Source, follow-up, search (incl. date filters), summary, timeline, events graph, graph temporal Q&A, compare, analytics, benchmarks | Working (see the readiness report for limitations) |
| Out-of-corpus refusal (Navtej Johar) | Refused 3 of 3 runs |
| LLM rate-limit handling | Graceful "model is busy" message; partial timelines flagged |
| Temporal / verification evaluations | Reproduced from the current code; see [`docs/demo-sprint/RESEARCH_EVIDENCE.md`](docs/demo-sprint/RESEARCH_EVIDENCE.md) |

### Earlier verification (before the move to Neon)

The results below were captured from one earlier local verification run,
when the database was Supabase PostgreSQL at Alembic head `0002`. The
current head is `0003` and the database is Neon. They
describe what worked in that environment at that time — they are **not**
production benchmarks, guaranteed performance numbers, or permanent
limits.

| Check | Result |
|---|---|
| Backend `/health` | PASS |
| Supabase PostgreSQL (17.6) connectivity | PASS |
| Alembic migration state | at head (`0002`) |
| PostgreSQL case count (at verification time) | 9 |
| Chroma vector count (at verification time) | 22 |
| LegalBERT | Loads; real 768-dim embeddings verified |
| Cross-encoder reranker | Loads; real scores verified |
| Groq generation | Verified with a real request |
| Groq streaming | Verified with a real streamed request |
| Frontend type-check | 0 errors |
| Frontend lint | 0 errors/warnings |
| Frontend production build | PASS |
| Browser golden path (login → upload → 6 stages → Case Viewer → chat → citations) | PASS |
| 9-question RAG verification (see below) | PASS |
| Out-of-corpus refusal | PASS (2/2 rejected) |
| Citation rendering + full-case navigation | PASS |
| Conversation continuity across follow-ups | PASS |

**Questions tested** against one uploaded judgment: a direct factual
question, a more specific factual question, a "why" follow-up, an
additional in-corpus legal question, an entity question (judges/parties),
a paraphrased question using substantially different wording than the
judgment text, a final-holding question, and two unrelated out-of-corpus
questions (including a GDPR question). All in-corpus questions produced
citation-backed answers with the citation's `case_id` matching the
scoped case; both out-of-corpus questions were rejected by the evidence
gate with zero citations returned.

## Setup

### Prerequisites

- Python 3.11+ (backend `Dockerfile` pins `python:3.11-slim`; this
  project has also been run and verified on 3.13)
- Node.js 20+
- A PostgreSQL database (the current deployment uses Neon; any standard
  PostgreSQL 14+ works, and the local QA stack used PostgreSQL 16)
- A [Groq](https://console.groq.com) API key
- ~450MB free disk for the local LegalBERT model cache

### Backend

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

cp ../.env.example .env
# edit backend/.env — see Environment Variables below

alembic upgrade head

uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Frontend: http://localhost:5173 · Backend: http://localhost:8000 · API
docs: http://localhost:8000/api/docs

### Environment Variables

Key variables in `backend/.env` (see `.env.example` for the full list):

```bash
# Database: either one URL ...
DATABASE_URL=postgresql+asyncpg://user:password@host/dbname
DATABASE_SSL=require            # "", "require" or "verify-full" (Neon: require)
# ... or the separate parts (used only when DATABASE_URL is empty)
POSTGRES_HOST=your_postgres_host
POSTGRES_PORT=5432
POSTGRES_DB=postgres
POSTGRES_USER=your_postgres_user
POSTGRES_PASSWORD=your_postgres_password

# Vector store — embedded runs in-process, persisting to disk
CHROMA_MODE=embedded
CHROMA_PERSIST_DIRECTORY=./chroma_data

# Embeddings — local LegalBERT
EMBEDDING_PROVIDER=legalbert
EMBEDDING_MODEL=nlpaueb/legal-bert-base-uncased

# Document privacy: an uploaded judgment is readable only by its uploader.
# Uploads by these accounts (comma-separated user ids) are published to every
# signed-in user, e.g. a curated set of public judgments. Empty = nothing shared.
PUBLIC_UPLOADER_IDS=

# LLM
LLM_PROVIDER=groq
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=openai/gpt-oss-20b

# RAG
SIMILARITY_THRESHOLD=0.6
```

`EMBEDDING_MODEL` can point at a Hugging Face model id (downloaded on
first use) or a local directory containing a previously-downloaded
checkpoint, as this project's own `backend/.env` does.

## Docker Deployment

`docker-compose.deploy.yml` runs the stack the app uses today on one host:
the backend (LegalBERT, embedded Chroma, Groq, the Postgres database from
`backend/.env`), Redis, and an nginx `web` container that serves the built
frontend and proxies `/api`, `/ws` and `/health` to the backend — one origin,
no CORS setup.

1. Add a non-default `REDIS_PASSWORD=...` to `backend/.env` (production
   startup refuses the default). Everything else is read from that file;
   the compose file overrides only the host-specific paths.
2. Build and start:

   ```bash
   docker compose -f docker-compose.deploy.yml up --build -d
   ```

3. Open http://localhost:8080 (set `APP_PORT` to change the port; on Windows,
   8080 may sit in a Hyper-V/WSL reserved range — the demo laptop uses
   `APP_PORT=127.0.0.1:8180`, and Tailscale Funnel must target that same port:
   `tailscale funnel --bg 8180`). The first
   start takes a few minutes while the models warm up; `docker compose -f
   docker-compose.deploy.yml ps` shows the backend as `healthy` when ready.

Mounted from the host, so data survives rebuilds: `backend/chroma_data` (the
vector index), `backend/uploads` (uploaded judgments) and `benchmark_results`.
The backend runs a single worker (see below) and needs about 4 GB of RAM. If
it is served under another URL, add it to `CORS_ORIGINS`, and for Google
sign-in point `GOOGLE_REDIRECT_URI` / `FRONTEND_URL` at it.

`docker-compose.yml` (+ `docker-compose.prod.yml`) is the older fully
self-hosted variant with its own Postgres, Chroma server and Ollama.

## Embedded Chroma — Single-Process Constraint

`CHROMA_MODE=embedded` runs ChromaDB in-process, persisting to a local
directory (`CHROMA_PERSIST_DIRECTORY`). This directory is a single-writer
SQLite-backed store: **only one backend process should access it at a
time.** Do not run multiple backend workers or multiple `uvicorn`
processes against the same embedded Chroma data directory — this is a
development/demo constraint, not a scalability feature.

## Redis

The codebase can use Redis for response caching and the refresh-token
denylist, but it is **not required to run the application**. If Redis is
unreachable, the cache falls back to an in-process memory store (logged at
debug level), so caching still works inside one backend process but is lost
on restart and not shared between processes. The one exception
is refresh-token revocation checking, which fails closed (rejects the
refresh rather than silently trusting it) if Redis is unavailable — a
deliberate security choice, not a crash. Installing Docker solely to run
Redis is not necessary for local development or this project's demo path.

## Project Structure

```
chronolegal/
├── backend/
│   ├── app/
│   │   ├── api/v1/endpoints/     # REST endpoints (auth, chat, search, cases, ner, ...)
│   │   ├── core/                 # Config, database, security, Redis
│   │   ├── middleware/           # Rate limiting, security headers
│   │   ├── models/               # SQLAlchemy models
│   │   ├── repositories/         # Data-access helpers
│   │   ├── schemas/               # Pydantic request/response schemas
│   │   └── services/
│   │       ├── ai/               # RAG pipeline, embeddings, LLM provider, NER, reranker
│   │       └── legal/            # Case/chunk business logic
│   └── tests/
├── frontend/
│   └── src/
│       ├── pages/                # Route-level page components
│       ├── components/           # Reusable UI (layout, chat, search, ui primitives)
│       ├── services/             # Axios API client
│       ├── store/                # Zustand state
│       └── types/                # TypeScript types
├── ai/                            # Standalone AI/data scripts
├── scripts/
│   ├── data/                     # Dataset ingestion pipeline
│   └── setup/                    # Admin user creation
├── database/                      # SQL migrations/seeds
├── docs/                          # Architecture notes, ADRs, deployment/install guides
├── tests/                         # e2e and performance test suites
├── docker-compose.yml
├── Makefile
└── .env.example
```

## Limitations

- This is a college/research project, not a substitute for professional
  legal advice.
- Answer quality depends entirely on the uploaded corpus and what the
  retriever actually surfaces — it cannot answer from knowledge outside
  the indexed judgment(s).
- Answer wording depends on the configured Groq model
  (`openai/gpt-oss-20b`); results will differ with a different model.
- The evidence threshold reduces but does not eliminate the possibility
  of an unsupported answer.
- Embedded Chroma requires single-process access (see above).
- Redis is optional; without it, caching uses in-process memory (lost on
  restart) and refresh-token revocation checks fail closed.
- The LLM provider's free plan limits throughput (about 8,000 tokens per
  minute and 200,000 per day); heavy use returns a "model is busy" message
  until the limit resets.
- Answers can fail to name which judgment laid down a rule ("Which judgment
  … in which year?" was refused 2 of 3 times), and some phrasings of a
  question retrieve the wrong passages (see the demo readiness report).
- Temporal event extraction scores F1 0.94 on development judgments but
  0.31 on a held-out judgment; the evaluation sets are small and the labels
  are AI-drafted, not yet human-reviewed.
- The Search page uses dense retrieval and reranking only (no keyword
  stage), and its date filter is applied to the top candidates retrieved.

Demo-sprint documents (demo script, IEEE submission material, evidence,
diagrams, report, slides): [`docs/demo-sprint/`](docs/demo-sprint/).
- Processing a judgment (chunking, NER, embedding, reranking) is
  CPU-bound and can take a noticeable amount of time on modest hardware.
- LegalBERT and the cross-encoder reranker are loaded locally at startup
  and need real memory and disk (~450MB model cache) — this is not a
  lightweight, always-on hosted API call.
