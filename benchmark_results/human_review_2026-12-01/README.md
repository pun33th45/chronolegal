# Human review of ChronoLegal gold labels

Written for: the person reviewing the benchmark labels (law student or legal researcher; no programming needed).

All labels in this package were drafted by an AI assistant and **have not been checked by a person**.
Until they are, every ChronoLegal research result is preliminary. Your review decides which labels are kept.

## What to do

Open each CSV in Excel, LibreOffice or Google Sheets (import as UTF-8). Each row is one label, with the
judgment text it is based on. Fill the last three columns:

| Column | What to write |
|---|---|
| `verdict` | `correct`, `incorrect` or `uncertain` |
| `correction` | Only when `incorrect`: the fixed value(s) as `field=value; field=value`, e.g. `date=1983-04-17; precision=day`, `relation=UNDETERMINED`, `gold=PARTIALLY_SUPPORTED`. Leave empty if you can't say what is right. |
| `notes` | Anything worth recording, especially for `uncertain` |

Leave `verdict` empty for rows you did not review; they stay unreviewed.

| File | Rows | What is being checked |
|---|---|---|
| `1_events.csv` | 44 | Is this a real event **of this case** (not legal discussion, not a cited precedent)? Is the type right? Is the date exactly what the text states, at the right precision (day / month / year / unknown)? Is the quote in the passage? |
| `2_relations.csv` | 39 | Does the text (dates or wording) establish that event A is BEFORE / AFTER / SIMULTANEOUS with event B, or is the order truly UNDETERMINED? |
| `3_temporal_questions.csv` | 26 | Is the expected answer what a careful reader would give from the judgment alone? For lists, are any events missing or extra? |
| `4_claims.csv` | 39 | Do the passages fully support (SUPPORTED), partly support (PARTIALLY_SUPPORTED) or fail to establish (UNSUPPORTED) the claim? |
| `5_end_to_end_questions.csv` | 18 | Are the expected facts correct and stated in the judgment? Should "unanswerable" questions really be unanswerable? |

Rows marked `held-out` (Hussainara Khatoon) are the only labels written before the system's output on that
judgment was seen. Please be especially careful with them: they carry the generalisation result (event extraction F1 0.31).

### Judgement calls to decide explicitly

- **Case-number years as filing dates** (R2, D2, A1, A2): "Writ Petition No. 1987 of 1982" is treated as filed in 1982.
- **Adjourned-to hearings as events** (R16, H6): a hearing that was scheduled, not yet held, is counted as an event.
- **"Leave granted." as APPEAL_FILED** (A4).
- **Several days collapsed into one month** (D4, H4): "dated 20, 21 and 22 of July, 1986" becomes July 1986.
- **"Writ Petition No. 57 of 1979" missing from the held-out set** (Hussainara). Under the guideline above it is an event, but it was not annotated; add it in `notes` if you agree.

## Recording the review

Save the CSVs in this folder, then run (from `backend/`):

```
python scripts/run_research_eval.py review-import --out ../benchmark_results/human_review_2026-12-01 --reviewer "Your Name"
```

This records every verdict with your name and the date in the gold files and in `review_log.json`. It changes a
label **only** where you marked it `incorrect` and gave a correction, and logs the old and new values. Nothing is
changed from model output.

A label file is marked `HUMAN-REVIEWED` only when every row in it has a verdict. Re-run the evaluation afterwards;
the report will then distinguish human-reviewed from preliminary results.
