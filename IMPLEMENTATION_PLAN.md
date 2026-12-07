# Implementation Plan — Temporal & Evidence-Grounded ChronoLegal

Status of every item is tracked in `IMPLEMENTATION_STATUS.md`.

## Principles

1. Extend, never replace: the hybrid retrieval → rerank → LLM pipeline is unchanged; new
   stages are inserted and individually switchable (`PipelineFeatures`).
2. No invented facts: events and dates come only from the judgment text (rule-based,
   deterministic); every event keeps its passage id and sentence; dates keep their precision.
3. No schema migration on the shared database: graphs are derived JSON files; chat analysis
   uses the existing `messages.metadata` JSONB column.
4. Honest evaluation: drafted gold data is labelled DRAFT; pre-fix numbers are kept; synthetic
   results are reported as a logic test, not as real-text accuracy.

## Work breakdown (priority order)

| # | Work | Files | Done when |
|---|---|---|---|
| P1 | Inspect, snapshot in Git, baseline tests | `PROJECT_ANALYSIS.md` | baseline suite green |
| P2 | **Module A** — temporal expressions, sentence splitter, rule-based event extractor (stitched passages, triggers, date assignment, cues, cited-precedent scoping, dedupe), relations + contradictions, NetworkX graph, JSON store | `app/services/temporal/*` | real judgments produce events with passages; unit tests |
| P3 | **Module B** — intent classification, anchor resolution, happens-before reasoning (dates + cues, SIMULTANEOUS groups), gaps with precision bounds | `temporal/reasoning.py` | before/after/between/order/gap/when/sequence answered from the graph |
| P4 | **Module C** — claim extraction, NLI + key-fact verification, statuses, citation correctness, answer correction | `app/services/verification/*` | unsupported claims removed, statuses + scores |
| P5 | Integration — `RAGPipeline.run/stream`, chat persistence, `/temporal`, `/verify`, upload hook, delete hook; UI tab + chat panels | endpoints, `rag_pipeline.py`, `chat.py`, frontend | stream emits `temporal`/`verification`; UI renders them |
| P6 | Tests — unit tests for all modules, integration tests of the pipeline/stream, frontend tests | `tests/unit/test_temporal_*`, `test_claim_verification.py`, `test_research_*`, `features/temporal/*.test.tsx` | all suites green |
| P7 | Evaluation — dense baseline + nDCG, event/relation/QA gold (draft), synthetic generator, verification set, 5-config ablation, report generator; documentation | `benchmarks/research/*`, `scripts/run_research_eval.py`, docs | results files + `EVALUATION_REPORT.md` |

## Simplest defensible choices (and why)

* **Rule-based extraction instead of an LLM/IE model** — deterministic, no rate limits, cannot
  hallucinate dates, every output traceable; recall on unseen phrasing is the known cost.
* **NLI cross-encoder (`nli-deberta-v3-small`) for verification** — a real entailment model,
  CPU-friendly (~0.3–0.7 s/claim), with a key-fact check because NLI models tolerate wrong dates.
* **File store for graphs** — derived data, rebuildable, no migration on a shared database.
