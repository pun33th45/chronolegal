# Reviewing the 166 gold labels: a manageable workflow

**For:** the project author, reviewing alone.

This review does **not** block the demo or the submission. Whatever is done
by the deadline is reported exactly as it is.

## What already exists

The review package is `benchmark_results/human_review_2026-12-01/`. It has
5 CSVs, a tracking sheet, the 4 judgments as PDF and TXT, and a guide. Its
importer (with 33 tests) rejects a whole import if anything is wrong, keeps
every AI label in `ai_draft_original`, backs up the gold files with hashes,
supports `--dry-run`, and never counts `uncertain` as reviewed.

**Important about the package's guide:** `REVIEWER_GUIDE.md` was written for
"the independent reviewer". You are the project author, so your review is
**not independent**. Every report must say "reviewed by the project author
(not independent)". The import itself works the same way.

## How to mark a row

| Your judgement | Fill in `verdict` | `correction` | `notes` |
|---|---|---|---|
| The label is right (the text clearly supports it) | `correct` | (empty) | optional |
| The label is wrong and you know the right value | `incorrect` | e.g. `gold=PARTIALLY_SUPPORTED`, `date=1968-06-03`, `relation=AFTER` | why |
| You can't tell, or the text is ambiguous | `uncertain` | (empty) | start with `AMBIGUOUS:` or `CORRECTION:` plus your reasoning |
| Not reviewed | leave empty | (empty) | (empty) |

- **Claims** (supported / partial / unsupported / uncertain): if you agree
  with `gold_label`, enter `correct`. If you think it is a different one of
  the three, enter `incorrect` with `gold=<SUPPORTED|PARTIALLY_SUPPORTED|UNSUPPORTED>`.
  If you can't decide, enter `uncertain`.
- **Reviewer identity and date:** in `tracking/review_tracking.csv`, enter
  your name and the date you checked each row. Use the same name you will
  give to `--reviewer`.
- **Disclosure:** you can see the AI label (and, for claims, the
  `construction` column) while reviewing, so the review is not blind. Say so
  in the report.

## Order of work (most valuable first)

| Batch | Rows | Why first | Estimated time |
|---|---|---|---|
| 1. Held-out Hussainara (events, relations, temporal) | 18 | The only held-out data; it decides the honesty of the generalisation claim | ~1.5 h incl. reading the judgment |
| 2. Claims (all) | 39 | Backs the verification result quoted in the submission | ~2 h |
| 3. Rudul Sah events and relations | 32 | The demo judgment | ~1.5 h |
| 4. D.K. Basu events, relations, temporal | 29 | | ~1.5 h |
| 5. Arnesh events, relations, temporal | 21 | | ~1 h |
| 6. Rudul temporal + all end-to-end | 27 | Overlaps temporal QA; least new information | ~1.5 h |

- **Minimum honest scope:** batches 1 and 2 (57 rows).
- **Full review:** about 9–11 hours.
- **Pace if you aim for the full review by 13 December:** about 20–25 rows a
  day for 8 days. If time is short, stop after any batch: partial results are
  reported as partial.

## Importing (only after you approve it)

From `backend/`, on your machine:

```bash
python scripts/run_research_eval.py review-import --out ../benchmark_results/human_review_2026-12-01 --reviewer "Your Name" --dry-run
# read every proposed change, then:
python scripts/run_research_eval.py review-import --out ../benchmark_results/human_review_2026-12-01 --reviewer "Your Name"
```

- The import writes the gold files in `backend/benchmarks/research/data/`,
  with a backup in `gold_backups/`. Don't run an evaluation at the same time.
- After importing, re-run the deterministic evaluations into a **new** folder
  and report them alongside (not instead of) the AI-label results.

## What to report

| Item | Example |
|---|---|
| Reviewer | project author (not independent) |
| Dates | first and last review dates |
| Counts per file | confirmed / corrected / uncertain / unreviewed |
| Effect | the results on reviewed labels next to the AI-draft results |

If nothing is reviewed by submission, say "AI-drafted labels; human review in
progress".
