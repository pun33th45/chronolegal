# Test Report

Verified on 2026-12-01 (final QA pass), Windows 11, Python 3.13.5 (`backend/.venv`), branch
`feature/temporal-evidence`.

## Summary

| Check | Before the upgrade | Final | New |
|---|---|---|---|
| Backend unit + HTTP tests (`pytest tests/unit`) | 593 passed, 18 skipped | **739 passed, 18 skipped, 0 failed** | 146 |
| Frontend tests (`vitest run`) | 191 passed | **210 passed, 0 failed** (30 files) | 19 |
| Frontend type-check (`tsc --noEmit`) | clean | clean | — |
| Frontend lint (`eslint src`) | — | clean | — |
| Frontend production build (`vite build`) | — | builds (pre-existing chunk-size warning) | — |
| Backend lint (flake8, new code) | — | clean | — |

The 18 skipped backend tests need an isolated PostgreSQL test database. They were skipped before the
upgrade too. They were not run, because the configured database is a shared Supabase instance.

```bash
cd backend  && .venv/Scripts/python -m pytest tests/unit -q
cd frontend && npx vitest run && npx tsc --noEmit && npx eslint src
```

In unit tests the research extensions are off by default (`tests/unit/conftest.py`), so the existing
tests keep testing the baseline pipeline; the new tests switch them on. No test downloads the NLI
model, writes to PostgreSQL, or writes graphs outside a temporary directory.

## What is covered, by level

| Level | Tests |
|---|---|
| Module unit | `test_temporal_extraction.py` (41), `test_temporal_reasoning.py` (26), `test_claim_verification.py` (22), `test_derived_claims_and_citations.py` (21), `test_research_eval.py` (22: incl. ablation resume / mixed-commit refusal / completeness, human-review import) |
| Pipeline integration (real temporal + verification code, faked retrieval and LLM) | `test_research_pipeline.py` (10): prompt contents, evidence gate, unsupported-claim removal, computed gap kept, features off = baseline, graph-only ablation, stream event order, saved verified answer + `messages.metadata`, `MessageRead.analysis` |
| HTTP (real FastAPI app via TestClient; DB and vector store faked) | `test_temporal_api.py` (6): `/temporal/{id}/graph|events|extract|query`, `/verify/`; response keys checked against the frontend types; 404 / 409 / 422; auth required; upload hook with real `LegalChunker` output |
| UI components | `features/temporal/temporal.test.tsx` (10), `lib/citations.test.ts` (2) |
| UI page integration with **real backend output** (graph, temporal answer and verification record exported from the backend for Rudul Sah, real NLI model) | `EventsTab.integration.test.tsx` (4): Case Viewer `?tab=events`, graph nodes = extracted events, event inspector with highlighted source passage and link, temporal QA, 409 error. `ChatResearch.integration.test.tsx` (3): SSE stream in backend order, verified answer replaces the draft, `【1】` shown as `[1]`, derived-claim calculation shown, panels restored after reload from `message.analysis`, old messages without analysis |
| Live, non-mocked | event graphs for all 6 judgments; NLI on real passages; `RAGPipeline.run` with real LegalBERT, Chroma, reranker, Groq and NLI in the completed ablation runs |

## Required areas

| Area | Where |
|---|---|
| Event extraction; missing dates; uncertain expressions | `test_temporal_extraction.py` |
| Relation classification; ordering; contradictions; time gaps | `test_temporal_extraction.py`, `test_temporal_reasoning.py` |
| Claim extraction; evidence matching; unsupported claims | `test_claim_verification.py` |
| Derived (computed) claims, correct and wrong | `test_derived_claims_and_citations.py` |
| Citation correctness and the `【n】` / `[n]` formats | `test_claim_verification.py`, `test_derived_claims_and_citations.py`, `lib/citations.test.ts`, chat integration test |
| Unanswerable questions | reasoning (`anchor_not_found`), pipeline gate, HTTP query |
| Existing functionality | all 593 + 191 pre-existing tests pass. Two assertions in `test_retrieval_benchmark.py` were extended for the new nDCG metric |

## Still not tested

* **A browser session against a running backend — BLOCKED (2026-12-01 22:43).** The backend cannot start: the
  configured Supabase project (`gfnmuqnsixnrvcsowfxz`) is rejected by the pooler ("tenant/user not found") and its
  hostname does not exist in DNS (checked with the local resolver and 8.8.8.8). No browser result is recorded. The page tests mount the real pages and real backend payloads, but with HTTP mocked.
  The manual checklist is in `IMPLEMENTATION_STATUS.md`.
* The non-streaming `POST /chat/` path end to end (the stream path and `RAGPipeline.run` are covered).
* Database integration tests.
