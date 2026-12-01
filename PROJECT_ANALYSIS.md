# ChronoLegal — Project Analysis (pre-upgrade baseline)

Inspection date: 2026-12-01. Baseline preserved in Git as commit `f367917`
(branch `snapshot/pre-temporal-upgrade`); the research upgrade lives on
`feature/temporal-evidence`.

## 1. Architecture

```
React 19 + Vite SPA  ──HTTP/SSE──▶  FastAPI (async)  ──▶ PostgreSQL (Supabase, SQLAlchemy async + Alembic)
                                       │             ──▶ ChromaDB (embedded, ./chroma_data) — passage vectors
                                       │             ──▶ Redis (optional cache; in-process fallback)
                                       └──▶ Models: LegalBERT (embeddings), ms-marco MiniLM cross-encoder (rerank, int8),
                                                    Groq LLM (openai/gpt-oss-20b via langchain-groq)
```

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript, Vite 6, Tailwind, TanStack Query, Zustand, React Router, Recharts, Vitest |
| Backend | FastAPI 0.115, SQLAlchemy 2 (async), Alembic, Pydantic 2, loguru, slowapi |
| Retrieval | LegalBERT 768-d (`./.model_cache/legalbert`), Chroma 1.5.9, rank_bm25, RRF (k=60), cross-encoder rerank |
| Generation | `LLM_PROVIDER` factory (groq / openai / anthropic / ollama); Groq in `.env` |
| Tests | pytest (593 unit tests passing at baseline, 18 skipped DB tests), Vitest (191 at baseline) |

## 2. Folder structure (relevant parts)

```
backend/app/api/v1/endpoints/   auth, chat (SSE), search, cases, compare, summary, ner, timeline,
                                analytics, feedback, documents (upload), admin, benchmarks, benchmark_suites
backend/app/services/ai/        rag_pipeline, embedding_service, reranker, lexical_index, query_rewriter,
                                document_processor (upload), chunker, ner_service, timeline_service,
                                judgment_date, case_metadata, compare_evidence, prompt_templates, llm_provider
backend/app/services/legal/     case/conversation/analytics/user services, provenance
backend/app/models/             LegalCase, CaseChunk, Conversation, Message (JSONB metadata column), User, ...
backend/benchmarks/             retrieval benchmark (BM25 vs hybrid; Recall@k, MRR) and suites
backend/tests/unit              ~70 test modules
frontend/src/pages/             Dashboard, Search, Chat, CaseViewer (Judgment/Entities/Timeline/Summary tabs),
                                Compare, Upload, KnowledgeBase, Analytics, Benchmarks, Admin, ...
benchmark_results/              datasets (30 labelled retrieval questions) and run outputs
```

## 3. Located components

| Requested component | Where |
|---|---|
| Ingestion & preprocessing | `services/ai/document_processor.py` (PDF/DOCX/TXT → text → `LegalChunker` → NER (LLM) → judgment date → metadata → LegalBERT → Chroma upsert → Postgres rows) |
| LegalBERT semantic retrieval | `services/ai/embedding_service.py` (`similarity_search`) |
| BM25 | `RAGPipeline._bm25_rank` and `services/ai/lexical_index.py` (pre-built BM25 candidates) |
| RRF | `RAGPipeline._reciprocal_rank_fusion` / `_fuse_results` |
| Cross-encoder reranking | `services/ai/reranker.py` (`cross-encoder/ms-marco-MiniLM-L-6-v2`, int8) |
| LLM answer generation | `RAGPipeline.run/stream` + `prompt_templates.LEGAL_QA_*` + `llm_provider` |
| Citations | `Citation` objects built per reranked passage (`chunk_id = {case_id}__chunk_{n}`); `[n]` markers in the answer; invalid markers stripped (`_strip_invalid_citations`) |
| Evidence gate | max rerank score < `SIMILARITY_THRESHOLD` (0.6) → "insufficient evidence" answer |
| Summaries / timeline / comparison / analytics | `summary_service`, `timeline_service` (LLM map-reduce, unverified dates), `compare` (representative passages), `analytics_service` |
| Storage | Postgres: cases, chunks, conversations, messages (`messages.metadata` JSONB unused), users; Chroma: vectors + chunk metadata |

## 4. Working features at baseline

Upload with staged processing, case viewer, NER, LLM timeline, summaries, case comparison,
semantic/hybrid search, case-scoped research chat with streaming and citations, analytics,
in-app retrieval benchmarks, Google/JWT auth. Baseline unit tests: **593 passed, 18 skipped**.

## 5. Gaps relative to the research objectives

* The existing **timeline** is an LLM extraction: dates are copied as strings, events have no
  link to a passage, no relations, no precision, and chronological sorting is a string sort.
* No representation of **temporal relations**, no temporal question handling — chronology
  questions rely entirely on the LLM reading 5 passages.
* **Citations are not verified**: a `[n]` marker is kept if `n` is in range, whether or not
  passage `n` says what the sentence claims.
* The retrieval benchmark has BM25 and hybrid, but **no dense-only baseline and no nDCG**.

## 6. Integration opportunities used

* `RAGPipeline.run/stream` — insert temporal reasoning after reranking and verification after generation.
* `messages.metadata` JSONB — persist temporal/verification records without a migration.
* Chroma passages (same `chunk_id`s as citations) — the event extractor reads exactly the passages retrieval uses, so every event is citable.
* The existing upload pipeline — build the event graph right after indexing.
* The existing benchmark harness — add the dense baseline and nDCG instead of a parallel harness.

## 7. Compatibility issues and risks found

| Issue | Handling |
|---|---|
| `.env` points at a **shared Supabase database** | No schema change; graphs stored as JSON files; no test or benchmark writes to Postgres |
| Groq free tier ≈ 8k tokens/min | Event extraction is rule-based (no LLM); ablation is paced and retries on 429 |
| The configured LLM writes citations as `【1】`, not `[1]` | Pre-existing: `_strip_invalid_citations` and the UI only understand `[n]`. The verifier accepts both; normalising the format is listed as follow-up |
| Chunk offsets (`start_char`) do not match chunk text (whitespace was normalised) | Passages are stitched by exact overlap instead |
| Windows console encoding (cp1252) | Scripts set UTF-8 where they print legal text |
| Many uncommitted changes on `main-sync` at start | Committed as a snapshot on a separate branch before any change |
