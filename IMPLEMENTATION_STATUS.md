# Implementation Status

Last updated: 2026-12-01 23:10, second release-check pass. Nothing has been pushed or merged; no shared data was modified. Owner decision: no merge/push until the browser walkthrough passes and the final ablation completes.

## Release checklist (2026-12-01 23:10, branch `feature/temporal-evidence` @ `be0b826`)

| # | Check | Status | Evidence / next action |
|---|---|---|---|
| 1 | Starting state | PASS | On `feature/temporal-evidence`; tracked tree clean; untracked = pre-existing result/competition folders + regenerable `temporal_graphs` caches |
| 2 | Supabase connection | **BLOCKED (owner action; re-checked 22:55, still unresolvable, owner has not checked the dashboard yet)** | Pooler: "tenant/user postgres.gfnmuqnsixnrvcsowfxz not found"; `gfnmuqnsixnrvcsowfxz.supabase.co` does not exist in DNS (local and 8.8.8.8) - most consistent with a deleted project or an outdated project reference. Owner checks the Supabase dashboard; credentials not changed |
| 3 | Backend startup | BLOCKED by 2 | Fails at the first DB connection; nothing read or written |
| 4 | Frontend startup | BLOCKED by 3 | Not started (needs the backend for login) |
| 5 | Live browser walkthrough | BLOCKED by 2-4 | No browser result recorded. Upload step replaced by an existing judgment (owner decision); chat steps after the Groq quota resets |
| 6 | Snapshot `f367917` review | PASS - retained | Re-scanned: 87 files, no secrets/credentials/absolute paths (one keyword hit is prose); covered by the passing suites; Tailscale Funnel URL already public on `origin/main`; benchmark-setup differences vs the latency reports now documented with a controlled check (EVALUATION_REPORT section 2) |
| 7 | Final end-to-end ablation | **PENDING (Groq quota)** | 198,445 / 200,000 daily tokens used at 22:34; retry after ~22:40 on 2026-12-02. Resume refuses mixed code versions and reports completeness (18 expected) |
| 8 | Human review of labels | PACKAGE READY, review not started | `benchmark_results/human_review_2026-12-01/` (166 items, README, `review-import`) |
| 9 | Git integration (prepared, not executed) | PASS | `origin/main` = `main-sync` = `4358775` (re-checked with `ls-remote` 23:05, unchanged); feature 0 behind / 10 ahead -> fast-forward; `f367917` and `c9eea58` included; 142 added / 53 modified / 0 deleted; no env/secret/temp files; local `main` excluded |
| 9b | Merge / GitHub push | PENDING (owner decision: wait for rows 5 and 7) | Commands in 'Branches' below |
| 10 | Automated tests | PASS | re-run 23:00: backend 739 passed / 18 skipped; frontend 210 passed; tsc, eslint, build clean |

## Branches

* `snapshot/pre-temporal-upgrade` -> `f367917`: the previously uncommitted `main-sync` work, preserved.
* `feature/temporal-evidence`: the snapshot plus the research commits. Publishing destination is `origin/main`
  (the upstream of `main-sync`; there is no `main-sync` branch on the remote).
* **Local `main` (`ecc934d`) shares no history with this work.** Do not merge into it.
* Prepared commands (run only after owner approval):
  `git switch main-sync && git merge --ff-only feature/temporal-evidence && git push origin main-sync:main`
* Do not commit while a final-ablation checkpoint exists: resuming is refused across commits by design.

## Remaining issues (ordered)

1. Restore or re-point the Supabase database (owner), then run the live walkthrough (checklist row 5).
2. Run the final ablation after the Groq quota resets:
   `python scripts/run_research_eval.py ablation --out ../benchmark_results/research_2026-12-01_final`
   then `... report`, and update EVALUATION_REPORT section 5 only if all 18 questions complete.
3. Human review of the labels (package above).
4. Extractor generalisation: held-out (Hussainara Khatoon) event extraction F1 **0.31** vs 0.935 on the
   development judgments; one misattributed date. Preliminary, not human-validated.
5. Verifier: entity swaps not detected; a wrong year entailed by NLI only becomes PARTIAL.

## Dependencies

`networkx>=3.2` (declared; was transitive). Model `cross-encoder/nli-deberta-v3-small` is downloaded from
Hugging Face on first use (~350 MB). Without it, verification falls back to the lexical method and says so.

## Files

* Added — backend:
  * `app/services/temporal/*`
  * `app/services/verification/{claims,nli,verifier,derived}.py`
  * `app/services/ai/citations.py`
  * `app/api/v1/endpoints/{temporal,verification}.py`
  * `benchmarks/research/*` (incl. `data/heldout_gold.json`, `audit_labels.py`)
  * `scripts/run_research_eval.py`
  * 8 test modules
* Added — frontend:
  * `features/temporal/*` (incl. fixtures and integration tests)
  * `components/chat/VerificationPanel.tsx`
  * `lib/citations.test.ts`
* Modified — backend:
  * `rag_pipeline.py`, `llm_provider.py`, `document_processor.py`
  * `chat.py`, `cases.py`, `router.py`
  * schemas, `conversation_service.py`, `config.py`, `main.py`, `requirements.txt`
  * the retrieval benchmark (dense system, nDCG)
  * `tests/unit/conftest.py`, `test_retrieval_benchmark.py`
* Modified — frontend:
  * `ChatPage`, `CaseViewerPage`, `ComparePage`
  * `services/api.ts`, `types/index.ts`, `lib/citations.ts`
* Modified — repo root: `README.md`, `.gitignore`.
* **No files deleted.**

## Errors encountered (resolved)

* Shell heredocs corrupted regex escapes; the affected files were fixed.
* The NLI download looked hung in the background; it loaded in about 12 s in the foreground.
* Stream test fake lacked a `metadata` kwarg; it is now passed only when present.
* The in-app benchmark API rejected `dense`; it is now offered by the CLI only.
* The per-question CSV crashed for systems without a candidate set.
* Run-1 extractor and reasoning bugs were fixed; run-1 numbers are kept.
* `gpt-oss` cites as `【n】`; it is now normalised.
* Verification removed correct computed durations; derived-claim recomputation was added.
* The ablation scorer missed non-breaking spaces; the scorer was fixed and run 1 rescored.
* The final ablation hit the Groq daily quota; it is now checkpointed and resumable, and the result is pending.
