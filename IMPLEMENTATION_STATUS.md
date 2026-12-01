# Implementation Status

Last updated: 2026-12-01, after the final QA pass. Nothing has been pushed or merged.

## Branches

* `snapshot/pre-temporal-upgrade` → `f367917`: the previously uncommitted `main-sync` work, preserved.
* `feature/temporal-evidence`: the snapshot plus 7 commits. `origin/main` and `main-sync` (`4358775`) are
  ancestors, so the branch **fast-forwards** onto them.
* **Local `main` (`ecc934d`) shares no history with this work** (a separate "Initial commit" lineage).
  Merging into it conflicts everywhere. Merge into `main-sync` / `origin/main` instead, or ask why local
  `main` diverged.

## Status by area

| Area | Status | Verified by |
|---|---|---|
| A. Event extraction + temporal graph | implemented, integrated (upload, Events tab, API) | unit, HTTP, page tests; runs on all 6 judgments. **Generalisation is weak on unseen phrasing**: held-out F1 0.31 (EVALUATION_REPORT §3) |
| B. Temporal reasoning | implemented, integrated (chat prompt + citations + gate, `/temporal/query`) | unit, pipeline, HTTP, page tests |
| C. Claim verification | implemented, integrated (chat panel, `/verify`); derived-claim recomputation added | unit, pipeline, HTTP, page tests |
| Citation normalisation (`【n】` → `[n]`) | done, backend and frontend | unit + page tests |
| UI: Events & Graph, temporal answers, claim panel, persistence after reload | implemented | page-level tests with real backend payloads; **not yet checked in a browser** |
| Evaluation framework, label audit, held-out set, provenance | done | `research_2026-12-01_final/` |
| End-to-end ablation on the final code | **pending** — Groq daily token quota exhausted; the run is resumable | — |
| Human validation of gold labels | **not done** | — |

## Remaining issues (ordered)

1. **Human review** of `backend/benchmarks/research/data/*.json`: confirm or correct the labels and the listed
   judgement calls, set `reviewed_by`, then re-run the evaluation.
2. **Final ablation**: re-run when the Groq quota allows (about 190k tokens; resumes from
   `ablation_checkpoint.json`): `python scripts/run_research_eval.py ablation --out ../benchmark_results/research_2026-12-01_final`.
   Then run `... report`.
3. **Manual browser walkthrough** with a real account:
   1. Upload a judgment.
   2. Open its *Events & Graph* tab, click events, check the passages, then ask a temporal question.
   3. Ask a case-scoped Research Chat question ("How long between X and Y?").
   4. Check the temporal card, the claim panel and the computed-claim line, and that citations read `[n]`.
   5. Reload: both panels should persist.
   6. Run Compare on two judgments: both must be cited.
4. **Extractor recall on unseen phrasing** (held-out): non-appearance hearings, "proceed to hear on",
   newspaper "issues … dated", and date misattribution across clauses. Options: more triggers validated on new
   held-out data, or LLM-assisted extraction with verbatim-quote grounding.
5. **Verifier**: entity swaps are not detected; a wrong year entailed by NLI only becomes PARTIAL.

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
