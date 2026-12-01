# ChronoLegal — Final Pre-Demo Verification

**Date:** 26 October 2026 (demo: 27 October) · **Branch:** `main-sync` @ `4358775` plus uncommitted work · Nothing committed, pushed or deployed.

**Statuses:**
- **PASS** — executed and passed, with evidence.
- **FAIL** — executed and failed.
- **BLOCKED** — could not be run safely.
- **NOT RUN** — deliberately not run.
- **KNOWN LIMITATION** — confirmed, not fixed.

## 1. Overall readiness: **READY WITH LIMITATIONS**

The full judge journey was driven in a real headless browser (Edge) against the live backend and live data. It covers sign-in, the dashboard, the knowledge base, search, the Rudul Sah judgment, case-scoped chat with follow-up / reload / new conversation, global chat, and the Benchmarks page. Everything passed except the items below.

Three confirmed defects were fixed and re-verified:
- AI tabs showed false empty results or failed silently when the LLM was rate-limited.
- An in-app benchmark run crashed while its status was being polled (Windows file lock).
- Rate-limit errors reached the browser as unreadable 500s.

What can still go wrong in front of judges is in **section 11**. In short:
1. **Groq's free tier allows 8,000 tokens per minute.** Rapid questions or AI tabs return "busy, wait a minute". This now shows clearly instead of failing silently.
2. **One natural phrasing of the Rudul Sah compensation question gets a wrong answer.** Use the tested phrasing in section 14.
3. **Sessions end after 60 minutes** (refresh doesn't work without Redis). Sign in shortly before presenting.
4. **The public Vercel site is a 7 October build.** Present from `http://localhost:5173`.

## 2. Environment and process status (initial state → final state)

| Item | Finding |
|---|---|
| Git | `main-sync` = `origin/main` (`4358775`), 0 ahead. Large uncommitted tree from three workstreams (this one, the latency work, and another session's benchmark suites and chat scope). All of it was preserved. No reset, stash, commit or push. |
| Backend :8000 | Initially PID 16724, started 17:26 by another Claude session, running code older than the latency changes. Restarted three times with your approval (process ownership checked each time), each restart to load verified fixes. Final process started ≈18:37 local. Log: `%TEMP%\cl-backend-final.log`. |
| Restarts and data | Before the first restart: 5 judgments; per-case chunks 52 / 105 / 186 / 968 / 51 match Chroma (1,362 vectors); 22 benchmark runs. After every restart: **identical** (snapshot compared), PASS. Alembic ran no migration (last migration 0003, 5 October, committed). |
| Frontend :5173 | Vite dev server (PID 11468/19868, started 16:50, `npm run dev -- --strictPort`). Dev mode calls `http://localhost:8000/api/v1`, which is in `CORS_ORIGINS`. |
| Backend config (no secrets shown) | `APP_ENV=development`, `LLM_PROVIDER=groq` (`openai/gpt-oss-20b`), `CHROMA_MODE=embedded` (`./chroma_data`), `EMBEDDING_PROVIDER=legalbert` (local weights, SHA-256 verified by `/cases/index-info`), no Redis (in-process cache fallback). |
| Public exposure | **Tailscale Funnel is ON**: `https://puneeth.tailf0ac95.ts.net` → `http://127.0.0.1:8000`. |
| Vercel | `chronolegal.vercel.app` serves `index-BuJ07Z7y.js`, the frozen 7 October build. It lacks the Benchmarks page and the recent fixes. **Do not use it for the demo.** |
| Other session | `chronolegal-main-81` built the benchmark suites today. After my verification finished, it started **latency work on the retrieval files** (`rag_pipeline.py`, `reranker.py`, `lexical_index.py`, `embedding_service.py`, `config.py`) at your request. Anything it changes after ≈18:45 is **not covered by this report**. Re-run section 13's checks after it finishes. |

## 3. Core workflow verification (live browser, headless Edge over CDP, test account)

Test account (created with your approval, non-admin): `final.verify.20261026@example.com`. It created only 3 conversations of its own. No uploads, no deletes.

| # | Workflow | Status | Evidence |
|---|---|---|---|
| A1 | Protected routes when signed out | PASS | `/chat`, `/benchmarks`, `/cases/<id>` and `/knowledge-base` → `/login?next=…`. `/dashboard` → `/login` (no `next`, cosmetic). |
| A2 | Sign in through the login form | PASS | `/login` → `/dashboard`. Login POST seen; no console errors. |
| A3 | Dashboard | PASS | "Searching 5 judgments across 1 court", recently indexed list, no failed requests. |
| A4 | All 8 sidebar links | PASS | `/dashboard`, `/knowledge-base`, `/chat`, `/compare`, `/search`, `/upload`, `/analytics`, `/benchmarks` load with 0 console errors, 0 failed requests, 0 HTTP errors, no error boundary. |
| A5 | Session refresh | **KNOWN LIMITATION** | `POST /auth/refresh` with a valid refresh token → **401**. Access token lasts 3,600 s, then the app signs you out (AUD-02; needs Redis or a durable denylist). |
| A6 | Google sign-in | NOT RUN | Needs your Google account. |
| B1 | Knowledge base | PASS | All 5 judgments listed; "Total 5 · Indexed chunks 1362 · Ready 5". |
| B2 | Search | PASS | "compensation for illegal detention" → 10 results in 1.7 s, Rudul Sah first. |
| B3 | Passage counts vs index | PASS | DB `chunk_count` = `/chunks/count` = Chroma for all 5 judgments (sum 1,362). |
| B4 | Upload validation | PASS | Fake PDF → 400 "contents do not match its type"; empty → 400; legacy `.doc` → 400; `.exe` → 400. Judgment count still 5. |
| B5 | Real upload / duplicate upload (live) | NOT RUN | Would change the shared production corpus seen by judges and the benchmark fingerprint. Covered by unit tests (`test_upload_safety.py`, part of the 579 passes). |
| B6 | Records survive a restart | PASS | Snapshot identical across all three restarts (section 2). |
| C1 | Rudul Sah: Judgment tab and metadata | PASS | Header, court, 1 August 1983, full text from the JUDIS PDF, source file "Rudul Sah vs State of Bihar.pdf", 51 indexed chunks. Requests used only `…_631c2d20`. |
| C2 | Similar-case links | PASS | Links to R.C. Poudyal and D.K. Basu (`/cases/<their ids>`). |
| C3 | Entities / Timeline / Summary | **FAIL → FIXED** | First run (while another session used the Groq quota): Entities showed "No entities detected" in every category (a false result); Timeline spun forever; Summary failed as a CORS/network error. Backend log: Groq 429 (8,000 TPM). Fixed (section 10) and covered by tests; the rate-limited state now shows "The AI model is busy right now… try again" with a retry button. Each tab sent only this judgment's id (`POST /ner/ {case_id: …631c2d20}`, `GET /timeline/…631c2d20`, `POST /summary/ {case_id: …631c2d20}`). **Not re-run live after the fix** with spare quota; the error path is unit-tested only. |
| C4 | Research in Chat link | PASS | `/chat?case=upload_…_631c2d20&name=Rudul+Sah+v.+State+of+Bihar+and+Another` |
| C5 | Metadata quality | KNOWN LIMITATION (P3) | The bench shows as "Y.V. ((cj) Bench: Chandrachud, Y.V. ((cj) Sen +1", garbled extraction from the JUDIS header. Cosmetic. |

## 4. Case-scoped retrieval, streaming and citations (live)

| # | Check | Status | Evidence |
|---|---|---|---|
| D1 | Case id kept in URL and state | PASS | Banner: "CASE-SCOPED RESEARCH Active: Rudul Sah v. State of Bihar and Another". |
| D2 | Backend receives the case id | PASS | Every `POST /chat/stream` body had `filters: {"case_id": "upload_…_631c2d20"}` (q1, q2). |
| D3 | Passages only from the selected judgment | PASS | Saved conversation `80b32884-…`: all 5 citations of q1 and of q2 have `case_id = …631c2d20`. |
| D4 | Citations valid and visible | PASS | Inline references `[2]` (q1) and `[3]` (q2) are within 1–5; 5 of 5 citation cards visible in the page. |
| D5 | Answer grounded and correct | **PARTIAL — see K2** | q2 ("barred from suing?") is correct: the compensation was palliative and does not preclude a suit for damages, quoted from the judgment. q1 ("What compensation did the Supreme Court order… and why?") is **wrong**: "did not award any monetary compensation". The ₹30,000 order (chunks 7 and 47) was not in the top 10 for that wording. Reworded "How much did the court order the State of Bihar to pay Rudul Sah?" ranks chunk 47 **first** (relevance 0.997) via `POST /cases/<id>/retrieve`. **Verified end to end** through `POST /chat/stream` (case-scoped): "The court ordered the State of Bihar to pay Rudul Sah an additional sum of Rs 30,000, in addition to the Rs 5,000 already paid… [1]", with citation 1 = chunk 47 and all 5 citations from Rudul Sah. Not caused by today's pool change: case-scoped chat uses the whole-judgment pool, which was untouched. |
| D6 | Follow-up keeps scope | PASS | q2 used the same conversation and the same `case_id` filter. |
| D7 | Reload keeps scope and history | PASS | After `Page.reload`: same URL with `?case=…`, scoped banner, messages visible. |
| D8 | New conversation | PASS (intended) | "New conversation about this judgment" → `/chat?case=…631c2d20`, still scoped. |
| D9 | Global research | PASS | `/chat` banner "GLOBAL RESEARCH"; request had **no** filters; citations from Rudul Sah and D.K. Basu; references `[1]–[5]` valid. |
| D10 | Invalid or unknown case id never falls back to global | PASS | UI: `?case=not a valid id!!` and `?case=upload_doesnotexist_0000` both show "CASE-SCOPED RESEARCH UNAVAILABLE…" and disable the input. API: unknown id → 404; empty, non-string or 300-char id → 422; **no conversation created, no LLM call**. |
| E1 | Streamed answers complete | PASS | q1 16.2 s, q2 13.3 s, global 12.8 s end to end (retrieval + Groq), full text saved. |
| E2 | Split SSE chunks | PASS (unit) | `src/lib/sse.test.ts` within the 175 frontend passes. |
| E3 | Invalid citation references not shown as valid | PASS (unit + live) | `chat.py` strips out-of-range `[N]` (unit tests); live answers contained only valid references. |
| E4 | Duplicate submission prevented | PASS | 0.4 s after sending, the Send button was disabled and the box cleared; a second click produced **1** stream request, not 2. |
| E5 | Errors shown clearly | PASS (unit) / partly live | Rate-limit errors in chat now say "The AI model is busy… try again"; others say "An internal error occurred…". Timeouts have a dedicated message. A live 429 in chat was not reproduced. |
| E6 | Console noise | KNOWN LIMITATION (P2) | On the first message of every new conversation the page requests `/chat/conversations/null` (422). The conversation still loads. Cause: `ChatPage.tsx:250` calls `refetchConv()` from the old closure. Left unchanged the night before the demo (the page was edited today by another session). |

## 5. Benchmark results (actual run IDs)

**Retrieval benchmark** (dataset `chronolegal-retrieval-2026-10-12` v1, sha `a37c1845…`, 30 questions, **0 failed / excluded**, corpus 1,362 passages sha `b4846be2…`, unchanged before and after each run). nDCG@10 is **not implemented** in this benchmark.

| Run | Where | Trials | BM25 R@5 / R@10 / MRR@10 | ChronoLegal R@5 / R@10 / MRR@10 | BM25 median · p95 | ChronoLegal median · p95 |
|---|---|---|---|---|---|---|
| `20261026T113802Z-c9d879` (historical reference) | in-app, old code, no warm-up | 1 | 0.4806 / 0.5272 / 0.6167 | 0.6289 / 0.6739 / 0.8111 | 69.8 · 89.0 ms | 433.8 · 709.1 ms |
| `latency_2026-10-26/final_verification_20261026` | CLI | 3 | same | same | 4.4 · 6.5 ms | 220.1 · 296.4 ms |
| **`20261026T130706Z-95ea5f` (shown on /benchmarks)** | in-app, restarted server, warm-up, AC power | 3 | **0.4806 / 0.5272 / 0.6167** | **0.6289 / 0.6739 / 0.8111** | **5.3 · 7.5 ms** | **235.0 · 338.6 ms** |
| `20261026T130430Z-7597d8` | in-app | — | — | — | — | **FAILED** (WinError 5, fixed in section 10); listed as failed, never as a result |

- Candidate pool: 6 dense + 10 BM25 (13.7 passages on average), all reranked.
- Stage medians for the final run: embed 55 ms, vector search 7 ms, BM25 candidates 8 ms (in parallel), fusion 1 ms, rerank 173 ms.
- The historical 70 ms BM25 figure was mostly rebuilding its index on every query. The honest gap is about +230 ms per question, about 44× slower. ChronoLegal is never described as faster.

**UI and exports (PASS):**
- `/benchmarks` shows run `…95ea5f` with exactly these values: 235 / 339 ms vs 5.3 / 7.5 ms, +230 ms, 63% / 67% / 0.811, stage bars, "retrieved 3 times per system".
- No console or HTTP errors.
- All six downloads return 200: `aggregate_metrics.csv`, `per_question.csv`, `run_config.json`, `rewrites.json`, `latency_breakdown.json`, `report.md`.
- `/runs/<id>/questions` returns 30.

**Additional benchmarks** (built and run today by the other session; listed via `/benchmark-suites`). I did not re-run them or check their numbers.

| Suite | Status |
|---|---|
| Retrieval ablation (BM25, dense, hybrid without rerank, full) | Implemented; 2 completed runs (`20261026T122436Z-8dc5aa`, `20261026T122627Z-3a75d6`). Not independently verified. |
| Legal answer quality (same LLM; BM25 vs ChronoLegal evidence; LLM judge) | Implemented; 1 completed run (`20261026T123345Z-5372f1`). Not independently verified. LLM-judged, not human-reviewed. |
| Efficiency / robustness (by query category) | Implemented as "robustness"; 1 completed run (`20261026T122738Z-0a7407`). Not independently verified. |

## 6. Latency before / after (same dataset and corpus, quality unchanged)

| | Before (in-app `…c9d879`) | After (in-app `…95ea5f`) |
|---|---|---|
| ChronoLegal median · p95 | 433.8 · 709.1 ms | **235.0 · 338.6 ms** |
| R@5 / R@10 / MRR@10 | 0.6289 / 0.6739 / 0.8111 | 0.6289 / 0.6739 / 0.8111 |

Cause and method are in `artifacts/RETRIEVAL_LATENCY_OPTIMIZATION_REPORT.md`:
- the rerank pool went from 12+12 to 6+10 candidates
- warm-up before timing, 3 trials, query-vector cache off
- a fair, prebuilt BM25 index

The 150 ms target was **not** met.

## 7. Frontend checks (`frontend/`)

| Check | Status | Evidence |
|---|---|---|
| Unit tests `npx vitest run` | PASS | 25 files, **175/175**. An earlier full run had 1 failure in `AnalyticsPage.test.tsx` (unchanged page). It passed 10/10 twice alone and 172/172 on the full re-run, so it is a load-related timing flake. |
| Type check `npm run type-check` | PASS | `tsc --noEmit` exit 0 |
| Lint `npm run lint` | PASS | `--max-warnings 0`, exit 0 |
| Production build | PASS | `VITE_API_URL=http://localhost:8000 npx vite build --outDir <scratchpad>` built in 14.6 s; only the existing ">500 kB chunk" warning. `frontend/dist` was not touched (the demo uses the dev server). |
| Chat scope, SSE, citations, benchmark rendering | PASS | `chatScope.test.ts`, `ChatPage.test.tsx`, `sse.test.ts`, `markdown.test.tsx`, `LatencyPanel.test.tsx`, Benchmarks page tests, new `CaseViewerPage.test.tsx` (3). |

## 8. Backend checks (`backend/`)

| Check | Status | Evidence |
|---|---|---|
| Safe unit suite | PASS | `DATABASE_URL=<unreachable dummy> pytest tests/unit` → **579 passed, 18 skipped, 0 failed**. |
| Skipped tests | KNOWN LIMITATION | All 18 are backup shell-script tests (`test_backup_retention.py` 8, `test_offhost_sync.py` 3, `test_supabase_backup_script.py` 7): "bash not available in this environment". |
| New tests | PASS | `test_llm_error_reporting.py` (7), `test_benchmark_status_write.py` (2); earlier today `test_retrieval_latency.py` (13). |
| API / integration tests against a database | NOT RUN | No isolated test database exists. These suites would drop tables in the live Supabase database (`conftest` `drop_all`). The root-level legacy suite was not run. |
| Health | PASS | `GET /health` → `{"status":"healthy","environment":"development"}`; 66 routes (including `/benchmark-suites`). |
| Startup | PASS | About 50 s to fully warm: DB pool 3/3, embedding pass, reranker pass, lexical index (1,362 passages); no migration run. |

## 9. Security and data integrity

| Area | Status | Evidence / note |
|---|---|---|
| Unauthenticated access | PASS | 16 data endpoints → 401 (or 405); only `/auth/providers` is public. |
| Admin endpoints | PASS | `/admin/stats` as a member → 403. |
| User isolation | PASS | Another user's conversation id → 404. |
| Case scope | PASS | Section 4 D10; malformed filters never reach the vector store. |
| Judgment deletion | PASS (unit) / NOT RUN live | Uploader or admin only: 12 tests in `test_case_delete.py`. Not exercised live (destructive). Deleting an unknown id → 404. |
| Upload validation and provenance | PASS | Section 3 B4; provenance labels and prompt-injection fencing unchanged (unit tests). Not attacked live. |
| Citation validation | PASS | Section 4 E3. |
| **Public dev-mode backend** | **FINDING (your decision)** | Funnel exposes :8000 publicly in development mode: `/api/docs` is public; registration is open; **any signed-up user can start and cancel benchmark runs** (`can_run: true` for a member; CPU-heavy). Options: set `BENCHMARK_RUNS_ADMIN_ONLY=true` in `backend/.env` (then your account needs admin to run benchmarks live), or turn the Funnel off if the demo is on this laptop (`tailscale funnel reset`). Not changed by me. |
| CORS | PASS | Allow-list only: `https://chronolegal.vercel.app`, `http://localhost:5173`, `http://127.0.0.1:5173`. LLM rate-limit errors now carry CORS headers (test). |
| Database migrations | PASS | No pending migration; startup `alembic upgrade head` is a no-op. |
| Secrets | PASS | Not printed or written to reports. One throwaway test password was briefly echoed in a 422 response; that account was never created and the password was discarded. |

## 10. Files modified in this verification (all uncommitted)

| File | Reason |
|---|---|
| `backend/app/core/exceptions.py` | New `LLMRateLimitedError` (429, "wait about a minute and try again"). |
| `backend/app/services/ai/llm_provider.py` | Provider failures become app errors: rate limit → 429, other failures → 503 with no provider details. App errors are handled inside the CORS middleware, so the browser can read them. |
| `backend/app/services/ai/ner_service.py` | A failed extraction is raised, never returned as "no entities". |
| `backend/app/services/ai/timeline_service.py` | If every chunk fails, an error is raised (not an empty timeline); partial results are kept. |
| `backend/app/api/v1/endpoints/chat.py` | Error branch only: a rate limit gets the "busy, try again" message. Existing edits in this file preserved. |
| `backend/app/services/benchmark_runs.py` | `_write_json` retries the atomic rename on Windows `PermissionError` (fixes the crashed run `…7597d8`). Same pattern as `benchmark_suites.py`. |
| `frontend/src/pages/CaseViewerPage.tsx` | Error banner with "Try Again" on Entities, Timeline and Summary; Timeline no longer spins forever or auto-retries a rate limit. |
| Tests | `backend/tests/unit/test_llm_error_reporting.py`, `backend/tests/unit/test_benchmark_status_write.py`, `frontend/src/pages/CaseViewerPage.test.tsx`. |
| Artifacts | This report; `benchmark_results/latency_2026-10-26/final_verification_20261026/`; in-app runs `benchmark_results/runs/20261026T130430Z-7597d8` (failed) and `…130706Z-95ea5f`. |

Earlier today, the latency work changed retrieval and benchmark files; they are listed in `RETRIEVAL_LATENCY_OPTIMIZATION_REPORT.md`.

## 11. Known issues that remain

| ID | Issue | Severity | Demo impact / workaround |
|---|---|---|---|
| K1 | Groq free tier, 8,000 tokens per minute | High | Each chat question uses roughly 3–5k tokens. Asking about 2 questions quickly, or opening Entities/Timeline/Summary right after a question, can hit it. Now shown clearly; wait about 60 s. Ask questions about a minute apart and don't open AI tabs between questions. |
| K2 | Retrieval wording sensitivity (Rudul Sah compensation; also the known D.K. Basu "requirements" question, AUD-04) | High for that question | Use the tested wording (section 14). The model can state a wrong negative when the answer passage is missing; it doesn't always refuse. |
| K3 | Refresh token → 401 (no Redis) | Medium | Sign in within 60 minutes of presenting. |
| K4 | Vercel serves the 7 October build | Medium | Present from `http://localhost:5173`. |
| K5 | Public dev-mode backend through the Funnel | Medium (security) | Section 9: your decision. |
| K6 | Entities/Timeline/Summary not re-checked live with spare quota after the fix | Low | Try each tab once before the judges arrive, at least a minute after the last question. |
| K7 | `/chat/conversations/null` 422 in the console | Low | Not visible to users. |
| K8 | Garbled bench metadata (Rudul Sah) | Low | Cosmetic. |
| K9 | Another session's latency work continues after this verification | Process | Re-run section 13's checks after it finishes. |
| K10 | Test account `final.verify.20261026@example.com` (3 conversations) | Housekeeping | Delete after the demo if you want. |

## 12. Manual steps that need you

1. **Sign in with your own account** on `http://localhost:5173` and confirm the dashboard. Try Google sign-in if you will show it.
2. **Open Rudul Sah → Entities, Timeline, Summary** once, a minute after any chat question (K6).
3. **Decide on the Funnel** (K5) and Vercel (K4); I did not change either.
4. If the other session changed retrieval code after this report, run `pytest tests/unit` (command below) and one case-scoped question.
5. Optionally delete the test account afterwards.

## 13. Exact commands to start the demo

PowerShell, from the repository root `C:\Users\punee\Downloads\chronolegal-main\chronolegal-main`:

```powershell
# 0. Make sure nothing old is still listening (8000 = backend, 5173 = frontend)
Get-NetTCPConnection -State Listen -LocalPort 8000,5173 -ErrorAction SilentlyContinue

# 1. Backend (terminal 1). Ready when the log shows "Lexical candidate index warmed up" (about 50 s)
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1

# 2. Frontend (terminal 2). Dev mode talks to http://localhost:8000; must be port 5173 (CORS)
cd frontend
npm run dev -- --strictPort

# 3. Check
curl http://127.0.0.1:8000/health     # {"status":"healthy",...}
# open http://localhost:5173 and sign in
```

Safe re-check commands (never against the live database):

```powershell
cd backend;  $env:DATABASE_URL="postgresql+asyncpg://nouser:nopass@127.0.0.1:1/nodb"; .\.venv\Scripts\python.exe -m pytest tests/unit -q
cd frontend; npx vitest run; npm run type-check; npm run lint
```

## 14. Judge-demo checklist (in order)

1. Start backend, wait for the warm-up line; start frontend. Sign in fresh (K3).
2. **Dashboard** → **Knowledge Base**: 5 judgments, 1,362 indexed passages.
3. **Search**: "compensation for illegal detention" → Rudul Sah first.
4. Open **Rudul Sah v. State of Bihar** → Judgment tab and source. Optionally Summary (Generate) or Entities, then **wait about 60 s** (K1).
5. **Research in Chat** → point out the "CASE-SCOPED RESEARCH Active: Rudul Sah" banner. Ask:
   **"How much did the court order the State of Bihar to pay Rudul Sah?"** (verified: answers "an additional Rs 30,000 in addition to the Rs 5,000 already paid", citing the order passage). Avoid "What compensation did the Supreme Court order…", which retrieves the wrong passages.
6. Wait about 60 s, then follow up: **"Did the court say this compensation barred him from suing the State for damages later?"** (verified correct, quotes the judgment). Show the citation cards and the "View judgment" link.
7. **Exit case research** → global question: **"Which judgments discuss compensation for violation of fundamental rights?"** (cites Rudul Sah and D.K. Basu).
8. **Benchmarks** → run `20261026T130706Z-95ea5f`:
   - Recall@5 63% vs 48%, Recall@10 67% vs 53%, MRR@10 0.811 vs 0.617.
   - Then **Speed and relevance**: BM25 is about 44× faster (5 ms vs 235 ms per question); ChronoLegal spends that time on embedding and reranking to get the higher relevance.
   - Don't start a new run during the presentation (it takes over a minute and loads the CPU).
9. If anything says "The AI model is busy", say it is the free LLM tier's per-minute limit, wait a minute, and retry.

## Addendum: changes made after this verification (reported by the other session, not re-verified here)

After this report was written, the other session (`chronolegal-main-81`) changed case-scoped retrieval. Its own account, in `artifacts/RETRIEVAL_LATENCY_FINAL_REPORT.md`:

- New setting `TOP_K_RERANK_SCOPED=60`: case-scoped questions rerank only the top 60 fused candidates (the 200-passage pool is unchanged).
- Model-load locks added in `reranker.py` and `embedding_service.py`.
- Case-scoped median: 2.8 s → 1.0 s (dataset v2) and 2.4 s → 0.8 s (v1), "quality within noise".
- `tests/unit`: 587 passed, 18 skipped; vitest 175/175.
- In-process check: "How much did the court order the State of Bihar to pay Rudul Sah?" still cites chunk 47 (Rs 30,000). "What compensation … and why?" is still the same miss (K2).

Consequences for this report:
- **The :8000 backend was not restarted after that change**, so it is still running the code verified above.
- The live browser checks in sections 3–5 were **not** repeated against the new code.
- Before the demo, start the backend fresh (section 13). Then re-run the safe unit tests and the two case-scoped questions in section 14, steps 5 and 6, in the browser and confirm the citations.

Update: the other session then restarted :8000 with your approval to load `TOP_K_RERANK_SCOPED=60`; `/health` answered at the time of this note. The running backend now includes that change. The steps above (unit tests plus the two case-scoped questions in the browser) are still the re-check to do before presenting.

Update (≈21:55): general-search latency work (`artifacts/GENERAL_RETRIEVAL_LATENCY_REPORT.md`). With your approval the reranker now runs with int8 weights (`RERANKER_INT8=true`), and :8000 was restarted with it.
- `/benchmarks` now shows run `20261026T161430Z-66f60d`: ChronoLegal 153.5 ms median / 201.0 ms p95 vs BM25 4.5 / 6.3 ms; Recall@5 0.6289, Recall@10 0.6672, MRR@10 0.8028.
- That replaces run `…95ea5f` in section 14, step 8: say "Recall@10 67%, MRR 0.803".
- The Rudul Sah demo question was re-checked live on the int8 server: Rs 30,000 + 5,000, citing chunk 47.
- To restore the fp32 baseline, set `RERANKER_INT8=false` in `backend/.env` and restart.
