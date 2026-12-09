# ChronoLegal — handoff context for the next Claude session (4 Dec 2026)

Read this first, then the documents it names.
This file is uncommitted. Do not commit it unless the user asks.

## 1. Standing rules from the user (all still in force)

- **Production:**
  - Never access or modify the production database, which is Neon via `DATABASE_URL` in `backend/.env`.
  - A one-time, read-only production audit was approved and is finished. That approval does not carry over.
- **Credentials:**
  - Never modify `.env` files or credentials.
  - Never print the contents of `backend/.env` or `backend/.env.neon`.
  - Never expose secrets or personal information in logs, reports or external requests.
- **Data and infrastructure:**
  - No database migrations without presenting them for approval first.
  - Do not delete existing user data. Do not configure Redis or create paid infrastructure.
- **Git:**
  - Never commit, push, merge, rebase or reset without the user's approval.
  - Never use `git add .`. Stage files individually.
- **Demo:**
  - Preserve all currently working demo features.
  - Never demonstrate with confidential documents.
- **Benchmarks and integrity:**
  - Do not modify gold labels, benchmark source data or the production Chroma index.
  - The held-out temporal set is spent: do not tune anything on it.
  - Do not fabricate results, validation, references or endorsements.
  - Do not claim production readiness without tests and documented risks.
- **Process:**
  - Ask for approval before changing the verification algorithm.
  - Save Groq quota: use stubs or replays, and disclose any live LLM use.
- **Coordination:** the repository owner works in another session at the same time, mostly on frontend and docs commits. Do not touch their frontend working-tree changes.

## 2. What is done

| Phase | Status | Where to read |
|---|---|---|
| Supabase → Neon migration, QA, demo sprint, IEEE docs | done | `docs/demo-sprint/`, `docs/project-stage-1/` |
| Phase 1: privacy isolation (users only see judgments they may read) | done | `docs/security/PHASE_1_PRIVACY_AUDIT.md` |
| Phase 1B: legacy chat history audit + read-time filter (hides old answers citing unreadable or deleted judgments; no migration) | done | `docs/security/LEGACY_CHAT_HISTORY_AUDIT.md` (§9 production results, §11 implementation) |
| Phase 2: legal answer accuracy (attribution, compensation, verification) | done, **uncommitted** | `docs/research/PHASE_2_ACCURACY.md` |

**Phase 2 test status:**
- Unit + API: 1023 passed, 34 skipped.
- Integration: 23 passed, 1 skipped.
- New tests: `backend/tests/unit/test_answer_accuracy.py`, 33 tests.

## 3. Uncommitted files (Phase 1B and Phase 2), waiting for commit approval

**Modified:**
- `backend/app/api/v1/endpoints/chat.py`
- `backend/app/api/websocket.py`
- `backend/app/schemas/conversation.py`
- `backend/app/services/legal/access.py`
- `backend/app/services/ai/prompt_templates.py`
- `backend/app/services/ai/rag_pipeline.py`
- `backend/app/services/verification/verifier.py`
- `backend/pytest.ini`
- `backend/tests/unit/conftest.py`
- `backend/tests/unit/test_retrieval_latency.py`

**New:**
- `backend/app/services/ai/monetary.py`
- `backend/app/services/ai/question_frames.py`
- `backend/app/services/verification/attribution.py`
- `backend/tests/unit/test_answer_accuracy.py`
- `backend/tests/unit/test_legacy_chat_privacy.py`
- `backend/tests/integration/test_legacy_chat_privacy_sql.py`
- `docs/security/`
- `docs/research/PHASE_2_ACCURACY.md`

Phase 1B and Phase 2 should be separate commits. Ask the user before committing.

## 4. Open items

1. **Commit approval** for Phase 1B and Phase 2, as listed above.
2. **Optional live LLM check** of the Phase 2 prompt changes: about 5 questions on Groq, only if the user agrees.
3. **Google sign-in on localhost (user action).** Add `http://127.0.0.1:8765/api/v1/auth/google/callback` as an authorised redirect URI in Google Cloud Console.
4. **Frontend improvements:** parked until the user names which page to improve.
5. **Phase 2 limitations to consider next** (details in PHASE_2_ACCURACY.md §7):
   - the relevance gate is weak (an out-of-corpus question scored 0.94);
   - follow-up questions can drift from the judgment under discussion;
   - attribution claims usually end up PARTIAL rather than SUPPORTED;
   - unsupported-claim recall is 0.769 on the 39-claim set;
   - gold labels are AI-drafted and need human review.

## 5. Local environment (everything runs locally)

Scratch folder, abbreviated `$S` below:
`C:/Users/punee/AppData/Local/Temp/claude/3429263c89f66727/85b96809-dc98-4adb-b4f6-2ef01c67f9f0/scratchpad/qa`

It is a temp folder and could be cleaned up. If it disappears, the local QA database and Chroma copy must be rebuilt.

**Contents:**
- `env.sh`: points the backend at the local database, Chroma copy and uploads. It exports the local DB URL, `CHROMA_PERSIST_DIRECTORY`, `UPLOAD_DIR`, `CORS_ORIGINS`, `FRONTEND_URL` and similar. Source it with `. "$S/env.sh"`.
- Local PostgreSQL 16 (pgserver) on `127.0.0.1:55432`: user `qa`, databases `chronolegal_qa` and `chronolegal_test`, data in `$S/pgdata`. Start it with:
  `$S/pgvenv/Lib/site-packages/pgserver/pginstall/bin/pg_ctl.exe -D $S/pgdata -o "-p 55432 -c listen_addresses=127.0.0.1" -l $S/pg.log -w start`
- `iso/chroma`: an isolated copy of the Chroma index. `iso/uploads`: the uploaded files.
- Phase 2 tooling:
  - `p2_replay.py`, `p2_compare.py`, `p2_bench.py`, `p2_context_probe.py`, `p2_mutant.py`, `tree_id.sh`;
  - results in `p2_eval/` (`baseline/`, `final/`, `retrieval_final_*`).

**Run the app:**
- Backend, from `backend/`:
  ```
  . "$S/env.sh"
  PUBLIC_UPLOADER_IDS="d3342a2c-a3b4-42c1-92e0-f5c90352da8e,c27d8f9d-bde1-464a-a187-26d10e837385" \
  GOOGLE_REDIRECT_URI="http://127.0.0.1:8765/api/v1/auth/google/callback" \
  FRONTEND_URL="http://127.0.0.1:4173" \
  .venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
  ```
  `PUBLIC_UPLOADER_IDS` lists the two demo uploaders whose judgments are public.
- Frontend, from `frontend/`:
  `VITE_API_URL=http://127.0.0.1:8765 npx vite --port 4173 --strictPort --host 127.0.0.1`

**Run the tests, from `backend/`:**
- Unit + API: `.venv/Scripts/python -m pytest tests/unit tests/api -q`. Run this **without** sourcing `env.sh`: its `http://` `FRONTEND_URL` makes 2 production-config tests fail.
- Integration:
  ```
  CHRONOLEGAL_TEST_DATABASE=1 \
  TEST_DATABASE_URL="postgresql+asyncpg://qa@127.0.0.1:55432/chronolegal_test" \
  DATABASE_SSL="" \
  .venv/Scripts/python -m pytest tests/integration -q
  ```

**Shell gotchas (Windows, Git Bash):**
- Write Python scripts to files with the Write tool. Never pipe a heredoc into `python -`; it hangs the shell.
- Set `PYTHONPATH="$PWD"` from `backend/` when running scratch scripts.

## 6. Key technical facts

- **Stack:** FastAPI with async SQLAlchemy; React with Vite.
- **Models:**
  - embeddings: LegalBERT;
  - retrieval: hybrid dense + BM25, fused with RRF;
  - reranker: `cross-encoder/ms-marco-MiniLM-L-6-v2` (int8);
  - NLI verifier: `cross-encoder/nli-deberta-v3-small`;
  - LLM: Groq `openai/gpt-oss-20b`.
- **Answer pipeline:** `backend/app/services/ai/rag_pipeline.py`, entry points `run()` and `stream()`.
- **Verifier:** `backend/app/services/verification/verifier.py`.
- **Judgment access:** `backend/app/services/legal/access.py`, including `visible_history` for legacy chats.
- **Deadline:** the IEEE award (college nomination) is due 15 Dec 2026. Priority is the demo first.
