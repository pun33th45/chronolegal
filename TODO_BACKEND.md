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

## B. Data the UI would use but the backend does not provide (UI works around or hides it)

| # | Need | Current workaround in the UI | Suggested backend change |
|---|---|---|---|
| B1 | **Side-effect-free read of the temporal graph.** `GET /temporal/{case}/graph` extracts and stores a graph when none is cached. | The case-page tab count and the Ctrl+K palette only read graphs already in the client cache (never fetch). Opening the Events tab is still the only trigger. | `GET …/graph?create=false` → 404 when not built, or a cheap `GET …/graph/stats`. |
| B2 | **Stable event IDs across re-extraction.** IDs are positional (`E001…`). | "View in graph" links carry `?highlight=E004,E005`; after a re-extract they may point at other events. The re-extract dialog warns about this. | Derive IDs from content (e.g. hash of chunk id + sentence offset + type), or store an `extraction_id` in the chat analysis and compare. |
| B3 | **Explicit answer kind.** Factual / temporal / unanswerable. | Inferred: temporal = `analysis.temporal` answered; unanswerable = the answer text matches the fixed refusal phrases in `verifier._INSUFFICIENT` / the evidence gate (`answerModel.ts`, `INSUFFICIENT_RE`). Wording changes in the backend would break detection. | Add `analysis.answer_kind: "factual" \| "temporal" \| "unanswerable"` to the stream's `done` event and the saved message. |
| B4 | **Clean answer text.** The verifier writes `*(only partly supported…)*` and `*Evidence check: …*` into `verified_answer`, which is saved as `message.content`. | The UI rebuilds the display answer from `original_answer` + claim spans and strips the exact phrases for older messages (`stripVerificationText`). | Keep `content` clean (or store the marker-free text separately); the record already carries per-claim status. |
| B5 | **Structured bench with designation** (A2). | Names only; "(CJ)" cannot be shown. | `bench: [{ name, designation }]`. |
| B6 | **Event-level contradictions on real cases.** UI support exists (red ring, banner, drawer note), but no stored case currently has contradictions, so it is covered by tests only. | — | None needed; listed so reviewers know it is untested on live data. |
| B7 | **Full passage in the citation event.** `citation.content` is cut at 500 characters. | The evidence panel fetches `GET /cases/{id}/passages/{n}` for the full text. | Optional: include `chunk_index` explicitly in `Citation` (now parsed from `chunk_id`). |
