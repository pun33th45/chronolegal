# ChronoLegal: architecture

ChronoLegal answers questions about Indian court judgments with cited passages. It checks each answer claim against the evidence and builds a timeline and event graph for each judgment.

## Components

```
Browser (React 19 + TypeScript + Vite 6)
   │  same-origin /api/v1, /health
   ▼
nginx (web container, port 8180 on the host)
   │
   ▼
FastAPI backend (Python 3.11)
   ├── Auth: JWT access tokens, per-account and per-IP login limits (Redis)
   ├── Access rule (services/legal/access.py): an upload is readable only by its uploader
   ├── Retrieval:   BM25 + LegalBERT dense → RRF fusion → cross-encoder rerank
   ├── Generation:  hosted LLM (Groq, openai/gpt-oss-20b) with a grounding prompt
   ├── Verification: claim split → NLI entailment + key-fact check → speaker check → correction
   └── Temporal:    rule-based event extraction → temporal graph → deterministic QA
   │
   ├── PostgreSQL (Neon, external): users, judgments, passages metadata, conversations
   ├── ChromaDB (embedded, bind-mounted): passage vectors
   └── Redis: cache and rate-limit counters
```

Docker Compose (`docker-compose.deploy.yml`) runs three services: `redis`, `backend` and `web`. PostgreSQL is external. For the demo, the laptop's port 8180 is published through Tailscale Funnel, and the Vercel-hosted frontend calls that backend.

## Request flow: a legal question

1. **Retrieve.**
   - BM25 over all readable passages, and dense search with `nlpaueb/legal-bert-base-uncased` embeddings in ChromaDB.
   - Reciprocal-rank fusion of the two lists.
   - Reranking with `cross-encoder/ms-marco-MiniLM-L-6-v2`.
   - Only judgments the user may read are searched (`Scope` in `access.py`).
2. **Gate.** If the best evidence scores below the threshold (0.6), the answer is "The uploaded legal corpus does not contain sufficient evidence to answer this question."
3. **Generate.**
   - The LLM receives numbered passages and must cite them as `[n]`.
   - The prompt tells it to say who is speaking (Court, dissent, counsel).
4. **Verify** (`services/verification/`).
   - The answer is split into claims (`claims.py`). Statements about what the sources do not say are listed as "not scored".
   - Each claim is scored against 1–3 sentence windows of the evidence:
     - NLI entailment with `cross-encoder/nli-deberta-v3-small`;
     - key-fact coverage (dates, amounts, names, provisions).
   - The speaker check (`speaker.py`): a claim that "the Court held" X is not supported by a dissent or by counsel's argument.
   - If the NLI model is unavailable, a lexical method is used and labelled `lexical`. It checks negation separately.
   - Unsupported claims are removed or marked. Each claim gets a status: SUPPORTED, PARTIALLY_SUPPORTED or UNSUPPORTED.
5. **Display.**
   - Citation chips open the exact passage.
   - Verification details are hidden until the user turns on "Show verification".

## Temporal knowledge graph (`services/temporal/`)

- `event_extractor.py`: rule-based triggers find events (arrest, acquittal, orders, release, hearings) with dates, actors and the source sentence. The extractor version is `rule-1.4`.
- `source_attribution.py`: marks events stated by a party, an affidavit or a separate opinion.
- `relations.py`: orders events by stated dates and keeps date conflicts. One act reported with two dates is flagged as `same_act_two_dates`, and no order is computed between the two.
- `case_graph.py`: case-level graph (version 2) of court, judges, parties and cited cases.
- `graph_questions.py` and `reasoning.py`: deterministic answers, with no language model:
  - "which court" questions;
  - before, after and between;
  - intervals between events.

  When a question cannot be settled, the status is `undetermined` or `answered_not_a_court`.
- Graphs are cached per judgment and rebuilt when the extractor version changes.

## Privacy and security

- Uploads are private to the uploader. A judgment a user may not read returns 404, the same response as a missing judgment.
- Passwords are hashed with bcrypt and tokens are JWT. Login is rate-limited per account and per IP.
- The WebSocket chat endpoint is not mounted.
- Secrets are read from `backend/.env`, which is not in Git.

## Source map

| Area | Path |
|---|---|
| API routes | `backend/app/api/v1/endpoints/` |
| Retrieval and generation | `backend/app/services/ai/` (`rag_pipeline.py`, `lexical_index.py`, `embedding_service.py`, `reranker.py`) |
| Verification | `backend/app/services/verification/` |
| Temporal | `backend/app/services/temporal/` |
| Access control | `backend/app/services/legal/access.py` |
| Frontend | `frontend/src/` (`features/chat`, `features/temporal`) |
| Benchmarks | `backend/app/services/benchmark_suites.py`, `benchmark_results/` |
