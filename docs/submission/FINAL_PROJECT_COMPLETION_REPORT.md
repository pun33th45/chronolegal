# ChronoLegal: final project completion report

Date: 2026-12-10/11. Branch: `main` (local; **not pushed**). Scope: release validation and submission preparation.

## 1. Summary

- **Release:**
  - The P0 and P1 fixes are committed locally.
  - Two further verifier fixes were made (P1-7, P1-9).
  - The Docker stack on port 8180 was rebuilt twice, as approved, and checked live.
- **Live checks:** 7/7 temporal checks on the Rudul Sah judgment pass, user isolation holds, and the health check reports READY.
- **Tests:**
  - Backend unit: 1,263 passed, 18 skipped, 0 failed.
  - Frontend: 397 passed.
- **Submission documents:** the report, architecture, setup guide, limitations, demo script, checklist and a 12-slide presentation are in `docs/submission/`.
- **What remains:**
  - checks only the project owner can do: a signed-in click-through as the judgment's uploader, and screenshot recapture;
  - decisions: push, the metric set for the competition form, publishing the result files.

## 2. Current-state checklist

| # | Area | Status | Evidence |
|---|---|---|---|
| 1 | Backend | ✅ Working | 1,263 unit tests pass; live container healthy, no error log lines |
| 2 | Frontend | ✅ Working | 397 tests; tsc and eslint clean; production build; served bundle has the verification toggle |
| 3 | Database | ✅ Working | Neon; migrations at 0003; read-only queries from the container succeed |
| 4 | Retrieval | ✅ Evaluated | Held-out Recall@10 0.643 vs BM25 0.562; live index 1,362 passages, 5 judgments |
| 5 | Answer generation | ✅ Working, with limits | 16/33 correct, 10/33 refused, 1/12 fabricated (held-out run) |
| 6 | Citations | ✅ Working, with limits | 100% to the right judgment; draft citation correctness 0.417 (P1-6) |
| 7 | Claim verification | ✅ Improved | Speaker check (P0-3); negation in lexical mode (P1-9); legal "does not provide" claims now verified (P1-7); NLI model loads live |
| 8 | Temporal | ✅ Fixed on Rudul Sah | 7/7 live checks; not validated on held-out data (1/6, F1 0.308) |
| 9 | Case graph | ✅ Version 2 | `case_graph.version == 2`; court, judges and parties from the header |
| 10 | Auth | ✅ Working | Login and `auth/me` live; per-account login limits (9 tests) |
| 11 | Docker | ✅ Rebuilt | Images 2026-12-10T18:25Z; READY; rollback tags kept |
| 12 | CI | ⚠️ Not green | Tests in their own job; lint fails on style backlog (black: 130 files) |
| 13 | Research evaluation | ✅ Traceable | All metrics map to `benchmark_results/heldout_2026-12-08/results/` (untracked) |
| 14 | Documentation | ✅ Updated | `docs/submission/`, README, DOCKER_SETUP passage count corrected |
| 15 | Security | ✅ Checked | No secrets in tracked files; 4 private files untracked; WebSocket unmounted |
| 16 | GitHub release readiness | ⚠️ Local only | 11 commits ahead of `origin/main` (including the submission-docs commit); push needs approval |

## 3. Functional verification (this session)

- **Retrieval and citations.** Re-measured without retrieval or ranking changes:
  - the held-out tables match the result files;
  - citations open their passages (unit tests).
  - Over HTTP on the live stack, the test account can read no judgments (see 3.4), so live citation resolution was not exercised.
- **Answer generation.** One live chat call as a non-uploader declined with 0 citations, which is correct under isolation.
- **Claim verification**, checked with the real NLI model, offline:
  - the dissent probe is UNSUPPORTED (`attribution_mismatch`);
  - "Article 21 does not provide a remedy …" is now verified and rejected as contradicted (before: skipped);
  - a correctly worded holding is SUPPORTED.
- **Temporal (Rudul Sah, live container):**
  - release → not a court, Law Department of the Government of Bihar;
  - decided by → Supreme Court of India;
  - order of 30.8.68 → release: 5,160 days, with the same-act note;
  - "before the acquittal?" → undetermined;
  - acquittal → `same_act_two_dates`;
  - graph `rule-1.4`, case graph v2, 18 events.
- **Auth and privacy:**
  - a non-uploader gets 404 for the judgment, its passages, the graph and temporal queries;
  - no token → 401;
  - `/ws/chat` serves the SPA, not the backend.

Fixes this session (commit `52b7182`, 10 new tests): P1-9 and P1-7. No other defects were found.

## 4. Remaining findings

| ID | Description | Severity | Status | Required action | Blocks submission? | Needs approval? |
|---|---|---|---|---|---|---|
| P1-5 | Live corpus (5 judgments, 1,362 passages) differs from the evaluated snapshot (6, 1,486) | P1 | Documented | State it, as the docs now do; or restore the judgment and re-run | No | Yes (data change) |
| P1-6 | Support may come from a non-cited passage; citation correctness 0.417 | P1 | Documented | Re-point or downgrade citations | No | No |
| P1-7 | "Does not provide" legal claims skipped as absence | P1 | **Fixed** `52b7182` | — | No | No |
| P1-8 | Only the first 15 claims verified | P1 | Disclosed in the UI ("N further claim(s) not checked") | Verify all claims, or remove the unchecked ones | No | No |
| P1-9 | Lexical fallback ignores negation | P1 | **Fixed** `52b7182`; the NLI model loads live | — | No | No |
| P1-10 | NLI rejects correct "The Court held" paraphrases | P1 | Documented | Strip framing before NLI; recalibrate | No | No |
| P1-11 | Case scoping depends on the UI; temporal analysis skips the 0.6 gate | P1 | Documented (not reproduced) | Match the temporal case to the named case | No | No |
| P1-12 | Streamed draft visible before verification | P1 | Documented | Hold the text or label the draft | No | No |
| P1-13 | 30% over-refusal; 1 fabrication | P1 | Documented | Calibrate the gate on development data | No | No |
| P1-18 | Operative outcome (Rs 30,000, "petition allowed") not extracted | P1 | Documented | New triggers; changes the Rudul graph, so re-verify | No | No |
| P1-22 | Held-out result files not in Git | P1 | Open | Commit the frozen dataset and results after a personal-data check | Only if reviewers must reproduce | Yes (publishing data) |

**Why not more fixes now:**
- P1-6, P1-10, P1-12 and P1-13 change answer behaviour that the held-out numbers describe. Fixing them before submission would make the reported numbers stale.
- P1-18 changes the demo graph that was just verified.

## 5. Security and repository

- **Private files:** the 4 files (`HANDOFF_CONTEXT.md`, `ENDORSER_BRIEFING.md`, the two Stage I documents) are untracked (commit `0199f3a`), present locally, and ignored. `competition/` is ignored.
- **Secrets:** no Groq, OpenAI, GitHub, AWS or Neon key patterns and no private keys in tracked files. No `.env` file is tracked; `.env` / `.env.neon` were never opened.
- **Debug endpoints:** none.
- **`LegalPage.tsx` email:** unchanged.
- **Benchmark paths:** the 20 files with local paths are frozen results and were left unchanged; the reasons are in the remediation report, section 5.
- **Historical exposure (separate issue):**
  - Commit `1ee3bf1`, already on public GitHub, contains the 4 private files and local paths.
  - Untracking does not remove them from history.
  - You accepted this; removing them would need a history rewrite and a force-push, which were not done.

## 6. Tests

| Suite | Passed | Failed | Skipped | Not run |
|---|---|---|---|---|
| Backend unit (`tests/unit`) | 1,263 | 0 | 18 (`bash` not available) | — |
| Backend API and integration | — | — | — | 40 (need a disposable test database) |
| Frontend (`vitest`, 55 files) | 397 | 0 | 0 | — |
| `tsc --noEmit`, `eslint --max-warnings=0` | exit 0 | — | — | — |
| Production build (`vite build`) | succeeds | — | — | — |
| Live release checks (HTTP) | 7 (index, `/health`, WebSocket unmounted, login, `auth/me`, chat responds, bundle toggle) | 0 | — | 4 not meaningful for this account: Rudul Sah not visible, no citations, no claims, citation-resolution 0/0 (all from account isolation); `/api/v1/health` was a script error (the route is `/health`) |
| Live temporal checks (in container) | 7 | 0 | — | — |
| GitHub Actions | — | — | — | Not run (no push) |

## 7. Research integrity

- **Retrieval vs answers.** The two evaluations are reported separately:
  - retrieval: 78 questions, labels only;
  - answers: 45 questions, one generation run.
- **AI vs human.** The labels, answer keys and grades were produced by AI (Claude); no legal expert reviewed them, and the documents say so.
- **Scale.** 6 judgments; the confidence intervals are reported. The user study exists as a protocol only, with no participants.
- **Traceability.** Every metric in `docs/submission/` maps to a file under `benchmark_results/heldout_2026-12-08/results/`:
  - Retrieval: `REPORT_TABLES.md`.
  - Answers: `answers_run1/summary.json`.
  - Latency: 2.6 s median over all 45 answers (`answers.jsonl`); 2.82 s over the 33 answerable ones (`summary.json`).
- **Inconsistency to resolve.** The private competition form uses figures from the older 90-question development benchmark (0.604 vs 0.486). See `SUBMISSION_CHECKLIST.md`.
- **Temporal.** Rudul Sah is in the temporal development set, so the demo questions are in-sample.
- **Placeholders.** None in the new documents.

## 8. Demo readiness

- Stack live on 8180 and published through the Funnel.
- Temporal answers are verified live.
- The demo must use the uploader's account (`DEMO_SCRIPT.md`).
- Chat with citations: verified on 2026-12-11 inside the live backend container with the uploader's read scope (section 17); not yet clicked through in a browser as the uploader.

## 9. Deliverables

| File | Location |
|---|---|
| Project report | `docs/submission/PROJECT_REPORT.md` |
| Architecture | `docs/submission/ARCHITECTURE.md` |
| Setup guide | `docs/submission/SETUP_GUIDE.md` |
| Known limitations | `docs/submission/KNOWN_LIMITATIONS.md` |
| Submission checklist | `docs/submission/SUBMISSION_CHECKLIST.md` |
| Demo script | `docs/submission/DEMO_SCRIPT.md` |
| Presentation | `docs/submission/ChronoLegal_Presentation.pptx` (12 slides, real metrics, real 2026-12-05 screenshots with dates; reopened in PowerPoint) |
| Local package | `submission/`: a copy of the above, not committed; no ZIP, since none is required by any known brief |

## 10. Commits on local `main` since `origin/main`

| Commit | Content |
|---|---|
| `0199f3a` | chore(privacy) |
| `19dd869` | fix(temporal) |
| `3c1e2a6` | fix(verification) |
| `2bc2a6d` | fix(security) |
| `a96c5df` | fix(ui) |
| `c8c4fcc` | fix(ops) |
| `efcfc19` | fix(lint) |
| `3a9d079` | docs |
| `ed75b94` | docs: remediation report with the release record |
| `52b7182` | fix(verification): P1-9, P1-7 |
| (next) | docs(submission): this report and the submission documents |

## 11. Docker

- **Launcher:** `START_CHRONOLEGAL.bat rebuild` with `APP_PORT=127.0.0.1:8180`; no volumes removed, no images pruned.
- **Second rebuild:** backend image 2026-12-10T18:25:39Z; all three containers healthy.
- **Rollback:** the `:pre-remediation` tags.

## 12. Approval boundary

Not done, because each needs your approval:
- push, merge or pull request;
- force-push or history rewrite;
- repository visibility change;
- Tailscale changes;
- production secrets or environment changes;
- credential rotation;
- portal submission, forms or emails to organisers;
- publishing result files.

## 13. Known limitations

See `KNOWN_LIMITATIONS.md`.

## 14. Risks for the demo

| Risk | Mitigation |
|---|---|
| Wrong account (empty library) | Sign in as the uploader |
| Groq quota | Temporal answers need no LLM; recorded answers as backup |
| Over-refusal on a chat question | Use the scripted questions |

## 15. Information needed

- The official competition brief (formats, limits, ZIP or video, repository visibility).
- Which metric set the competition form should use.

## 16. Final status

**READY AFTER SPECIFIC MANUAL CHECKS.**

### Your checklist

1. Sign in as the account that uploaded Rudul Sah. Run the demo script once; check that the chat citations open their passages and that "Show verification" works.
2. Recapture the Events graph and timeline screenshots, and replace `docs/screenshots/after/events-graph.png`.
3. Align the competition form's metrics with the held-out figures, or clearly label them as the development benchmark.
4. Decide whether to push the 11 local commits (approval needed).
5. Decide whether to publish `benchmark_results/heldout_2026-12-08/` (check it for personal data first).
6. Optional: approve the formatting commit to turn CI green.
7. On demo day: `bash scripts/demo/healthcheck.sh`.

## 17. Post-rebuild verification (2026-12-11)

This section records the checks run after the second approved rebuild. It changes no earlier result.

### 17.1 Git state

- **Branch:** `main`. At verification time: 11 local commits ahead of `origin/main` (`1ee3bf1`), nothing pushed. This report was then committed as a 12th commit and pushed with the others on 2026-12-11, with your approval.
- **"Seven vs eight" discrepancy:** the remediation release itself was **8** commits (`0199f3a`, `19dd869`, `3c1e2a6`, `2bc2a6d`, `a96c5df`, `c8c4fcc`, `efcfc19`, `3a9d079`). Any count of seven was wrong. Three commits followed: `ed75b94` (remediation report), `52b7182` (P1-7/P1-9) and `c8579e4` (submission docs). That gives **11** in total.
- **Remediation report:** `docs/research-readiness/P0_P1_REMEDIATION_REPORT.md` is tracked (committed in `ed75b94`).
- **Working tree:** no modified tracked files (before this report update).
- **Untracked:** `benchmark_results/`, 30 entries.
  - Contents: 422 files, about 4 MB.
  - No email addresses or secret patterns.
  - **37 files contain the local Windows user path** and **149 contain uploader account ids** (`upload_<uuid>`).
  - Not for release without redaction review. Left untracked; nothing staged.
- **Ignored, not untracked:**
  - `competition/` (16 MB of private forms);
  - `submission/` (local package; excluded through `.git/info/exclude`);
  - `backend/.env` and `backend/.env.neon`;
  - the 4 private documents;
  - the two user-study CSVs.

  None were opened beyond file listings.

### 17.2 Docker

- **Build:** the second rebuild exited 0. Its log has no error or failure lines. Compose reported backend and web Healthy.
- **Containers:** all 3 containers are healthy, with 0 restarts.
  - Backend started 18:26:49Z on image `48b5682fa797` (`chronolegal-backend:latest`).
  - Web started 18:27:46Z.
  - Redis has run unchanged since 17:18Z.
- **Web image ID:** the web container shows ID `71327907…` rather than the tag's index digest. With Docker Desktop's containerd image store, `chronolegal-web:latest` is listed as in use, and the build reused its amd64 manifest `6f2449ea`. The served bundle contains the 12-10 frontend changes.
- **Port 8180:** bound to `127.0.0.1:8180`. Homepage HTTP 200; `/health` healthy through nginx.
- **Database:** reachable through a read-only session, without printing the URL. Alembic `0003`.
- **Persistent data:**

  | Item | State |
  |---|---|
  | Database | users 5, judgments 5, conversations 14, messages 30 |
  | Vector index | 1,362 passages (unchanged) |
  | Uploads | 6 files |
  | Redis volume | `chronolegal_redis_data` (created 2026-12-06) present |
  | Volumes and images | none removed |

  The conversations include the 2 test-account chat calls made during verification.

### 17.3 Live smoke tests (actual results)

| Area | How | Result |
|---|---|---|
| Homepage | HTTP through nginx | PASS |
| Login, `auth/me`, frontend → backend | HTTP `/api/v1` through nginx, test account | PASS |
| Legal research query | Same pipeline as `POST /chat/` run in the backend container with the Rudul Sah uploader's read scope. Not exercised: auth and saving. 1 LLM call. | PASS: answered from the scoped judgment (affidavit question) |
| Source citations | Same run | PASS: 5/5 citation chunk ids exist in the index; all from the scoped judgment |
| Claim verification | Same run | PASS: method `nli` (`cross-encoder/nli-deberta-v3-small`), speaker field present. The one claim is PARTIALLY_SUPPORTED, which is the known P1-10 conservatism. |
| Unanswerable question (age at release) | Same pipeline | Declined in substance ("the corpus does not provide sufficient evidence to determine his age"), in the LLM's wording rather than the fixed refusal sentence. My exact-string check failed; the behaviour is correct. |
| Rudul Sah temporal questions | `get_or_build` + `answer_question` in the container | 7/7 PASS |
| Court vs executive authority | Same | PASS: release → `answered_not_a_court`, Law Department of the Government of Bihar; decided → Supreme Court of India |
| Timeline | Graph data | PASS: 18 events, 15 dated, all 18 linked to a source passage, no duplicates; E011–E015 attributed to the jailor's affidavit; 1 `same_act_two_dates` conflict |
| Case graph | Graph data | PASS: version 2, 31 nodes, 35 edges; Supreme Court, 3 judges, and the trial courts as separate nodes |
| Dissent attribution | Real NLI on real R.C. Poudyal passages | **Limitation reproduced.** The dissent markers sit at the end of headnote passages; the dissent's text is in the next, unmarked passage. "The Court held that [dissent text]" → PARTIALLY_SUPPORTED (never SUPPORTED), but with no attribution warning. The same text without "the Court held" → SUPPORTED. Matches remediation report §5, "Opinion boundaries across passages". |
| Verification toggle | Served bundle + frontend tests | PASS: "Show verification" and `claim-speaker-issue` are in the served bundle; 397 frontend tests. Not clicked in a browser. |
| Error handling (HTTP) | 10 probes | PASS: wrong credentials → 401 "Incorrect email or password"; malformed JSON → 422; no token → 401; invalid token → 401; unknown case → 404; temporal on unknown case → 404; chat scoped to an unreadable case → 404; empty message → 422; unknown route → 404; `/ws/chat` not proxied. (One probe first used an `.invalid` email, which the validator rejects with 422; re-run with a valid-format address → 401.) |
| User isolation | HTTP, non-uploader | PASS: 404 on the judgment, its passages, graph and temporal query |

**Not covered by these tests:** a real browser session signed in as the uploader (login → chat → toggle → Events tab). That stays on your checklist.

### 17.4 Database-dependent tests: NOT RUN (40)

No disposable test database is available on this machine: no local PostgreSQL server, no `postgres` image, and the only PostgreSQL connections go to the external Neon database. The production database must not be used; `tests/_db_guard.py` refuses it.

To run them (mirrors `.github/workflows/ci.yml`):
1. Start a throwaway server, for example:

   ```
   docker run --rm -d --name chronolegal-testdb -p 127.0.0.1:55432:5432 -e POSTGRES_USER=chronolegal -e POSTGRES_PASSWORD=chronolegal -e POSTGRES_DB=chronolegal_test postgres:16-alpine
   ```

   and a throwaway Redis on another port. Never reuse `chronolegal_redis_data`.
2. Mark it as disposable:

   ```
   CREATE TABLE public.chronolegal_test_sentinel ();
   ```
3. Run:

   ```
   CHRONOLEGAL_TEST_DATABASE=1 TEST_DATABASE_URL=postgresql+asyncpg://chronolegal:chronolegal@127.0.0.1:55432/chronolegal_test TEST_REDIS_URL=redis://127.0.0.1:<port>/0 SECRET_KEY=… JWT_SECRET_KEY=… LLM_PROVIDER=ollama pytest tests/api tests/integration
   ```

   `test_backup_restore.py` also needs `pg_dump` and `pg_restore` on PATH.
4. Remove the container (`docker stop chronolegal-testdb`).

GitHub Actions runs the same steps on push.

### 17.5 Rollback readiness

- **Tags present:**
  - `chronolegal-backend:pre-remediation` (`732e3ecfee6d`, 2026-12-09);
  - `chronolegal-web:pre-remediation` (`feaca3498829`);
  - older: `pre-release-2026-12-08`.
- **Not needed:** the new deployment passed every check above.

Procedure, if it ever is needed:
1. Keep the current images: `docker tag chronolegal-backend:latest chronolegal-backend:post-remediation-2026-12-10` (and the same for web).
2. `docker tag chronolegal-backend:pre-remediation chronolegal-backend:latest` (and the same for web).
3. `docker compose -p chronolegal -f docker-compose.deploy.yml up -d --no-build --wait`.

   This recreates backend and web only. Volumes, bind mounts, the database (migration `0003` for both versions) and the Funnel are untouched.
4. Run `bash scripts/demo/healthcheck.sh`.

The temporal graph cache lives inside the container and rebuilds on first use. To return to the new release, re-tag `post-remediation-2026-12-10` as `latest` and repeat step 3. Never use `down -v` or prune.

### 17.6 Known limitations confirmed live

- Dissent attribution across passages (17.3).
- Conservative verification of correct answers (P1-10).
- The unanswerable decline uses LLM wording rather than the fixed sentence in some cases.
- All other limitations in `KNOWN_LIMITATIONS.md` are unchanged.

### 17.7 Status

Unchanged: **READY AFTER SPECIFIC MANUAL CHECKS.** The remaining manual checks are:
- the signed-in browser click-through as the uploader;
- screenshot recapture;
- reconciling the competition-form metrics;
- the push decision;
- optionally, a disposable-database run of the 40 tests.

