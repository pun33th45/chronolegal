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
| `correction` | **Required** when `incorrect`, not allowed otherwise: the fixed value(s) as `field=value; field=value`, e.g. `date=1983-04-17; precision=day`, `relation=UNDETERMINED`, `gold=PARTIALLY_SUPPORTED`. Field names per file are listed below. If you can't say what is right, choose `uncertain` instead and explain in `notes`. |
| `notes` | Anything worth recording, especially for `uncertain` |

Leave `verdict` empty for rows you did not review; they stay unreviewed.

`uncertain` is never counted as reviewed: a label marked `uncertain` stays out of the human-validated count until
someone confirms or corrects it. Full instructions for reviewers: [REVIEWER_GUIDE.md](REVIEWER_GUIDE.md).

### Correction fields

| File | Fields (`field=value`) | Notes |
|---|---|---|
| `1_events.csv` | `type`, `date`, `precision`, `chunk`, `text` | `passage` and `quoted_text` are accepted as aliases of `chunk` and `text`. `precision` is `day`/`month`/`year`/`unknown`; the date must match it (`unknown` needs `date=null`). |
| `2_relations.csv` | `relation`, `basis`, `evidence` | `relation` is `BEFORE`/`AFTER`/`SIMULTANEOUS`/`UNDETERMINED`. |
| `3_temporal_questions.csv` | `question`, `answer_type`, `answer_events`, `answer_value`, `answer_precision`, `answer_yes_no` | e.g. `answer_events=R15, R16`; `answer_value=5248`; `answer_type=unanswerable; answer_value=null`. Fields the new answer type does not use must be set to `null`. |
| `4_claims.csv` | `claim`, `gold`, `chunks` | `gold_label` is accepted as an alias of `gold`. `gold` is `SUPPORTED`/`PARTIALLY_SUPPORTED`/`UNSUPPORTED`. |
| `5_end_to_end_questions.csv` | `question`, `category`, `must_contain`, `expect_date`, `expect_relation`, `expect_gap`, `expect_dates` | Lists are JSON, e.g. `must_contain=[["Singhvi", "A.M. Singhvi"]]`, `expect_gap=["5248", "14 years"]`. Unused fields must be `null`. |

Values are kept as text (a year such as `date=1983` stays `"1983"`). To include `;` in a value, put the value in
double quotes: `text="acquitted; then released"`. `null` removes a value.

| File | Rows | What is being checked |
|---|---|---|
| `1_events.csv` | 44 | Is this a real event **of this case** (not legal discussion, not a cited precedent)? Is the type right? Is the date exactly what the text states, at the right precision (day / month / year / unknown)? Is the quote in the passage? |
| `2_relations.csv` | 39 | Does the text (dates or wording) establish that event A is BEFORE / AFTER / SIMULTANEOUS with event B, or is the order truly UNDETERMINED? |
| `3_temporal_questions.csv` | 26 | Is the expected answer what a careful reader would give from the judgment alone? For lists, are any events missing or extra? |
| `4_claims.csv` | 39 | Do the passages fully support (SUPPORTED), partly support (PARTIALLY_SUPPORTED) or fail to establish (UNSUPPORTED) the claim? |
| `5_end_to_end_questions.csv` | 18 | Are the expected facts correct and stated in the judgment? Should "unanswerable" questions really be unanswerable? |

Also in this folder:
- `judgments/`: the full text of the four judgments, as PDF and searchable `.txt` (sources in `judgments/SOURCES.md`).
- `tracking/review_tracking.csv`: the reviewer's progress sheet, one row per label.
- `REVIEWER_GUIDE.md`: step-by-step instructions for the reviewer.

Rows marked `held-out` (Hussainara Khatoon) are the only labels written before the system's output on that
judgment was seen. Please be especially careful with them: they carry the generalisation result (event extraction F1 0.31).

### Judgement calls to decide explicitly

- **Case-number years as filing dates** (R2, D2, A1, A2): "Writ Petition No. 1987 of 1982" is treated as filed in 1982.
- **Adjourned-to hearings as events** (R16, H6): a hearing that was scheduled, not yet held, is counted as an event.
- **"Leave granted." as APPEAL_FILED** (A4).
- **Several days collapsed into one month** (D4, H4): "dated 20, 21 and 22 of July, 1986" becomes July 1986.
- **"Writ Petition No. 57 of 1979" missing from the held-out set** (Hussainara). Under the guideline above it is an event, but it was not annotated; add it in `notes` if you agree.

## Recording the review

Reviewers only fill the spreadsheets and the tracking sheet (`tracking/review_tracking.csv`, including each row's
`review_date`) and send them back. The maintainer then imports them from `backend/`, **always with a dry run first**:

```
python scripts/run_research_eval.py review-import --out ../benchmark_results/human_review_2026-12-01 --reviewer "Reviewer Name" --dry-run
python scripts/run_research_eval.py review-import --out ../benchmark_results/human_review_2026-12-01 --reviewer "Reviewer Name"
```

Add `--review-date YYYY-MM-DD` for rows that have no `review_date` in the tracking sheet. Do not import while an
evaluation is running: the import writes the gold files the evaluation reads.

What the import does:

- It checks every row first and writes **nothing** if any row is wrong. It rejects unknown verdicts, `incorrect` without
  a correction, corrections on `correct`/`uncertain` rows, unknown or misplaced keys, duplicate keys, unknown or invalid
  correction fields, dates that are missing or in the future, a tracking sheet signed by someone other than
  `--reviewer`, and any other CSV file in this folder.
- `--dry-run` lists every verdict and every field change (old → new) without writing anything.
- Each verdict is appended to the label's `review_history` (reviewer, review date, import date, verdict,
  correction, notes). Earlier verdicts, including other reviewers', are kept.
- A label changes **only** where the reviewer marked it `incorrect` and supplied a correction. The AI-drafted value is
  kept in `ai_draft_original`, and each change is logged in the gold file's `changelog`.
- Before writing, the gold files are copied to `gold_backups/<timestamp>/` with SHA-256 hashes. Each import is
  appended to `review_log.json`.
- Re-importing the same spreadsheets changes nothing.
- A gold file is marked `HUMAN-REVIEWED` only when every label's latest verdict is `correct` or a correction.
  `uncertain` and unreviewed labels keep it in `DRAFT - HUMAN REVIEW IN PROGRESS (… confirmed, … corrected, …
  uncertain, … unreviewed …)`.

Re-run the evaluation afterwards. The report (`run_research_eval.py report`) has a *Gold label review status*
table showing, for each label set, how many labels are AI-drafted, human-confirmed, corrected, uncertain and
unreviewed. Each result section also states the label status recorded when that result was computed.
