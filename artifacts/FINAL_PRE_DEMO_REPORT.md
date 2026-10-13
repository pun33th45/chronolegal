# ChronoLegal — Final Pre-Demo Report

**Date:** 13 October 2026 · **Branch:** `main-sync` @ `f50f19c` plus uncommitted work (nothing committed, pushed or deployed) · **Baseline:** `artifacts/FINAL_PROJECT_AUDIT.md`

**Statuses**

| Status | Meaning |
|---|---|
| FIXED AND VERIFIED | Changed and proven by executed tests or checks. |
| FIXED BUT NOT FULLY VERIFIED | Changed, but part of the behaviour could not be exercised. |
| OPEN | Not changed. |
| BLOCKED | Could not be done safely, or a prerequisite is missing. |

## Verdict

**Not fully ready.**

**Fixed and verified:**
- Judgment deletion is now restricted to the uploader or an admin.
- Upload validation, duplicate refusal and orphan cleanup.
- Provenance labelling and prompt-injection hardening.
- The axios high-severity advisory.
- A restore path for the CSV backups.
- Benchmark traceability.

**Still unresolved before a public evaluation:**
- Session expiry without Redis (AUD-02).
- Unlimited expensive endpoints (AUD-11).
- The public backend still runs in development mode (AUD-32).
- A newly found Groq rate limit that breaks chat when questions are asked quickly (AUD-37).
- The D.K. Basu "requirements" question still fails (AUD-04).
- No verified database backup or restore (BLOCKED).
- Signed-in flows not verified live: no approved test account was available.

---

## 1. Audit findings and final status

| ID | Finding | Status | Evidence / note |
|---|---|---|---|
| AUD-01 | Live backend ran stale code | FIXED BUT NOT FULLY VERIFIED | See section 8. The backend you started at 06:30:55 includes every change except one later edit to `documents.py` (06:32). |
| AUD-02 | Refresh tokens fail without Redis (60-min sessions) | OPEN | Design change (durable denylist or Redis). Mitigation: sign in fresh before the demo. |
| AUD-03 | Any user could delete any judgment | **FIXED AND VERIFIED** | Uploader or admin only; seeded judgments are admin-only; 403 leaves the DB row, chunks and vectors intact. 12 tests in `test_case_delete.py`. |
| AUD-04 | D.K. Basu "requirements" question answered generically | OPEN | Root cause established (section 7). A tested low-risk fix was tried and **reverted**: no benefit, extra UI clutter. |
| AUD-05 | Frontend refresh race | OPEN | Moot while AUD-02 is open. |
| AUD-06 | Orphan vectors after failed ingestion | **FIXED AND VERIFIED** (orphans) / OPEN (restart loss) | Vectors written before a failed DB step are deleted (`test_failed_ingestion_removes_the_vectors_it_wrote`). Uploads in flight during a server restart are still lost. |
| AUD-07 | Upload "Lost connection" leads to a duplicate judgment | **FIXED AND VERIFIED** (server) / OPEN (UI) | Server refuses an identical in-flight upload (409) and any judgment whose text already exists (tests). The UI still stops polling after one failed check. |
| AUD-08 | Chat SSE parser dropped split events | FIXED AND VERIFIED | `frontend/src/lib/sse.ts` (previous session), preserved. |
| AUD-09 | Streamed answers saved invalid `[N]` citations | FIXED AND VERIFIED | `chat.py` fix (previous session), preserved. |
| AUD-10 | Prompt injection and retrieval poisoning | FIXED BUT NOT FULLY VERIFIED | Fenced, labelled `<document>` blocks; untrusted-content rules in the system prompts; fake block markup neutralised; Markdown images blocked; citations labelled. A model's compliance cannot be guaranteed (section 4). |
| AUD-11 | Only auth endpoints rate-limited | OPEN | |
| AUD-12 | Any user can start or cancel benchmark runs | FIXED BUT NOT FULLY VERIFIED | Admin-only **by default in production** (3 tests). The live backend runs in development mode, so it is still open there (AUD-32). |
| AUD-13 | Benchmark runs not traceable | **FIXED AND VERIFIED** | Root cause established (section 6). Per-run code fingerprint added by the benchmark-audit session (94 benchmark tests pass). |
| AUD-14 | Dependency vulnerabilities | axios **FIXED AND VERIFIED**; rest OPEN | `npm audit`: 6 (1 high) → 5 moderate (prismjs via the unused `react-syntax-highlighter`; react-router 6.x needs a major upgrade). Python packages are not scanned (no `pip-audit`). |
| AUD-15 | RAG cache ignores conversation history | OPEN | |
| AUD-16 | Default admin password in `create_admin.py` | OPEN | |
| AUD-17 | Upload hardening | **FIXED AND VERIFIED** | Magic-byte/type check, bounded read, empty files refused, `.doc` refused (python-docx cannot read it). Task-status memory is still unpruned (OPEN). |
| AUD-18 | Backups unrestorable | FIXED BUT NOT FULLY VERIFIED / **BLOCKED** | New CSV-snapshot restore path; dry-run verified. A real restore and a fresh archive are BLOCKED (section 5). |
| AUD-19 | Shared knowledge base (privacy) | OPEN (design) | Uploads are now labelled as unverified user copies everywhere they are cited. |
| AUD-20 | `/search` vs chat retrieval differ; most search filters ignored | OPEN | |
| AUD-21 | Frontend error-state gaps | OPEN | |
| AUD-22 | Tokens in localStorage, no CSP, logout leaves cache | OPEN | |
| AUD-24 | Spurious `GET /chat/conversations/null` | OPEN (low) | |
| AUD-25 | WebSocket chat `UnboundLocalError` (unused by the UI) | OPEN | |
| AUD-26 / 27 | Repo-root legacy tests (5 failing) | OPEN | |
| AUD-28 | `/health` checks nothing | OPEN | |
| AUD-29 | Benchmark artefacts not ignored; absolute paths in run configs | OPEN | |
| AUD-30 | Benchmark conclusion wording | Not re-checked | Benchmark UI files belonged to the concurrent benchmark-audit session; see `artifacts/BENCHMARK_AUDIT.md`. |
| AUD-31, 33–36 | Accessibility, copy, RRF claim, dead code | OPEN | |
| AUD-32 | Public backend in development mode | OPEN (decision needed) | Exact steps in section 4. Public deployment settings were not changed, as instructed. |
| **AUD-37 (new)** | **Groq free tier: 8,000 tokens/minute** | **OPEN — High for the demo** | Section 7: the 5th question in a quick sequence failed with HTTP 429, and the user sees a generic error. |

---

## 2. Files changed in this task

Preserved and unchanged: the previous session's `chat.py` streamed-citation fix and `frontend/src/lib/sse.ts`. Every other pre-existing modification is also preserved.

| File | Change | Why |
|---|---|---|
| `backend/app/api/v1/endpoints/cases.py` | `_can_delete`: uploader or admin only (seeded = admin-only), using the shared `uploader_id` | AUD-03 |
| `backend/app/services/legal/provenance.py` (new) | Provenance from the case id (`user_upload`/`corpus`); fenced `document_block`; markup neutralising; `UNTRUSTED_CONTENT_RULES` | AUD-10, AUD-19 |
| `backend/app/services/ai/rag_pipeline.py` | `run`/`stream`/`compare` contexts use `document_block`; citations carry `source_type`. A list-continuation experiment was added, measured and **fully removed** (section 7). | AUD-10 |
| `backend/app/services/ai/prompt_templates.py` | QA and compare system prompts append the untrusted-content rules | AUD-10 |
| `backend/app/schemas/chat.py` | `Citation.source_type` (optional) | AUD-10 |
| `backend/app/api/v1/endpoints/documents.py` | Allowed types PDF/DOCX/TXT; magic-byte check; NUL check for text; bounded read; empty refused; 409 for an identical in-flight upload | AUD-07, AUD-17 |
| `backend/app/services/ai/document_processor.py` | Upload SHA-256 registry; duplicate-text refusal (`md5(full_text)`, no migration) before expensive work; provenance in `extra_metadata`; delete vectors if the DB step fails | AUD-06, AUD-07 |
| `backend/app/core/config.py` | `_production_defaults`: `BENCHMARK_RUNS_ADMIN_ONLY=True` in production unless explicitly set | AUD-12 |
| `backend/tests/unit/test_case_delete.py` | 3 tests that asserted "anyone can delete" replaced by policy tests (another user → 403 with nothing deleted; seeded = admin-only; admin can delete; exact uploader match; list flags) | AUD-03 |
| `backend/tests/unit/test_upload_safety.py` (new, 19 tests) | Malformed/unsupported/empty/oversized uploads, in-flight duplicate, existing-text duplicate, failed-ingestion cleanup, another user's task, provenance, injection fencing | P1 |
| `backend/tests/unit/test_config.py` (+3 tests) | Production benchmark default; explicit override; development default | AUD-12 |
| `backend/tests/unit/test_case_compare.py` | Expected prompt text updated to the fenced format (assertion intent unchanged) | AUD-10 |
| `backend/tests/unit/test_restore_csv_snapshot.py` (new, 11 tests) | Snapshot validation and target refusals | AUD-18 |
| `scripts/backup/restore_csv_snapshot.py` (new) | Restore or verify CSV snapshots (alembic schema + native `COPY`); refuses production, non-empty or app targets | AUD-18 |
| `docs/backup-restore.md` (new) | Both recovery paths, verification steps, limits | AUD-18 |
| `frontend/src/lib/markdown.tsx` (new) + `markdown.test.tsx` (5 tests) | Safe Markdown: no images, links get `_blank` and `noopener noreferrer nofollow` | AUD-10 |
| `frontend/src/pages/ChatPage.tsx`, `ComparePage.tsx`, `CaseViewerPage.tsx` | Use `SAFE_MARKDOWN` | AUD-10 |
| `frontend/src/components/chat/CitationCard.tsx`, `src/types/index.ts` | Label "Uploaded copy · not verified as an official report" | AUD-10, AUD-19 |
| `frontend/package.json`, `package-lock.json` | `axios` 1.18.1 → **1.20.0** (in-range minor; released 2026-08-26) | AUD-14 |
| `frontend/dist/` (git-ignored) | Rebuilt with `VITE_API_URL=http://localhost:8000`; the dummy audit build is gone | P6 |
| `artifacts/FINAL_PRE_DEMO_REPORT.md` (new) | This report | — |

**Not changed:**
- `.env` and any production data or schema.
- The benchmark runner and benchmark UI. Those belonged to a concurrent session, which added the run code-fingerprint and `artifacts/BENCHMARK_AUDIT.md`.
- The `artifacts/*.docx` files.

---

## 3. Tests and checks executed

All Python commands used `DATABASE_URL=…@db.invalid…` (and `REDIS_URL=…redis.invalid…`). Fixtures were inspected first; `pytest tests` was never run.

| Check | Command (cwd) | Result |
|---|---|---|
| Backend unit (final, clean run) | `python -m pytest tests/unit -q` (backend) | **502 passed**, 18 skipped (bash-only scripts), 0 failed |
| API/integration guard | `python -m pytest tests/api tests/integration -q` (backend) | 33 skipped by `_db_guard`; no database reached |
| Focused | `pytest tests/unit/test_case_delete.py` · `test_upload_safety.py` · `test_config.py` · `test_case_compare.py` · `test_restore_csv_snapshot.py` | 12 · 19 · 12 · 12 · 11 passed |
| Benchmark tests | `pytest tests/unit/test_benchmark_audit.py test_benchmark_api.py test_retrieval_benchmark.py test_benchmark_start_errors.py` | 94 passed |
| Syntax and static errors | `compileall -q app benchmarks ../scripts/backup` and `flake8 --select=E9,F63,F7,F82,F401,F811,F841 app benchmarks …restore_csv_snapshot.py` | PASS |
| Frontend type-check | `npm run type-check` | PASS |
| Frontend lint | `npm run lint` (max-warnings 0) | PASS |
| Frontend tests | `npx vitest run` | **17 files, 108 passed** |
| Production build | `VITE_API_URL=http://localhost:8000 npm run build` | PASS |
| npm audit | `npm audit --omit=dev` | 5 moderate, **0 high** (was 1 high, 5 moderate) |
| Production-guard dry run | `Settings(APP_ENV="production")` against the current `.env` (names only printed) | Blocked: `REDIS_PASSWORD` is the example default |
| Backup dry run | `restore_csv_snapshot.py backups/<both> --dry-run` | Both snapshots valid; 3 unsafe targets refused |
| RAG regression | `rag_regression.py` (isolated 238-passage store copy, real Groq LLM) | Section 7 |
| Health | `curl http://127.0.0.1:8000/health`; `curl http://localhost:5173/` | 200 / 200 |

---

## 4. Security fixes and remaining limitations

**Fixed:**
- **Deletion:** destructive authorization is restricted (AUD-03).
- **Upload validation:**
  - the bytes must match the declared type;
  - binary content disguised as text is refused;
  - empty and oversized files are refused (oversized without reading the whole body);
  - legacy `.doc` is refused.
- **Duplicates:** identical concurrent uploads and already-stored judgments are refused.
- **Failed ingestion:** no orphan vectors are left behind.
- **Provenance:** every passage given to the LLM is fenced and labelled as data. Uploaded copies are declared unverified, in the prompt and in the UI.
- **Rendered output:** answers can no longer load images, which closes the exfiltration channel; links are hardened.
- **Benchmark runs:** admin-only by default in production.
- **axios:** the high-severity advisory is resolved.

**Remaining limitations:**
- **Prompt injection is not solved.** An uploaded document can still contain false "law" that the model may quote as content; fencing and rules reduce but do not eliminate instruction-following.
- **Shared knowledge base:** any signed-in user's upload is visible to and retrievable by every user (by design). Uploads have no moderation or quarantine.
- **Duplicate detection:** it uses an exact text hash, so a re-scanned or reformatted copy of the same judgment is not detected. The check scans `md5(full_text)` across all cases (fine at today's scale; add an indexed column later).
- **Not changed:**
  - refresh/session design (AUD-02);
  - rate limits (AUD-11);
  - tokens in localStorage and CSP (AUD-22);
  - default admin password script (AUD-16);
  - WebSocket endpoint (AUD-25).
- **Public development mode (AUD-32):** the public backend still runs `APP_ENV=development`, with API docs exposed and benchmark runs open to all users. To switch it, which needs your decision:
  1. Set `REDIS_PASSWORD` in `backend/.env` to any non-example random value. Redis is not used, but the guard checks it.
  2. Set `APP_ENV=production`.
  3. Consider removing the localhost entries from `CORS_ORIGINS`.
  4. Restart the backend and check the startup log for "Production startup blocked".
  5. Note that in production mode `/api/docs` is off, and logs also go to `C:\var\log\chronolegal`.

---

## 5. Backup and restore verification

| Step | Result |
|---|---|
| Target database confirmed | Production is Supabase PostgreSQL (from the backend configuration; credentials not displayed). |
| Backup destination | `backups/` (git-ignored). Existing: `pre_backfill_20261011T175018Z`, `pre_metadata_20261011T183713Z` (CSV + Chroma copies). |
| Tooling | **`pg_dump`, `pg_restore`, `psql`, `postgres` and Docker are not installed.** |
| Fresh PostgreSQL archive | **BLOCKED.** No client tools; `CHRONOLEGAL_BACKUP_DATABASE_URL` was not supplied. |
| Restore into a disposable database | **BLOCKED.** No local PostgreSQL server or container is available. |
| Compatible recovery path for CSV snapshots | **Implemented**: `scripts/backup/restore_csv_snapshot.py` plus `docs/backup-restore.md`. |
| Snapshot verification (dry run) | PASS for both: revision `0003` = repository head; every CSV header ⊂ current model columns; row counts = manifest. pre_backfill: 1 user, 1 case, 186 chunks, 1 conversation, 2 messages, 13 search logs. pre_metadata: 1 user, 2 cases, 238 chunks, 13 search logs. |
| Refusals | Supabase host, pooler port 6543 and a missing target URL are refused (11 unit tests also cover the app's own URL, a missing database name, non-PostgreSQL schemes, row-count/column/revision mismatches and missing tables). |

**Conclusion:**
- The existing snapshots are complete and loadable in principle.
- They are **too old to recover current data**: today there are 4 judgments and 1,311 passages.
- **No backup or restore has been verified end to end.**

**To unblock:**
1. Install the PostgreSQL 15+ client tools.
2. Export the session-pooler URL into `CHRONOLEGAL_BACKUP_DATABASE_URL`.
3. Run `scripts/backup/backup_supabase.sh`.
4. Verify the archive with `pg_restore --list`, then restore it into a local throwaway database (`docs/backup-restore.md`).

---

## 6. Benchmark reproducibility

**Why identical-looking runs differed:** runs `20261012T121435Z-f24178` (Recall@10 0.445) and `20261012T153757Z-c348bb` (0.643) recorded:
- the same git commit (`f50f19c`, dirty);
- the same dataset fingerprint;
- the same corpus fingerprint (1,206 passages);
- the same settings;
- query rewrite off (so no LLM non-determinism).

The only recorded difference was the working-tree file counts: 6 → 7 modified tracked files and 12 → 14 untracked. Between the runs, `rag_pipeline.py` was changed and `lexical_index.py` added (the BM25 candidate pool).

**Cause:** an unrecorded working-tree code change. Not corpus drift, not rewriting, and not a calculation bug: every per-question metric and aggregate was independently recomputed in all 21 run folders, and they match.

**Fix (verified):** `benchmarks/retrieval/runner.py` now records, per run:
- dataset name, version and SHA-256;
- corpus fingerprint and passage count;
- all retrieval settings, including `HYBRID_BM25_CANDIDATES`;
- the embedding and reranker models;
- the rewrite mode (and the replay id, in the run request);
- the cutoffs;
- git commit and dirty state;
- **a SHA-256 per retrieval source file, with `code_matches_disk` / `modified_after_process_start`**, so a server running code older than disk is flagged.

Completion status and errors are in each run's `status.json`. The 94 benchmark tests pass. This work was done by the concurrent benchmark-audit session; see `artifacts/BENCHMARK_AUDIT.md`.

**Summaries:** each run is summarised only from its own aggregate. The app lists only single-experiment folders (`runs/*` and `*/exp_*`). The mixed top-level summary folder is **not** listed as a run (verified: 14 runs listed, the summary folder absent).

**Original runs:** kept unchanged as historical evidence. Pre-fingerprint runs remain unattributable to exact code.

---

## 7. D.K. Basu retrieval regression

**Trace** (question *"What requirements did the Supreme Court lay down in D.K. Basu for arrest and detention?"*, isolated 238-passage store):
- The 11 requirements are in chunks 116–126.
- **None** reached the candidate pool, with or without rewriting:
  - best dense ranks #29 and #59; best BM25 ranks #16 and #19;
  - the pool is dense top-12 plus BM25 top-12.
- **Even when given directly to the cross-encoder they score 0.000–0.026**, below generic passages (chunks 0, 57, 31: up to 0.89) and far below the 0.6 answer threshold.
- **Root causes:**
  - the question's vocabulary appears only in the introduction to the list;
  - the general-domain reranker (`ms-marco-MiniLM`) does not recognise individual list items as the answer.

**Attempted fix:** append the rest of an enumerated list when a selected passage introduces it ("list continuation", using the existing `extract_directions`). 5 unit tests passed. With the real LLM:
- it never fired for the D.K. Basu question (the list introduction was not selected);
- it fired for Arnesh Kumar, adding 8 citation cards the answer did not use.

**Reverted completely.** Changing the reranker or the threshold is not low-risk and was not done.

**Final-code results** (real Groq LLM, isolated store; database and Redis unreachable):

| Question | Answered | Latency | Requirement chunks in context | Citations in range / mapped to stored text |
|---|---|---|---|---|
| D.K. Basu "requirements" | Threshold passed, but the model replied "insufficient evidence" | 4.6 s | none | yes / yes |
| D.K. Basu "what safeguards must police follow" | Yes, partial (2 of 8 requirement themes) | 3.4 s | chunk 120 | yes / yes |
| Arnesh Kumar §41 | Yes | 2.7 s | — | yes / yes |
| D.K. Basu compensation | Yes (quote verified in chunk 182 earlier) | 2.4 s | — | yes / yes |
| Arnesh scoped "principle" | Yes | 10.2 s* | — | yes / yes |
| Kesavananda (out of corpus) | Refused correctly | 3.9 s* | — | yes / yes |

\* From the preceding run with identical retrieval code (the list expansion did not fire for these). The final run's 5th call failed with **HTTP 429 (Groq 8,000 tokens per minute)** (AUD-37).

**Status: OPEN.** For the demo, use the compensation or Arnesh questions, not the D.K. Basu "requirements" wording.

---

## 8. Are the local services running the intended code?

| Service | Process | Started | Code |
|---|---|---|---|
| Backend :8000 | PID 24952, `.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1` (started by you, together with Vite) | 13 Oct 06:30:55 | Includes every backend change in this report **except** the final `documents.py` edit (06:32:10), which relaxed the `.txt` check from strict UTF-8 to "no NUL bytes". **Restart to load it**; until then, non-UTF-8 `.txt` uploads are refused. |
| Frontend :5173 | PID 2940, `vite --strictPort` (dev server, serves current source) | 13 Oct 06:30:56 | Current source, including the axios update (on its next dependency re-optimisation). |
| Public | Tailscale Funnel `https://puneeth.tailf0ac95.ts.net` → 127.0.0.1:8000 | — | Same backend; **development mode** (AUD-32). |

**Health:** `GET /health` 200 (`environment: development`); `GET http://localhost:5173/` 200.

**What I started:** a backend start was attempted at 06:35 while yours was still loading. It could not bind the port and exited by itself, leaving no process. On the way it re-confirmed "Alembic migrations applied" with no new revision. No production writes were made in this task: all tests used unroutable database URLs, and all RAG runs used isolated store copies.

**Signed-in flows:** BLOCKED. No existing approved test account was provided, and creating one would write to production.

---

## 9. Remaining blockers (priority order)

1. **AUD-37 Groq rate limit (8k tokens per minute).** Space demo questions about 30–60 s apart, or upgrade the Groq tier.
2. **AUD-02 sessions end after 60 minutes.** Sign in fresh just before presenting.
3. **AUD-04 D.K. Basu requirements question.** Avoid it, or present it as a known limitation.
4. **No verified backup.** Install the PostgreSQL client tools and take and verify an archive (section 5).
5. **AUD-32 public backend in development mode.** Decide the access policy and apply section 4's steps.
6. **Signed-in flows not verified live.** Provide or approve a test account, and walk through section 10 once.
7. **Restart the backend once** so the final `documents.py` is loaded (optional for the demo).
8. **AUD-11 / AUD-22 / AUD-16 / AUD-05:** rate limits, token storage, default admin password, refresh race.

---

## 10. Demonstration checklist

1. Make sure both services are up: `http://127.0.0.1:8000/health` is healthy and `http://localhost:5173` loads.
2. Sign in **fresh** (AUD-02).
3. **Browse Library:** open one judgment.
4. **Legal AI Chat:** *"What did the court say about compensation for custodial death in D.K. Basu?"*
   - Show the inline `[n]` citation and the "Uploaded copy · not verified" label.
   - Open the cited passage.
5. **Wait about 30 s** (AUD-37). Then ask *"What must a police officer do before arresting a person for an offence punishable with up to seven years under Section 41 CrPC, according to Arnesh Kumar?"*
6. **Ask an out-of-corpus question**, e.g. Kesavananda Bharati, to show the honest refusal.
7. **Compare Cases:** Arnesh Kumar vs D.K. Basu.
8. **Analytics:** KPIs and the provision-overlap graph.
9. **Benchmarks:**
   - Show the latest run's side-by-side table.
   - Note that "answer correctness" is not part of this retrieval benchmark (see `BENCHMARK_AUDIT.md` for its separate answer-quality experiment).
   - Open Presentation mode and download the report.
10. **Refresh the page** to show the app recovers.

**Avoid during the demo:**
- The D.K. Basu "requirements" wording.
- Rapid back-to-back questions.
- Live uploads, unless rehearsed.
- Deleting judgments.
