# ChronoLegal: project completion status (5 Dec 2026)

Branch `ui-revamp`. Nothing has been pushed or merged. This file is not committed yet.

**Status update (10 Dec 2026):** the header above is stale. This file and the work it describes are now committed and pushed on `main` in `1ee3bf1` (2026-12-09). Tests per the 2026-12-09 audit run (`docs/research-readiness/FINAL_PRE_RELEASE_AUDIT.md`): backend **1,201 passed, 58 skipped**; frontend **389 passed**. GitHub CI on `1ee3bf1` (run 48342018690) failed (backend black step; Compose frontend build), and is being repaired. The 5 Dec figures below are kept as the record of that day.

**Update, later on 5 Dec.** The full product plan is in `docs/PROJECT_MASTER_COMPLETION_PLAN.md`; the IEEE checklist is in `docs/IEEE_SUBMISSION_FINAL_CHECKLIST.md`.

Security workstream A1–A4 is implemented and **uncommitted, awaiting review**:
- a password change ends every other session, including an open chat websocket;
- per-user rate limits on LLM and upload routes;
- websocket active-user check;
- client IPs behind a proxy (`TRUSTED_PROXY_HOPS`; a forged `X-Forwarded-For` cannot change the key);
- `render.yaml` updated for Neon, Redis and persistent uploads (not deployed or verified).

A pre-commit review found and fixed three defects (unsafe uvicorn proxy trust, websocket not re-checked, a cache race on password change). Deploying this release signs every user out once.

Tests: backend 1,108 passed (34 skipped); DB-backed 39 passed (1 skipped); frontend 313 passed.

## 1. Completed

| Work | Commit | Report |
|---|---|---|
| Phase 1: per-user privacy isolation | in `c115f92` (earlier) | `docs/security/PHASE_1_PRIVACY_AUDIT.md` |
| Phase 1B: legacy chat privacy filter | `62bec11` | `docs/security/LEGACY_CHAT_HISTORY_AUDIT.md` §11 |
| Phase 2: case attribution, compensation retrieval, verification reasons | `a8d5b3e` | `docs/research/PHASE_2_ACCURACY.md`, `PHASE_2_LIVE_VALIDATION.md` |
| Phase 2b: order attribution, negation and "issued / made an order" follow-ups | `f73095e` | `docs/research/PHASE_2B_ORDER_ATTRIBUTION.md` |

**Tests** (5 Dec 2026, local only):

| Suite | Result |
|---|---|
| Backend unit + API | 1080 passed, 34 skipped |
| Phase 1B tests | 15 passed |
| Privacy (`-k "privacy or access or isolation or scope"`) | 96 passed |
| Phase 2 + 2b tests | 90 passed |
| Integration (local PostgreSQL 16 test DB) | 23 passed, 1 skipped (`pg_dump` not on PATH) |
| Phase 2 commit alone (exported tree) | 1008 passed, 34 skipped |
| Phase 2 + 2b commits alone | 1065 passed, 34 skipped |
| Frontend | 233 tests passed on 4 Dec; not re-run today |

**Known limitations** (documented, not being fixed):
- **F3:** correct "not ordered" sentences can be removed by the NLI step.
- **F4:** an allegation can be restated as fact, and an added explanation is not caught.
- The relevance gate is weak, and follow-up questions can drift.
- The temporal extractor does not generalise (held-out F1 0.31).
- All gold labels are AI-drafted, with 0 human-reviewed.

## 2. Remaining

1. **Final application check.** Run the `docs/demo-sprint/DEMO_READINESS.md` checklist once on the demo stack, including:
   - "Which judgment … and in which year?";
   - the Rudul Sah compensation question.

   Both were checked live only once each, after Phase 2/2b.
2. **Demo configuration.** With Phase 1 privacy, the library shows only your own uploads plus those of accounts in `PUBLIC_UPLOADER_IDS`. The demo stack must list the demo uploaders, or the demo must run from the uploader's account. This needs no code change.
3. **Documentation commit.** The file list awaits your approval (§5).
4. **Branch.** Push and merge `ui-revamp` after owner review (§6).
5. **Frontend working-tree changes** (11 files at the time of writing, still changing) are the owner's work in progress. They are untouched and not part of these commits.

## 3. Deployment blockers

Checked against the repository files today. No infrastructure was touched.

- **No production Redis.** `render.yaml` now expects `REDIS_URL` (uncommitted), but no Redis has been set up, and `docs/deployment.md` lists it as a gap. The refresh-token denylist fails closed, so users are signed out about every hour. `docker-compose.deploy.yml` (self-hosted) does include a Redis container.
- **Backend hosting.** `render.yaml` defines a paid `standard` web service, and its comments now describe Neon (uncommitted). Whether it is deployed and live was not verified. The demo and the competition form use a laptop stack, described as "Working Prototype".
- **Google OAuth on localhost.** Add `http://127.0.0.1:8765/api/v1/auth/google/callback` as an authorised redirect URI in Google Cloud Console. This is your action.
- **Supabase password rotation** is recommended, because it was once printed in a session transcript. Supabase cleanup also awaits your approval.

None of these blocks a laptop demo.

## 4. Documentation needing your input

**IEEE submission** (college nomination; submit by **14 Dec**), per `docs/demo-sprint/IEEE_SUBMISSION.md` §10. Not yet done:
- the nominator confirms eligibility and team size;
- nominee details;
- 2 or more endorsers, who write their own letters;
- the citation is chosen;
- the description is pasted and checked against the form's limits;
- figures exported;
- optional video;
- submission and confirmation.

**Competition form:** the personal items in `competition/work/missing_info.md` (section A), including a name conflict for one team member's hall ticket. These stay outside git.

**Labels:** if anyone reviews the gold labels, update the "AI-drafted, not human-reviewed" statements. Until then they stay as they are.

## 5. Proposed documentation commit (awaiting approval)

See the final report for the exact list. In short:
- **include:** `docs/demo-sprint/` (except `ENDORSER_BRIEFING.md`, pending your decision), `docs/security/`, `docs/project-stage-1/Literature_Review_Sources.md` and this file;
- **exclude:**
  - the Stage-I `.docx` / `.pdf`, which contain hall-ticket numbers and names;
  - `competition/`;
  - `docs/HANDOFF_CONTEXT.md`, which holds local paths and user ids;
  - `benchmark_results/` raw outputs;
  - `frontend/e2e/.results/`.

**Note (10 Dec 2026):** despite this exclusion list, the Stage-I `.docx` and `.pdf`, `docs/HANDOFF_CONTEXT.md` and `docs/demo-sprint/ENDORSER_BRIEFING.md` were included in commit `1ee3bf1` and are publicly visible on `origin/main`. Removal is an open owner decision (`FINAL_PRE_RELEASE_AUDIT.md`, P0-1).

## 6. Branch state

- `ui-revamp` is **56 commits ahead of `origin/main`, 0 behind**, so a fast-forward is possible.
- The "174 ahead" figure is against the local `main` branch, which shares **no history** with `ui-revamp`: it is a separate 2-commit "Initial commit" line.
- No secrets were found in any commit in the range. One status document records the Supabase project identifier; it is not a credential.

## 7. Shortest path to finish

1. Approve the documentation file list (§5); I commit it by explicit paths.
2. Owner reviews `origin/main..ui-revamp` (56 commits); you approve a push of `ui-revamp` as its own remote branch.
3. Set `PUBLIC_UPLOADER_IDS` on the demo stack; add the Google redirect URI.
4. Do one `DEMO_READINESS.md` run-through, with no more than 2 rehearsal LLM questions.
5. Fill in the competition personal details; send the IEEE material to the college nominator.
6. Merge into `main` via a reviewed PR after the demo, not before.
