# P0/P1 remediation and release stabilisation

Date: 2026-12-10. Scope: the P0 and P1 findings of `FINAL_PRE_RELEASE_AUDIT.md`, in the phases that were requested.

**Status (updated 2026-12-10, after approval):** the changes are committed locally in 8 commits on `main` (section 9), and the Docker stack on port 8180 was rebuilt and restarted with them. Nothing was pushed, merged or force-pushed; history and repository visibility are unchanged; the Tailscale configuration was not touched. `.env` and `.env.neon` were not opened. No credentials, production secrets, frozen benchmark datasets or historical results were changed.

## Executive summary

- **P0-2, temporal court attribution: fixed.**
  - "Which court issued the order of release?" and "Who directed the release?" now say no court did this. The judgment attributes the direction to the **Law Department of the Government of Bihar** (an executive authority), dated 1982-10-14, and links to the passage.
  - "Which court decided the case?" now gives the Supreme Court of India (1983-08-01, from the header). The trial courts are listed separately as earlier steps.
- **P0-3, dissent and argument attribution in the verifier: fixed.**
  - A claim that "the Court held" something, supported only by a dissent or by counsel's argument, is now **UNSUPPORTED** (`attribution_mismatch`).
  - Checked with the real NLI model: the audit's dissent probe, previously SUPPORTED at entailment 0.996, is now rejected at entailment 0.995.
- **P1-14/15/17/19, event identity, dates and opinions: fixed.**
  - The conflicting acquittal dates are kept and reported. No order or interval is asserted between them.
  - The affidavit's statements are labelled as the affidavit's.
  - "The order of 30.8.68" now matches the order of that date.
  - Dash-style and "I am unable to agree"-style dissent markers are recognised.
- **P1-1 (login rate limit), P1-4 (WebSocket), P1-2 (port 8180), P1-20 (verification visibility), P1-21/23 (docs): fixed.**
- **P1-3 (CI): partly fixed.**
  - Backend tests no longer sit behind the formatter: lint now runs as its own job.
  - The production Compose build gets a safe default API URL.
  - **The formatting itself was not applied.** Black would reformat 130 files, which needs its own reviewable commit.
- **P0-1 (private files in the public repo): safeguarded, not removed.**
  - The repository stays public with history unchanged, as you decided.
  - New `.gitignore` rules protect the untracked private material.
  - The four already-tracked files were untracked in commit `0199f3a` (local copies kept; history unchanged).
- **Tests:**
  - Backend: **1253 passed, 18 skipped, 0 failed**.
  - Frontend: **397 passed, 0 failed**. `tsc` and `eslint` are clean.
  - Production frontend build: succeeds.
  - Docker: **rebuilt and restarted on 8180**; post-release checks in section 9.

## 1. Findings addressed

| Finding | Status | Root cause | Fix |
|---|---|---|---|
| **P0-2** Supreme Court said to order the release | Fixed | Anchor matching used the whole sentence, so the Court's "order … the release of the petitioner cannot be the end of the matter" matched "order of release". The executive actor, the Law Department, was never recognised as an actor. | Only an order whose own clause **directs** the act counts (`directs()`: "should be released", "ordered his release"). A non-court actor is recognised from the clause's subject or a "by …" agent (`acting_authority()`). When only an executive authority is named, the status is `answered_not_a_court`, with the explanation "The judgment does not state that a court made this direction…". The release act itself is listed with "the sentence does not name who ordered or carried it out". |
| **P0-3** Dissent or argument verifies "the Court held" | Fixed | NLI measures entailment, not who is speaking. The verifier took the best-entailing window from any passage. | New `verification/speaker.py` labels the speaker of the claim (the Court / a dissent / a party / none) and of each evidence window (an opinion marker before the window in the passage; a submission marker in the sentence carrying the claim's content). In `verify_claims`: a compatible window is preferred; with none, the claim is UNSUPPORTED with `unsupported_reason = "attribution_mismatch"`. Evidence whose opinion cannot be placed (the judgment has a dissent, this passage has no marker) gives at most PARTIAL for a Court claim. An unattributed claim supported only by a dissent or submission is downgraded to PARTIAL. A `speaker` field (`claim`, `evidence`, `note`, `issue`) is shown in the UI. The answer prompt gains a "who is speaking" rule. |
| **P1-14** Conflicting acquittal dates hidden | Fixed | No rule linked an order that acquits with the acquittal event under another date. | `relations.same_act_conflicts()`: an order whose text acquits or convicts, with a different date from the acquittal or conviction event, gives a `DATE_CONFLICT` (subtype `same_act_two_dates`) that names both sources. Both dates are kept. Neither is preferred. No date relation, graph edge, order answer or interval is computed between the pair. |
| **P1-15** Affidavit statements labelled "Stated in the judgment" | Fixed | The extractor had no notion of quoted documents. | New `temporal/source_attribution.py` finds quoted documents ("the affidavit reads thus: '…'") with the deponent, restatements ("according to paragraph 3 of the affidavit"), party submissions and denials. The Court's own quoted order ("we passed the following order: …") stays its narrative. Events carry `attribution`, confidence is ×0.9, and a denial is never merged with the claim it denies. Case-graph edges use the basis `stated_in_quoted_document`, shown in the UI as "not the Court's own finding". |
| **P1-16** "Which court decided the case?" lists trial courts | Fixed | Every decision event was answered. | Questions about deciding, disposing of or delivering *the case / petition / appeal / judgment* go to the header's deciding court. Other courts' acts are listed in `other_decisions`. |
| **P1-17** "order of 30.8.68" → wrong event, 166 days | Fixed | Undated events got no penalty when the question named a date, and capping scores before tie-breaking let an undated order tie. | Undated events get −0.3 when a date is named. Ranking uses uncapped scores. Ties between different events now return `anchor_ambiguous` with the candidates, instead of a pick by position. A head noun breaks ties ("**hearing** of the appeal" → HEARING). Result: E012 (1968-08-30); the interval to the release is 5160 days, with a note that E012's date conflicts with E004's and which date was used. |
| **P1-19** Dissent markers missed; "Majority Opinion. Anand" as a judge name | Fixed | Narrow regexes, and a 200-character dedup that dropped a different judge's heading. | En and em dashes, and "I am unable to agree / I respectfully dissent / I regret I cannot" openings, are recognised. Heading words are stripped from names and give the opinion kind. Dedup applies only to the same judge. `CASE_GRAPH_VERSION` is now 2. |
| **P2-22** Stale case graphs reused | Fixed (with P1-19) | `store.load` ignored `CASE_GRAPH_VERSION`. | `store.load` rejects a graph whose case-graph version differs, so it is rebuilt. |
| **P1-1** One login limit for all visitors | Fixed (agent) | Behind nginx and Docker every visitor shares the bridge IP, so a 10/min per-IP login limit was shared by everyone. | Per-account limits keyed by the normalised email, hashed (`10/minute;100/hour`), with a per-IP ceiling (60/min). Refresh is limited per verified token subject. Spoofed `X-Forwarded-For` prefixes create no new buckets; `client_ip()` is unchanged. All limits are settings. |
| **P1-4** WebSocket chat bypasses REST protections | Fixed (agent) | The unused `/ws/chat` was mounted and proxied without the LLM limit, input caps or token handling. | Unmounted from `main.py` and removed from `nginx-app.conf`. The module stays because three unit tests call it directly. |
| **P1-2** Scripts and docs assume port 8080 | Fixed (agent) | The stack moved to 8180. | `healthcheck.sh` (APP_PORT / CHRONOLEGAL_PORT, default 8180), `START_CHRONOLEGAL.bat`, `DOCKER_SETUP.md`, `DEMO_RUNBOOK.md`, `demo-deployment.md`, README. |
| **P1-20** Verification visible when switched off | Fixed (agent) | The Evidence panel ignored the setting. | A per-message visibility store (`verificationVisibility.ts`); EvidencePanel and AnswerNotes respect it. |
| **P1-21, P1-23** and other doc overclaims | Fixed (agent) | Docs overstated verification scope; the IEEE draft had old figures and a placeholder. | Reworded with exact scope and limits; IEEE §6.2 adds the held-out results, and the placeholder is gone. |
| **P1-3** CI | Partly fixed | Black/isort/flake8 had never been applied, and the lint step stopped the job before pytest. The prod Compose overlay passed no API URL to the Vite build. | Lint is a separate `backend-lint` job, so tests always run. It still fails, visibly, until formatting is applied. `docker-compose.prod.yml` passes `VITE_API_BASE_URL: ${VITE_API_BASE_URL:-/api/v1}` (same-origin, proxied by `nginx/default.conf`; not a secret; an operator value overrides it). Checked with `docker compose config` on a scratch copy. |
| **P0-1** Private files on public `main` | Safeguarded | Staged without checking the exclusion list. | `.gitignore` rules for untracked private material; tracked files are listed for your decision (section 6). |

## 2. Files changed

**New**
- `backend/app/services/temporal/source_attribution.py`: who states an event.
- `backend/app/services/verification/speaker.py`: whose words support a claim.
- Tests:
  - `backend/tests/unit/test_temporal_attribution_regressions.py` (16)
  - `backend/tests/unit/test_verifier_speaker_attribution.py` (16)
  - `backend/tests/unit/test_login_rate_limits.py` (9)
  - `backend/tests/unit/test_websocket_unmounted.py` (3)
  - `frontend/src/features/chat/verificationVisibility.test.tsx` (5)
- `frontend/src/features/chat/verificationVisibility.ts`

**Modified**
- **Backend, temporal:**
  - `event_extractor.py`: `EXTRACTOR_VERSION` is now `rule-1.4`, so cached graphs rebuild.
  - `relations.py`, `knowledge_graph.py`, `reasoning.py`, `graph_questions.py`.
  - `case_graph.py`: `CASE_GRAPH_VERSION` is now 2.
  - `store.py`.
- **Backend, verification:** `verifier.py`.
- **Backend, prompt:** `ai/prompt_templates.py`.
- **Backend, security (agent):** `main.py`, `api/websocket.py` (docstring), `middleware/rate_limit.py`, `api/v1/endpoints/auth.py`, `core/config.py`.
- **Backend tests updated for intended behaviour changes:**
  - `test_temporal_case_graph.py`: E018 is now an executive-authority event; the proceedings answer now reports the conflict; the same-act segment has no interval. Plus 8 new tests for markers, heading names, version check and quoted-document edges.
  - `test_temporal_graph_questions.py`: the release answer is now `answered_not_a_court`.
- **Frontend:**
  - `types/index.ts`
  - `features/temporal/TemporalAnswerView.tsx` (authority events, other decisions, attribution line, two new statuses)
  - `KnowledgeGraphView.tsx` (new edge basis)
  - `features/chat/VerificationSummary.tsx`, `AnswerNotes.tsx` (speaker issue)
  - `AssistantMessage.tsx`, `EvidencePanel.tsx` (agent)
  - `features/temporal/temporal.test.tsx` (+3 tests)
- **Infrastructure:**
  - `.github/workflows/ci.yml`
  - `docker-compose.prod.yml`
  - `frontend/docker/nginx-app.conf` (agent)
  - `.gitignore`
  - `scripts/demo/healthcheck.sh`, `START_CHRONOLEGAL.bat` (agent)
- **Docs (agent):** EXECUTIVE_SUMMARY, FINAL_READINESS_REPORT, ANSWER_EVALUATION, COMPETITION_PREP, RETRIEVAL_EVALUATION, TEMPORAL_KG_VALIDATION_REPORT, CI_ANALYSIS, the BENCHMARK_THREE_WAY_REPORT and TEMPORAL_GRAPH_AND_VERIFICATION_TOGGLE headers, IEEE_SUBMISSION, PROJECT_COMPLETION_STATUS, DOCKER_SETUP, DEMO_RUNBOOK, demo-deployment, README.

**Not changed:** frozen datasets, gold labels, historical result files, `.env*`, `docker-compose.deploy.yml`, the Tailscale configuration, the database.

## 3. Results on the real Rudul Sah text

From the fixture `backend/tests/unit/fixtures/rudul_sah_1983_passages.json`, the real judgment passages. No LLM.

| Question | Before | After |
|---|---|---|
| Which court issued the order of release? | Supreme Court | **No court.** "Law Department of the Government of Bihar — an executive authority, not a court" (order, 1982-10-14, E018), with its passage. The release act (E005) is listed as having no named actor. |
| Who directed the release of the petitioner? | Supreme Court | Same as above. |
| Which court decided the case? | Additional Sessions Judge, Court of Sessions, Supreme Court (6 events) | **Supreme Court of India**, 1983-08-01 (header). Earlier steps: Court of Sessions (acquittal, 1968-06-03, E004); Additional Sessions Judge (order, 1968-08-30, E012). |
| How long between the order of 30.8.68 and the release? | Wrong event; 166 days | E012 (1968-08-30) → E005 (1982-10-16): **5160 days**, with a note: "E012 … may state the same act as E004 on 1968-06-03; this interval uses 1968-08-30 only". |
| Was the order of 30.8.68 before the acquittal? | "After" | **Cannot be determined**: they may be the same act stated with two dates, and the judgment does not reconcile them. |
| When was the petitioner acquitted? | 1968-06-03, no warning | 1968-06-03, **with the date conflict shown**. |

Nothing is hard-coded per question. Each answer comes from general rules: directing clauses, executive actors, header court, date compatibility, same-act conflict. Synthetic tests cover other wordings: "the Home Department … directed", "passed by the District Magistrate", and a High Court as actor.

## 4. Tests

| Suite | Result |
|---|---|
| Backend unit (`pytest tests/unit`) | **1253 passed, 18 skipped, 0 failed** (was 1201 before this work) |
| Frontend (`vitest run src`) | **397 passed (55 files), 0 failed** |
| `tsc --noEmit`, `eslint --max-warnings=0` | Clean |
| Production frontend build (`vite build`, `VITE_API_URL=/api/v1`, output to a scratch folder) | Succeeds |
| Real NLI probe, `cross-encoder/nli-deberta-v3-small`, offline | Dissent → "Court held": **UNSUPPORTED**, `attribution_mismatch` (entailment 0.995). "In his dissent, Khanna J. said …": SUPPORTED. Counsel's contention → "Court found": UNSUPPORTED |
| `docker compose config`, prod overlay (scratch copy) | Build arg resolves to `/api/v1`; an override is honoured |
| Running stack health check (`scripts/demo/healthcheck.sh`, port 8180) | READY: all checks passed, on the rebuilt stack (section 9) |

**Skipped (correction):** the 18 skipped unit tests are skipped because `bash` is not available to them in this Windows environment (shell-script tests), not because they need a database. The earlier wording was wrong.

**Not run:**
- the 40 tests in `tests/api` and `tests/integration`, which need a disposable test database (CI provides one; no push was made, so CI did not run);
- the GitHub Actions run (no push);
- a signed-in browser click-through as the judgment's uploader (section 9).

## 5. Remaining limitations

### Attribution is rule-based
- It relies on explicit markers.
- An unmarked dissent, or a submission without a reporting verb, is not detected.
- An executive actor is recognised only from a fixed list of words (department, government, ministry, police, jailor, collector, …).

### Opinion boundaries across passages
- The verifier can only see opinion markers inside the retrieved passages.
- When a retrieved passage of a multi-opinion judgment has no marker, the verdict is "uncertain" (PARTIAL). It is never guessed.
- A dissent whose marker is in an unretrieved passage, in a judgment where no retrieved passage shows any marker, is treated as the Court's text.

### Same-act conflict detection is narrow
It covers orders that acquit or convict against an acquittal or conviction event. Other two-date restatements are not detected.

### P1 findings not fixed
These were outside the requested phases, or need data or feature changes:
- **P1-5:** corpus drift against the held-out freeze. This is a data decision.
- **P1-6:** support taken from non-cited passages.
- **P1-7:** "absence" claims skipped.
- **P1-8:** claims beyond 15 not checked.
- **P1-9:** silent lexical fallback.
- **P1-10:** correct "the Court held" paraphrases rejected. The attribution fix does not change this; it is a model limitation.
- **P1-11:** case-scoped retrieval.
- **P1-12:** the streamed draft is shown before verification.
- **P1-13:** over-refusal.
- **P1-18:** operative outcome not extracted.
- **P1-22:** result files not in Git. This needs a decision on publishing data.

### Formatting backlog (P1-3)
Measured with the pinned tools on the current tree:

| Tool | Result |
|---|---|
| black 24.10.0 | 130 files would be reformatted |
| isort 5.13.2 | 47 files |
| flake8 | 1,669 findings, almost all style |

The 3 real code findings (2 unused imports, a loop variable shadowing `text` in `case_service.py`) were fixed in `efcfc19`. The style backlog remains, so the backend lint job will still fail until the formatting commit is made.

### Local paths in tracked historical files
20 tracked files contain the local Windows user path, mostly benchmark `run_config.json`, `generations.json` and `summary.json`. They are frozen historical results, so they were not edited. Decision: left unchanged, because `benchmark_runs.py` resolves the recorded `retrieval_run` path to link evaluations to runs, so redacting it could change what the frozen results show; the paths are already in public history.

### Contact email
`frontend/src/pages/LegalPage.tsx` contains a contact email address. Confirmed intentional; kept unchanged (verified against HEAD).

## 6. Public-repo safeguards (P0-1)

**Tracked on public `main`** (left in place and unchanged; contents not reproduced):
- `docs/HANDOFF_CONTEXT.md`
- `docs/demo-sprint/ENDORSER_BRIEFING.md`
- `docs/project-stage-1/ChronoLegal_Stage_I_Chapters_1_2.docx`
- `docs/project-stage-1/ChronoLegal_Stage_I_Chapters_1_2.pdf`

**Untracked private material**, now ignored by new `.gitignore` rules. The local copies are kept.
- `competition/`: forms, documentation and previews.
- `benchmark_results/*_reviewer_package.zip` and its `.sha256` file.

The same rules also cover the four tracked paths above, but `.gitignore` does not affect files that are already tracked.

**Recommended release-exclusion policy:**
1. Before staging, check every path against these `.gitignore` rules.
2. Stage files by name; never `git add .`.
3. Done in `0199f3a`: the four files were removed from tracking with `git rm --cached` (local copies verified by SHA-256). This affects future commits only; history still contains them, which you have accepted.

**Rechecked in tracked files:**

| Check | Result |
|---|---|
| Private keys and API-token patterns (Groq, OpenAI, GitHub, AWS, Neon) | None |
| Database URLs with passwords | 4 lines, all placeholder hosts and passwords (`test_db_guard.py:72`, `test_supabase_backup_script.py:18`, `deployment.md:878-879`) |
| Debug endpoints (`/debug`, `/test`, `/internal`) | None |
| Local user paths | 20 files (section 5) |
| Email addresses | 1 (LegalPage) |

## 7. Approvals: what was done, what remains

Done with your approval: the separate local commits, untracking the four private files, keeping the LegalPage email, and rebuilding the Docker stack on 8180.

Still needs your approval:
1. **Push** of the local commits to GitHub (and any merge or pull request).
2. **Formatting commit (P1-3):** `isort --profile black app/ tests/`, then `black app/ tests/`, plus a `[flake8]` section in `backend/setup.cfg` (`max-line-length = 100`, `extend-ignore = E203,E501,E701,E704,W503`), with the full suite run before and after.
3. **`TRUSTED_PROXY_HOPS=2`** in production configuration (only safe if Tailscale appends to `X-Forwarded-For`; not needed for the login fix).
4. **Still open from the audit:** the `${APP_PORT:-8080}` default in `docker-compose.deploy.yml`; the 8080 entries in the CORS settings; the unused `VITE_WS_URL` variables; `/ws/` blocks in `docker/nginx/conf.d/default.conf` and `nginx/default.conf` (they now reach nothing).

## 8. Demo readiness

- **The fixes are live** on the rebuilt 8180 stack (section 9).
- **Before the demo:** run `scripts/demo/healthcheck.sh`; sign in as the account that uploaded the Rudul Sah judgment (uploads are private to their uploader); click through the Events tab with the questions in section 3; ask one chat question with verification on and one with it off.
- **Do not claim** lawyer validation, complete detection of dissents and submissions, or a green CI.

## 9. Release record (2026-12-10)

### Local commits on `main` (not pushed)

| Commit | Content |
|---|---|
| `0199f3a` | chore(privacy): untrack 4 private files; ignore private material |
| `19dd869` | fix(temporal): actor attribution, date conflicts (P0-2, P1-14..17, P1-19) |
| `3c1e2a6` | fix(verification): dissent/argument never supports "the Court held" (P0-3) |
| `2bc2a6d` | fix(security): per-account login limits; WebSocket chat unmounted (P1-1, P1-4) |
| `a96c5df` | fix(ui): verification details hidden while "Show verification" is off (P1-20) |
| `c8c4fcc` | fix(ops): port 8180 in launcher and health check; CI lint split (P1-2, P1-3) |
| `efcfc19` | fix(lint): 2 unused imports, `text` shadowing |
| `3a9d079` | docs: overclaims corrected, port 8180, held-out results, audit (P1-2, P1-21, P1-23) |

### Docker rebuild

- Command: the launcher with `rebuild` (`docker compose -p chronolegal -f docker-compose.deploy.yml up -d --build --wait`). No volumes removed, no images pruned. Rollback tags `chronolegal-backend:pre-remediation` and `chronolegal-web:pre-remediation` were kept.
- New images: backend 2026-12-10T18:11:09Z, web 18:11:39Z. Backend, web and redis containers healthy; no error lines in the backend or web logs after start.
- `scripts/demo/healthcheck.sh`: **READY, all checks passed** (containers, `/health` through nginx, Funnel to 127.0.0.1:8180, public `/health` 200, CORS preflight for the Vercel frontend, frontend bundle).

### Checks on the live stack

| Check | Result |
|---|---|
| Frontend index on :8180, `/health` through nginx | Pass |
| `/ws/chat` no longer reaches the backend (served the SPA) | Pass |
| Login and `auth/me` (test account) | Pass |
| Served bundle contains the verification toggle and speaker-issue line | Pass |
| P0 temporal questions on the real Rudul Sah judgment, run inside the backend container through the same code path as `POST /temporal/{id}/query` (`get_or_build` + `answer_question`, auth layer excluded) | **7/7 pass**: graph `rule-1.4` / case graph v2 (18 events); release → `answered_not_a_court`, Law Department of the Government of Bihar; "who directed" → not a court; decided by Supreme Court of India; 30.8.68 → release 5160 days with the same-act note; "before the acquittal?" → undetermined; acquittal → `same_act_two_dates` |
| User isolation: the test account (not the uploader) on the Rudul Sah judgment | 404 for the case, its passages, graph and temporal query; 401 without a token |
| Chat as the test account | Declined: "The uploaded legal corpus does not contain sufficient evidence to answer this question", 0 citations |

All 5 judgments in the database are private uploads by 2 accounts, and `PUBLIC_UPLOADER_IDS` is empty, so the test account can read none of them. This is the access rule working as designed. Consequence: **chat answers with citations and the verification record were not exercised over HTTP on the live stack**; that needs a signed-in check by the uploading account (manual).

`/api/v1/health` returns 404: the health route is `/health` only. This was an error in the check script, not a defect.

### Final boundary check

No push, merge, pull request, force-push or history rewrite. Branch unchanged (`main`). Repository visibility unchanged. Tailscale configuration unchanged. No volumes or images deleted. `.env` / `.env.neon` not opened. Contact email in `LegalPage.tsx` unchanged.
