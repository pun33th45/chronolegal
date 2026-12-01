# Test Report

Run on 2026-12-01, Windows 11, Python 3.13.5 (backend `.venv`), Node (frontend), branch
`feature/temporal-evidence`.

## Summary

| Suite | Before the upgrade | After | New tests |
|---|---|---|---|
| Backend unit (`pytest tests/unit`) | 593 passed, 18 skipped | **707 passed, 18 skipped, 0 failed** | 114 |
| Frontend (`vitest run`) | 191 passed | **201 passed, 0 failed** | 10 |
| Frontend type-check (`tsc --noEmit`) | clean | clean | — |
| Frontend lint (ESLint, changed files) | — | clean | — |
| Frontend production build (`vite build`) | — | builds (pre-existing chunk-size warning) | — |

The 18 skipped backend tests need an isolated PostgreSQL test database
(`CHRONOLEGAL_TEST_DATABASE=1`); they were skipped before the upgrade as well and were not run,
because the configured database is a shared Supabase instance.

## How to run

```bash
cd backend && .venv/Scripts/python -m pytest tests/unit -q          # all backend unit tests
cd backend && .venv/Scripts/python -m pytest tests/unit/test_temporal_extraction.py tests/unit/test_temporal_reasoning.py \
    tests/unit/test_claim_verification.py tests/unit/test_research_pipeline.py tests/unit/test_research_eval.py -q
cd frontend && npx vitest run && npx tsc --noEmit
```

Unit tests run with the research extensions **off by default** (`tests/unit/conftest.py`) so the
existing tests keep testing the baseline pipeline; the new tests turn them on explicitly. Unit
tests never load or download the NLI model (a deterministic fake scorer is used) and write graphs
only to a temporary directory.

## Coverage of the required test areas

| Required area | Tests |
|---|---|
| Event extraction | `test_temporal_extraction.py`: types, dates, source passages, entities, case-number years, judgment-date header, real Arnesh Kumar fixture |
| Missing dates | `test_dates_are_never_invented`, `test_missing_dates_give_null_with_explicit_precision`, `test_gap_with_undated_event_is_not_computed` |
| Uncertain temporal expressions | `test_approximate_month_keeps_month_precision`, `test_two_digit_year_is_flagged`, `test_imprecise_dates_give_no_relation`, `test_no_exact_gap_for_imprecise_dates`, citation/statute years excluded |
| Temporal relation classification | `test_interval_relations` (6 relation types), `test_cue_points_at_the_named_earlier_event` |
| Chronological ordering | `test_before`, `test_after_is_chronological`, `test_between`, `test_sequence_separates_undated_events`, frontend layout tests |
| Contradictory relationships | `test_cue_contradicting_dates_is_reported_not_resolved`, `test_cycle_in_stated_order_is_detected`, `test_conflicting_judgment_dates_are_reported`, `test_procedural_event_after_judgment_is_flagged`, `test_contradictions_are_surfaced_with_the_answer` |
| Time-gap calculation | `test_exact_gap_for_day_precise_dates` (36 days, 1 m 5 d), `test_no_exact_gap_for_imprecise_dates` |
| Claim extraction | `test_claims_split_sentences_and_record_citations`, semicolon splitting, meta/heading/question filtering, `【n】` markers |
| Evidence matching | `test_key_facts_require_dates_inside_the_claims_date`, `test_numbers_and_provisions`, `test_supported_claim` (document reference) |
| Unsupported claims | `test_wrong_date_is_unsupported_even_with_a_citation`, `test_fabricated_claim_is_unsupported`, `test_answer_correction_removes_unsupported_and_keeps_supported`, `test_all_unsupported_becomes_insufficient_evidence` |
| Citation correctness | `test_wrong_date_is_unsupported_even_with_a_citation` (`citation_correct=False`), `test_citation_to_a_missing_passage_is_reported`, `test_uncited_claim_has_no_citation_verdict` |
| Unanswerable questions | `test_unanswerable_anchor`, `test_anchor_with_a_conflicting_date_does_not_match`, `test_unanswerable_temporal_question_still_refuses` (pipeline gate) |
| Pipeline integration | `test_research_pipeline.py`: computed gap survives verification, event passages + analysis in the prompt, gate opened by graph evidence, unsupported claims removed, features-off = baseline, graph-only ablation, stream event order, chat endpoint saves the verified answer + metadata, `MessageRead.analysis` |
| Existing functionality | all 593 pre-existing backend tests and 191 frontend tests still pass unchanged, except two assertions extended for the new nDCG metric (`test_retrieval_benchmark.py`) |
| Evaluation code | `test_research_eval.py`: P/R/F1, macro-F1, alignment rules, nDCG, synthetic gold relations, deterministic generation, automatic answer scoring, gold-file consistency and DRAFT status |
| UI | `features/temporal/temporal.test.tsx`: graph layout (chronological columns, cue placement, undated lane), temporal answer view (gap, not-found, bounds), verification panel (status counts, per-claim evidence, draft toggle) |

## Live (non-mocked) checks performed

* Event extraction and graph building on all six indexed judgments (0.05–0.7 s each).
* Temporal reasoning on real judgments (e.g. Rudul Sah acquittal → release = 5,248 days).
* NLI verification on real passages (wrong date → contradiction 0.993 → UNSUPPORTED).
* End-to-end `RAGPipeline.run` with real LegalBERT, Chroma, cross-encoder, Groq LLM, graph and
  NLI for 18 questions × 3 configurations (see `EVALUATION_REPORT.md`).

## Not tested (pending)

* The HTTP endpoints against a running server and the UI in a browser: this needs a signed-in
  user, and no account was created in the shared database. See `IMPLEMENTATION_STATUS.md` for the
  manual check list.
* Database integration tests (need an isolated test database).
