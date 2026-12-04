# TODO — backend items found during the UI revamp

Items the redesigned UI would use but the backend does not (yet) provide, and backend
behaviour changes made on the `ui-revamp` branch that need follow-up.

## A. Behaviour changes made on this branch (need follow-up)

### A1. Claim extraction: markdown tables (commit `63ec3a6`) — **re-run verification metrics**

`app/services/verification/claims.py` + `verifier.py`:

- Table header rows and `|---|` rows are no longer claims; each data row is one claim
  (`block: "table_row"`), previously split into sentence claims.
- `correct_answer()` keeps tables valid (partial marker inside the last cell; unsupported row removed whole).

This changes Module 3 output for any answer that contains a markdown table: claim counts, support rate,
unsupported rate, citation correctness, and the corrected answer text.

| Evaluation code | Affected? | Why |
|---|---|---|
| `backend/scripts/run_research_eval.py ablation` → `benchmarks/research/ablation.py` (C4, C5 verified configurations) | **Yes — re-run** | Runs `verify_answer()` on generated answers through the RAG pipeline. The recorded final run (`benchmark_results/research_2026-12-01_final/ablation_eval.json`) contains **no** markdown tables, so its numbers should be reproduced unchanged — but that must be confirmed by a re-run, not assumed (LLM output varies between runs). |
| `backend/scripts/run_research_eval.py report` → `benchmarks/research/report.py` | **Yes — regenerate** after the ablation re-run | Renders the ablation/verification tables and charts from the JSON outputs. |
| `backend/scripts/run_research_eval.py verification` → `benchmarks/research/eval_verification.py` (39 gold claims) | No | Builds each gold claim with `Claim(...)` directly and calls `verify_claims()`; it never calls `extract_claims()` or `correct_answer()`. |
| `benchmarks/research/audit_labels.py` | No | Uses only `key_facts` / `fact_coverage`. |
| `benchmarks/suites/*` (answer_quality, robustness, ablation suites) | No (verification not invoked) | They do not import the verification module. |
| Previously reported numbers in `EVALUATION_REPORT.md` §5 / `RESULTS.md` (ablation C4/C5 support rate, unsupported rate, citation correctness, accuracy) | **Mark as "pre-fix" until re-run** | — |

### A2. Judge names (commit `985c632`)

`normalize_judges()` now re-parses Indian Kanoon "SURNAME, GIVEN (J)" bench lines. Because the case
response schema applies it on every read, the 2 already-stored affected cases display correctly with
no database write. **Not covered:** endpoints that read `legal_cases.judges` straight from SQL without the
schema — `CaseService.get_distinct_judges()` (filter dropdown) and `AnalyticsService.get_top_judges()` —
still see the raw stored fragments for those 2 cases. Fix: either normalise in those queries' Python
post-processing, or run a one-off, reviewed backfill of `legal_cases.judges` (not done: production DB).

The bench designation (CJ) is stripped by design (`clean_judge_name`), so the UI cannot show
"Y.V. Chandrachud (CJ)". To show it, the API would need a structured field, e.g.
`bench: [{name, designation}]`.
