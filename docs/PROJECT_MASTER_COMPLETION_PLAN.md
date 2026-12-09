# ChronoLegal: master completion plan

Baseline taken 5 Dec 2026 on branch `ui-revamp`, HEAD `62bec11`. Status words:
- **Done**: implemented and covered by passing tests;
- **Partial**: works, but a stated requirement is missing;
- **Broken**: fails today;
- **Untested**: exists, but no test or reproducible check;
- **Missing**: not implemented.

Severity: critical, high, medium or low. Effort:
- **S**: under 2 hours;
- **M**: under 1 day;
- **L**: more than 1 day.

Release levels are kept apart. Each needs the one before it:
- **Feature complete**
- **Locally verified**
- **Deployment verified**
- **Production ready**

## 0. Baseline: already done (not repeated below)

| Area | Evidence |
|---|---|
| Authentication on every route | Static scan of all 73 HTTP routes. Every data route requires `get_current_user`. Benchmarks, admin routes and `index-info` require `get_current_admin`. Auth routes are public by design. The websocket verifies its token. |
| Per-user privacy of uploads, search, chat, analytics and caches (Phase 1) | `docs/security/PHASE_1_PRIVACY_AUDIT.md`; 37 unit + 6 PostgreSQL tests |
| Legacy chat citations follow current visibility (Phase 1B) | `62bec11`; 15 unit + 1 PostgreSQL test |
| Case and order attribution; negative claims; payment retrieval (Phase 2/2b) | `a8d5b3e`, `f73095e`; 90 tests; `docs/research/` |
| Upload validation | MIME allow-list, 50 MB cap read with a bound, magic-byte check, stored name built from the server id (no user path) |
| Error handling | The global handler returns "Internal server error" and logs the traceback. Validation errors are sanitised. |
| Refresh-token rotation and denylist | Fails closed when Redis is unavailable (by design) |
| Hybrid retrieval: LegalBERT + BM25 + RRF + cross-encoder; claim verification; temporal graph | Unit tests; `EVALUATION_REPORT.md`; `docs/demo-sprint/RESEARCH_EVIDENCE.md` |
| Database integrity | FKs with `CASCADE` (chunks → cases; conversations → users; messages → conversations); `SET NULL` for logs and feedback; unique email, username and Google subject; 3 Alembic migrations |
| Backup and restore procedure | `docs/backup-restore.md`; backup/restore integration test (runs in CI, which has `pg_dump`) |

Test totals (5 Dec):
- backend unit + API: 1,080 passed, 34 skipped;
- integration: 23 passed, 1 skipped;
- frontend: 233 passed (4 Dec).

## A. Security and privacy

**A1. Password change does not end other sessions**
- Status: **Done locally (5 Dec), uncommitted, awaiting review.** **Severity: high.**
- Problem: `/auth/change-password` only updates the hash. Access tokens (60 min) and refresh tokens (30 days) issued before the change stay valid, so a stolen token survives a password reset.
- Solution: tokens carry a *credential stamp*, an HMAC of the user's password hash. Every authenticated request and every refresh compares the stamp with the stored user, so a new password invalidates all earlier tokens. This needs no migration. The current session gets fresh tokens in the change-password response, and the Settings page stores them.
- Acceptance criteria:
  - after a change, old access and refresh tokens get 401;
  - the session that made the change keeps working;
  - Google sign-in is unaffected;
  - tokens issued before this release are rejected once, so users sign in again once;
  - an open chat websocket is re-checked before each question (added after review);
  - the change is committed and the user cache entry dropped before the new tokens are returned (added after review: otherwise a concurrent request could re-cache the old stamp for up to 60 s).
- Tests: unit tests for the stamp on access, refresh and the websocket; an API test of the full change-password flow. Dependencies: none. Effort: S.

**A2. Rate limits are global behind a proxy**
- Status: **Done locally (5 Dec, revised after review), uncommitted.** Not verified on a deployed stack. **Severity: high.**
- Problem: `slowapi` keys on the remote address. Behind nginx or Render that is the proxy, so every client shares one bucket. Five registrations a minute *in total* would block everyone.
- Solution:
  - `TRUSTED_PROXY_HOPS` (default 0): the client address is the entry that many places from the right of `X-Forwarded-For`, the one the trusted proxy appended; entries further left are client-supplied and ignored (`middleware/rate_limit.py`, `client_ip`);
  - `docker-compose.deploy.yml` and `render.yaml` set 1; the Render value must be checked after the first deploy;
  - the first version used uvicorn's `--forwarded-allow-ips "*"`. Review found that it takes the **leftmost** (client-controlled) entry, so a client could pick its own rate-limit key. It was removed; the docs say not to use it.
- Acceptance criteria: two client IPs get separate limits; a forged `X-Forwarded-For` prefix does not change the key. Tests: `test_rate_limits.py` (unit tests of `client_ip` and an end-to-end 429 with rotating forged headers). Effort: S.

**A3. No limits on expensive endpoints**
- Status: **Done locally (5 Dec), uncommitted.** **Severity: high.**
- Problem: chat, stream, summary, compare, timeline, temporal extract/query, NER, verify and upload have no limit. One account can use up the shared LLM quota (8k tokens/min on the free plan) or the CPU.
- Solution: per-user limits (key = user id from the token, falling back to IP), configurable in settings:
  - 20/min for LLM routes;
  - 10/hour for uploads;
  - 30/min for verify.
- Acceptance criteria: the 21st chat request in a minute gets 429 with the standard body; other users are unaffected. Tests: unit test per route group. Dependencies: A2. Effort: S.

**A4. Websocket does not check the user is active**
- Status: **Done locally (5 Dec), uncommitted.** Severity: low.
- Problem: a deactivated user with a valid access token can still chat over `/ws/chat`. The token is passed in the query string; the frontend uses HTTP streaming instead.
- Solution: load the user and reject inactive users or a credential-stamp mismatch (code 4001).
- Acceptance criteria: an inactive user's connection is closed with 4001. Tests: unit test. Dependencies: A1. Effort: S.

**A5. Refresh needs Redis, and production has none**
- Status: Broken in deployment. **Severity: high.**
- Problem: the denylist fails closed, so every refresh fails and users are signed out hourly.
- Solution (**your decision**):
  - (a) a managed Redis free tier (Upstash, or Render Key Value), with `REDIS_URL` set; or
  - (b) a PostgreSQL denylist table, which needs a migration and approval.

  Recommendation: (a). No code change is needed.
- Acceptance criteria: a refresh succeeds after 61 minutes on the deployed stack. Tests: the deployment smoke test. Effort: S, plus your action.

**A6. Supabase password exposed once in a transcript**
- Status: Open. Severity: medium.
- Solution: rotate it in the Supabase dashboard, or delete the project after the Neon migration. **Your action.** Effort: S.

**A7. No independent security review**
- Status: Missing. Severity: medium.
- Solution: an external reviewer works through `docs/security/*`. Required for "production ready", not for "deployment verified".

## B. AI and legal accuracy

| ID | Item | Status | Sev. | Solution and acceptance | Effort |
|---|---|---|---|---|---|
| B1 | F3: correct "not ordered" sentences removed by the NLI model | Known limitation | medium | Amount-aware negative support using `orders.py` labels. Acceptance: new (not live-run) examples pass; the gold set does not regress. | M |
| B2 | F4: allegation qualifier lost; added purpose not caught | Known limitation | medium | Hedge preservation: a claim that states as fact something the passage frames as an allegation, claim or prayer is at most PARTIAL. | M |
| B3 | Relevance gate passes some out-of-corpus questions (Navtej, 0.94) | Partial | medium | Needs a new, separately held development set of out-of-corpus questions. The spent held-out set is not used. | M |
| B4 | Follow-up questions drift from the judgment under discussion | Partial | medium | Anchor the rewrite to the cited judgment of the previous answer; test with multi-turn fixtures. | M |
| B5 | Temporal extraction does not generalise (held-out F1 0.31) | Known limitation | high (for claims) | Learned or hybrid extraction; needs new held-out judgments. Not before the IEEE deadline. | L |
| B6 | Gold labels AI-drafted, 0 of 166 human-reviewed | Open | high (Track B) | Author review per `REVIEW_WORKFLOW.md`; report as "author-reviewed, not independent". **Your action.** | M |
| B7 | Ablation C4/C5 numbers are pre-fix (table-claim change) | Untested | medium | Re-run `run_research_eval.py ablation`: about 90 LLM calls, **needs approval**. | S + quota |
| B8 | Search page uses dense + rerank; chat uses hybrid (BM25 + RRF) | Partial, intentional and documented (`docs/deployment.md`) | low | Either add BM25 to Search or keep the selector hidden. Keep it documented. | M |
| B9 | New verification fields (`unsupported_reason`, `claim_type`, `order_attribution`) not shown in the UI | Partial | low | Show the reason in the evidence panel. Frontend; coordinate with the owner. | S |

## C. Backend completeness

| ID | Item | Status | Sev. | Solution | Effort |
|---|---|---|---|---|---|
| C1 | `GET /chat/conversations/{id}` drops citation `rank`, `source_type` and `selected_for` (TODO_BACKEND B12) | Partial; the UI works around it | medium | Add the fields to `conversation.Citation`. | S |
| C2 | `GET /temporal/{case}/graph` builds and stores the graph as a side effect (B1) | Partial | medium | `?create=false` returns 404 when not built. | S |
| C3 | Positional event ids change on re-extraction (B2) | Partial | low | Content-derived ids. | M |
| C4 | Verification markers written into `message.content` (B4); no explicit `answer_kind` (B3) | Partial | low | Store clean text and `answer_kind`; the UI already copes. | M |
| C5 | Judge names in filter and analytics SQL not normalised (A2/B10) | Partial | low | Normalise in post-processing. | S |
| C6 | Deleting a case | Chunks, vectors and permissions are tested (`test_case_delete.py`, 12 tests). Removal of the stored original file is implemented but **untested**; the BM25 refresh after delete is **unverified**. | medium | Add tests: after delete, no original file and no BM25 hit. | S |

## D. Frontend completeness

| ID | Item | Status | Sev. | Solution | Effort |
|---|---|---|---|---|---|
| D1 | Review items C4–C6, T5b, T8, T10–T12, N1–N4 (`REVIEW_FINDINGS.md`) | Open, minor | low | The owner's branch; follow `REVIEW_FINDINGS.md`. | M |
| D2 | Browser journeys (login, upload, library, chat, citation, case, compare, timeline, analytics, admin) | Locally verified 4 Dec (`DEMO_READINESS.md`); Playwright specs uncommitted (owner work in progress) | medium | Commit and run the e2e specs. | M |
| D3 | The owner's working-tree changes (11 files) | In progress | — | Not touched by this plan. | — |

## E. Database and data integrity

| ID | Item | Status | Sev. | Solution | Effort |
|---|---|---|---|---|---|
| E1 | Ownership is parsed from the `case_id` prefix (no owner column) | Done, but scale-limited (`$in` scope) | low | Owner column plus vector metadata backfill when the corpus exceeds about 1,000 judgments; needs a migration and approval. | L |
| E2 | Production data copy on Neon; Supabase still holds the old copy | Open | medium | Supabase cleanup after approval (see A6). | S |

## F. Reliability and performance

| ID | Item | Status | Sev. | Solution | Effort |
|---|---|---|---|---|---|
| F1 | Embedded Chroma means a single backend process | Known | medium | Keep `--workers 1` (already the case); use a Chroma server for scale. | M |
| F2 | Rate-limit counters and scope caches are per process | Known | low | Fine with 1 worker; with Redis, use `storage_uri` for slowapi. | S |
| F3 | Latency targets | Measured (`artifacts/RETRIEVAL_LATENCY_FINAL_REPORT.md`; database round trip about 0.45 s to the old Sydney region) | medium | Re-measure on Neon after deployment; set targets from those measurements. | S |
| F4 | Provider failure and quota exhaustion | Partly tested (rate-limit screenshot, partial-timeline flag) | medium | Unit tests: LLM timeout or 429 gives a clean error and no partial save. | S |

## G. Deployment and operations

| ID | Item | Status | Sev. | Solution | Effort |
|---|---|---|---|---|---|
| G1 | Redis | see A5 | high | — | — |
| G2 | Backend hosting: `render.yaml` described Supabase; the live state is unverified | **Blueprint updated 5 Dec** (Neon `DATABASE_URL` + `verify-full`, `REDIS_URL`, `UPLOAD_DIR` on the disk, which was previously lost on redeploy, `TRUSTED_PROXY_HOPS`, `PUBLIC_UPLOADER_IDS`, Google variables). Deployment **not** verified. | high | Update the comments and the env list for Neon (`DATABASE_URL`, `DATABASE_SSL=verify-full`); deployment smoke test after **your approval**. | S |
| G3 | Google OAuth redirect URIs (production and local) | **Your action** | medium | Add both callback URIs in Google Cloud Console. | S |
| G4 | `TRUSTED_PROXY_HOPS`; `PUBLIC_UPLOADER_IDS` | see A2; configuration | high | Document in the deployment guide; set in the deployment. | S |
| G5 | Monitoring and alerting | Missing (only `/health`) | medium | Uptime check on `/health`; structured logs with the hosting provider's log retention. | S |

## H. Testing and release

**H1. CI fails at lint, before any test runs**
- Status: Broken. **Severity: critical.**
- Problem: `black --check` would reformat 116 backend files, and `flake8` reports 1,339 findings. Both steps block the job, so CI cannot pass.
- Solution (**your decision**):
  - (a) one formatting-only commit (black + isort), then fix or configure the flake8 rules; or
  - (b) lint only changed files.

  Recommendation: (a), after the owner's backend-free branch work is committed, to avoid conflicts.
- Acceptance criteria: CI goes green on the branch. Effort: M.

**H2. Frontend unit tests are not run in CI**
- Status: Missing. **Severity: high.**
- Solution: add `npm test -- --run` to the frontend job.
- Acceptance criteria: CI runs and passes 233+ tests. Dependencies: H1. Effort: S.

**H3. Release checklist and test guide**
- Status: Missing. Severity: medium.
- Solution: `docs/RELEASE_CHECKLIST.md` covering the 4 release levels and the commands. Effort: S.

## I. Documentation

| ID | Item | Status | Sev. | Solution |
|---|---|---|---|---|
| I1 | Demo, security and research docs uncommitted | Awaiting your approval of the file list | medium | Commit by explicit paths. |
| I2 | `README.md` test counts (917) and deployment text out of date | Partial (owner's document) | low | Update after H1. |
| I3 | Deployment guide still describes the Supabase region | Partial | medium | Update with G2. |

## Progress log

**5 Dec 2026, workstream A (security): A1–A4 and G2 done locally. Uncommitted.**
- **Changes:**
  - credential stamp in tokens: `security.py`, `user_cache.py`, `auth.py`, `user_service.py`, `websocket.py`;
  - per-user limits: `middleware/rate_limit.py`, 8 endpoint files, `config.py`;
  - proxy trust: `Dockerfile`, `docker-compose.deploy.yml`, `render.yaml`;
  - the Settings page stores the new tokens: `SettingsPage.tsx`, `api.ts`;
  - `docs/deployment.md`.
- **Tests:**
  - new: `test_session_invalidation.py` (13), `test_rate_limits.py` (4), `SettingsPage.test.tsx` (2);
  - updated: `test_user_cache.py` (stamped tokens), `test_legacy_chat_privacy.py` (the websocket auth stand-in), and the previously failing `tests/api/test_search.py::test_search_filters_endpoint` (stale mock).
- **Results:**
  - backend unit + API: 1,097 passed, 34 skipped;
  - DB-backed API + integration: 39 passed, 1 skipped;
  - frontend: 313 passed, tsc clean.
- **Mutation check:** with the stamp check off, 6 of the session tests fail.
- **Behaviour change:** after deploying, every user signs in once more.

**5 Dec 2026, security review of A1–A4 (before commit). Uncommitted.**
- **Defects found and fixed:**
  - proxy trust: uvicorn `--forwarded-allow-ips "*"` trusted the client-supplied end of `X-Forwarded-For`. Replaced by `TRUSTED_PROXY_HOPS` (rightmost entries only); the Dockerfile CMD is back to the original;
  - an open chat websocket kept working after a password change: it is now re-checked before each question;
  - change-password could leave the old stamp cached for up to 60 s if a concurrent request re-read the user before the commit: it now commits, then drops the cache entry.
- **Tests added:** 9 in `test_rate_limits.py`, 2 in `test_session_invalidation.py`. Each new protection was disabled in turn and at least one test failed every time.
- **Results:** backend unit + API 1,108 passed, 34 skipped; DB-backed 39 passed, 1 skipped; frontend 313 passed, tsc clean.
- **Known limitation:** other tabs of the same browser are signed out after a password change, and that can clear the changing tab's saved session (documented in `docs/deployment.md`).

## Execution order

1. A1 → A4 → A2 → A3 (code; no approval needed).
2. Tests, then commit **after your review**.
3. G2/G4 documentation and H3.
4. H2 once H1 is decided.
5. C6, C1, F4.
6. B1/B2 only with new development examples, never the live-run questions.

**Your decisions are needed for:** A5 (Redis option), H1 (format commit), B7 (LLM quota for the ablation re-run), I1 (documentation commit), any deployment, and A6.
