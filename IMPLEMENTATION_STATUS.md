# Implementation Status

Last updated: 2026-12-01. Branch `feature/temporal-evidence` (from snapshot `f367917` on
`snapshot/pre-temporal-upgrade`, which preserves the previously uncommitted work of `main-sync`).
Nothing has been pushed.

## Completed (implemented, tested, integrated)

| Module | State | Evidence |
|---|---|---|
| A. Event extraction + temporal knowledge graph | done | `app/services/temporal/*`; 41 unit tests; runs on all 6 indexed judgments; Events & Graph tab |
| B. Temporal reasoning | done | `temporal/reasoning.py`; 25 unit tests; integrated in chat (prompt + citations + gate) and `/temporal/{id}/query` |
| C. Claim-level verification | done | `app/services/verification/*`; 21 unit tests; NLI model verified on real passages; chat panel; `/verify/` |
| D. Integration | done | `rag_pipeline.py` (`PipelineFeatures`), `chat.py` (persistence in `messages.metadata`), routers, upload + delete hooks, NLI warm-up; 9 integration tests |
| Frontend | done | Events & Graph tab, temporal answer view, verification panel, stream handling; 10 tests; type-check/lint/build clean |
| Evaluation framework | done | `benchmarks/research/*`, `scripts/run_research_eval.py`; dense baseline + nDCG in the retrieval benchmark; 16 tests |
| Experiments | run | retrieval baselines, temporal (real + synthetic), verification (NLI vs lexical), 5-config ablation — see `EVALUATION_REPORT.md` |
| Documentation | done | PROJECT_ANALYSIS, IMPLEMENTATION_PLAN, ARCHITECTURE, API_DOCUMENTATION, DATASET_DOCUMENTATION, EVALUATION_REPORT, TEST_REPORT, README section |

## Files added

Backend: `app/services/temporal/{__init__,sentences,temporal_expressions,event_extractor,relations,knowledge_graph,store,reasoning}.py`,
`app/services/verification/{__init__,claims,nli,verifier}.py`, `app/api/v1/endpoints/{temporal,verification}.py`,
`benchmarks/research/*` (+ `data/*.json`), `scripts/run_research_eval.py`,
tests `test_temporal_extraction.py`, `test_temporal_reasoning.py`, `test_claim_verification.py`,
`test_research_pipeline.py`, `test_research_eval.py`.
Frontend: `features/temporal/{layout.ts,TemporalGraph.tsx,TemporalAnswerView.tsx,EventsPanel.tsx,temporal.test.tsx}`,
`components/chat/VerificationPanel.tsx`.

## Files modified

`app/services/ai/rag_pipeline.py`, `app/api/v1/endpoints/{chat,cases}.py`, `app/api/v1/router.py`,
`app/schemas/{chat,conversation}.py`, `app/services/legal/conversation_service.py`,
`app/services/ai/document_processor.py`, `app/core/config.py`, `app/main.py`, `requirements.txt`
(`networkx>=3.2`), `benchmarks/retrieval/{metrics,runner,systems}.py`, `scripts/run_retrieval_benchmark.py`,
`tests/unit/{conftest,test_retrieval_benchmark}.py`, `.gitignore` (`backend/temporal_data/`),
frontend `pages/{ChatPage,CaseViewerPage}.tsx`, `services/api.ts`, `types/index.ts`, `README.md`.

## Dependencies added

* `networkx>=3.2` (was already installed transitively; now declared).
* Model download (no new package): `cross-encoder/nli-deberta-v3-small` via sentence-transformers
  (~350 MB, Hugging Face cache) on first use. Without network, verification falls back to the
  lexical method and labels its output `method: "lexical"`.

## Errors encountered and resolved

* Heredoc shell quoting corrupted `\b` in regexes → fixed, files edited directly.
* NLI download appeared to hang in a background process → loaded fine in the foreground (~12 s).
* Existing stream test's fake service lacked a `metadata` kwarg → metadata passed only when present.
* In-app benchmark API rejects unknown systems → `dense` offered by the CLI only.
* Per-question CSV crashed for systems without candidate recall → union of metric keys.
* Evaluation run 1 exposed extractor/reasoning bugs (EVALUATION_REPORT §2) → fixed; run-1 numbers kept.
* Ablation run 1: verification removed correct computed durations → the temporal analysis is now verification evidence (doc 0); scorer whitespace bug fixed; both runs reported.
* The configured LLM cites as `【n】` → verifier accepts both forms (pre-existing app issue documented).

## Remaining tasks / exact next steps

1. **Human review of the gold files** (`backend/benchmarks/research/data/*.json`): correct entries,
   set `reviewed_by`, then re-run `python scripts/run_research_eval.py temporal|verification|ablation|report --out ../benchmark_results/<new run>`.
2. **Manual UI walkthrough** with a real account (not done: no account was created in the shared DB):
   upload a judgment → open it → *Events & Graph* tab → click events → ask a temporal question →
   Research Chat (case-scoped) → ask "How long between X and Y?" → check the temporal card and the
   claim-level evidence panel; reload the conversation and check both panels persist.
3. Optional: normalise `【n】` citation markers to `[n]` after generation so the existing
   `_strip_invalid_citations` and citation UI handle them (changes baseline output, so left out).
4. Optional improvements identified in the evaluation: a date-slot conflict rule in the verifier
   (wrong-year claims entailed by NLI), entity-role checks, cue resolution for notices issued by an
   order, LLM-assisted extraction with verbatim-quote grounding for recall on unusual phrasing.
5. Merge `feature/temporal-evidence` after review (no push was made).
