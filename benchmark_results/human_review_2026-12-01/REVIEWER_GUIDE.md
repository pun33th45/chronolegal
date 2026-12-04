# ChronoLegal label review – Reviewer guide

For: the independent reviewer (law student or legal researcher). You do not need to know ChronoLegal or write code.
Where this guide and `README.md` differ, follow this guide.

## 1. Why this review matters

ChronoLegal is a research system that reads Indian Supreme Court judgments and extracts events, dates and the order
they happened in. To measure it, we need an answer key, called the **labels**. There are 166 of them, and all were
drafted by an AI assistant. No person has checked them yet.

Your job is to check each label against the judgment text and record whether it is right. **Until you have done so, no ChronoLegal result can be called human-validated.**

The point is an independent check, not agreement. A label that looks plausible is not the same as a label the text proves. If you mark many labels `incorrect` or `uncertain`, that is a useful result, not a failure.

## 2. What you have

| File | Rows | One row is… |
|---|---|---|
| `1_events.csv` | 44 | an event in the case, its type, date, and the passage it comes from |
| `2_relations.csv` | 39 | a claim that event A happened BEFORE / AFTER / at the same time as (SIMULTANEOUS) event B, or that the order is UNDETERMINED |
| `3_temporal_questions.csv` | 26 | a question about timing and the answer we expect |
| `4_claims.csv` | 39 | a sentence about the case, with a label saying whether the passages support it |
| `5_end_to_end_questions.csv` | 18 | a question with the facts a correct answer must contain |
| `tracking/review_tracking.csv` | 166 | your progress sheet (section 8) |
| `judgments/` | 4 | the full judgments, each as a PDF and as plain text (`.txt`, searchable) |

The four judgments are public Supreme Court of India decisions. The `judgments/` folder has the full text of each,
taken from the same documents ChronoLegal was evaluated on. Keep the relevant one open while you review:

| Judgment | Files | Citation / identifier | Date |
|---|---|---|---|
| Rudul Sah v. State of Bihar and Another | `rudul.pdf`, `rudul.txt` | 1983 AIR 1086; 1983 SCR (3) 508; (1983) 4 SCC 141 | 01-08-1983 |
| D.K. Basu v. State of West Bengal | `dkbasu.pdf`, `dkbasu.txt` | Shri D.K. Basu, Ashok K. Johri v. State of West Bengal, State of U.P. (with W.P. (Crl.) No. 592 of 1987) | 18-12-1996 |
| Arnesh Kumar v. State of Bihar | `arnesh.pdf`, `arnesh.txt` | Criminal Appeal No. 1277 of 2014 (@ SLP (Crl.) No. 9127 of 2013) | 02-07-2014 |
| Hussainara Khatoon & Ors. v. Home Secretary, State of Bihar | `hussainara.pdf`, `hussainara.txt` | 1979 AIR 1360; 1979 SCR (3) 169; (1980) 1 SCC 81 | 12-02-1979 |

The easiest way to find a quote is to search the `.txt` file for a few distinctive words. Use the PDF when the
layout matters. The printed reports contain page markers inside sentences: "Page 3 of 6", a law-report page number
such as "512", and website headers. Ignore these when comparing a quote; for example, the R17 quote runs across
the report's page 512. If you prefer, you can also check against another public copy of the judgment.

**Why you need the full judgment:** the spreadsheets show only short extracts of about 500 characters each. That is not enough for:

- `2_relations.csv`, `3_temporal_questions.csv` and `5_end_to_end_questions.csv`. These files contain **no** judgment text, so look up the event IDs (R1, D7, A4, H3 …) in `1_events.csv` and check them in the judgment.
- Rows R4, R17, A6 and A7 in `1_events.csv`. Their quote runs past the edge of the extract shown.
- Any "unanswerable" question. You can only confirm that something is *not* stated by reading the whole judgment.

The passage numbers in the files (`passage`, `[9]`, `[10]` …) are internal extract numbers, not page or paragraph numbers.
Use the quoted words to find the place in the judgment.

## 3. How to check one row

1. Read the label: what the row says is true.
2. Find the place in the judgment that the row relies on (the quote or extract).
3. Ask: **does the text itself establish this?** Do not ask whether it sounds right or is close.
4. Choose exactly one verdict and write it in the `verdict` column: `correct`, `incorrect` or `uncertain` (lower case).
5. If needed, fill in `correction` and/or `notes` (section 5).
6. Update your row in `tracking/review_tracking.csv`.

### Factual correctness, not similar wording

A label is correct only if every part of it matches the text exactly:

- The **date** is the date the text gives for *this* event, at the precision the text gives it. "July 1986" is month precision: it is not 1986-07-01, and it is not "1986".
- The **event** belongs to *this* case's history, not to a cited precedent, legal argument, or a future direction.
- A **claim** with the right topic but one wrong detail is not supported. Wrong details include a date, number, person, role, or "did" versus "did not".
- A **relation** must follow from the dates or from explicit wording ("thereafter", "on that date", "in response to"). It must not rest on what usually happens.

If the words are similar but one fact differs, the label is **incorrect**.

## 4. Choosing a verdict

| Verdict | Choose it when |
|---|---|
| `correct` | The judgment text clearly supports every part of the label. You could point to the words that prove it. |
| `incorrect` | The text shows that some part of the label is wrong, **and** you can say what the right value is (section 5). |
| `uncertain` | Any of these:<br>• the text is ambiguous<br>• the label rests on a judgement call (section 6) you are unsure about<br>• the extract and the judgment don't match<br>• you think it is wrong but cannot tell what is right<br>• you did not have enough evidence to decide |

**Do not guess.** A guessed `correct` makes the answer key look more reliable than it is. A guessed correction swaps one unchecked label for another. `uncertain` with a clear note is always better than a guess, because a second reviewer can settle it later. Write in `notes` what is missing or ambiguous.

Leave `verdict` empty for any row you did not actually check. Empty rows stay "unreviewed". Never fill a row just to finish the sheet.

## 5. Writing a correction

Only for `incorrect`. Write the fixed value(s) as `field=value`, separated by `;`. Do not use `;` inside a value.

| File | Field names you may use | Examples |
|---|---|---|
| `1_events.csv` | `type`, `date`, `precision`, `chunk` (= the `passage` column), `text` (= the `quoted_text` column) | `date=1983-04-17; precision=day`<br>`date=null; precision=unknown`<br>`type=ORDER_PASSED` |
| `2_relations.csv` | `relation`, `basis`, `evidence` | `relation=UNDETERMINED` |
| `4_claims.csv` | `gold` (= the `gold_label` column), `claim`, `chunks` | `gold=PARTIALLY_SUPPORTED` |
| `3_temporal_questions.csv` | `question`, `answer_type`, `answer_events`, `answer_value`, `answer_precision`, `answer_yes_no` | `answer_events=R15, R16`<br>`answer_value=5248`<br>`answer_type=unanswerable; answer_value=null` |
| `5_end_to_end_questions.csv` | `question`, `category`, `must_contain`, `expect_date`, `expect_relation`, `expect_gap`, `expect_dates` | `must_contain=[["Singhvi", "A.M. Singhvi"]]`<br>`expect_date=1977-02-18`<br>`category=unanswerable; must_contain=null` |

The column names `passage`, `quoted_text` and `gold_label` are also accepted, meaning `chunk`, `text` and `gold`.
Any other field name is rejected, and the tool tells you which names are allowed.

Some more detail for files 3 and 5:
- **Temporal questions.** `answer_events` lists event IDs from `1_events.csv` for the same judgment. `answer_value` is a date (`1977-02-18`), a number of days (`5248`) or a relation (`BEFORE`, `AFTER`, `SIMULTANEOUS`, `UNDETERMINED`), depending on `answer_type`. When you change the answer type, set any field the new type does not use to `null`.
- **End-to-end questions.** Write lists in the form shown above: square brackets and double quotes. `must_contain` is a list of groups; a correct answer must contain at least one phrase from each group. If you change `category`, set the fields the new category does not use to `null`.
- If the correction is hard to express in this form, mark the row `uncertain` and describe the right answer in `notes`, starting with `CORRECTION:`. The maintainer will follow up.

To put a `;` inside a value, wrap the value in double quotes: `text="acquitted; then released"`.

Allowed values:
- `precision`: `day` (YYYY-MM-DD), `month` (YYYY-MM), `year` (YYYY), `unknown` (the text gives no date; then `date=null`).
- `relation`: `BEFORE`, `AFTER`, `SIMULTANEOUS`, `UNDETERMINED` (A is … B).
- `gold` (claims): `SUPPORTED` (fully), `PARTIALLY_SUPPORTED` (part true, part not established), `UNSUPPORTED`.
- Event `type`: for example `PETITION_FILED`, `APPEAL_FILED`, `HEARING`, `ORDER_PASSED`, `DECISION`, `JUDGMENT_DELIVERED`, `NOTICE_ISSUED`, `EVIDENCE_SUBMITTED`, `COMMUNICATION`, `REPORT`, `PUBLICATION`, `ACQUITTAL`, `RELEASE`, `RECEIPT`, `OTHER`.

If an event is **missing** from the list entirely, the spreadsheet cannot add it. Describe it in `notes` on a nearby event of the same judgment: quote the text and give the date.

## 6. Rules the labels follow (you may disagree)

These rules are how the labels were written. Decide whether each one is reasonable. If you disagree with a rule, mark the rows that depend on it `incorrect` with a correction, or `uncertain`, and say why in `notes`.

- An **event** is a specific procedural or factual occurrence in this case's history. Restatements of the same occurrence are one event.
- A **date** is exactly as stated, at its own precision. No date in the text means no date.
- A case-number year ("Writ Petition No. 1987 of 1982") is treated as a filing year (rows R2, D2, A1, A2).
- An adjourned-to hearing that had not yet happened is counted as an event (R16, H6).
- "Leave granted." is treated as APPEAL_FILED (A4).
- Several days written together are collapsed into a month ("20, 21 and 22 of July, 1986" → July 1986) (D4, H4).
- In `2_relations.csv` the `evidence` column is often the drafter's **summary** (e.g. "1982 (year) vs 16 Oct 1982"), not a quote. Words in `[square brackets]` were added by the drafter. Check against the judgment, not against the summary.
- Day counts in `3_temporal_questions.csv` (`gap_days`) were computed by the drafter. Recompute them yourself, for example with a date calculator.
- Rows marked `held-out` (Hussainara Khatoon) carry a key research result. Review them with particular care.

## 7. Recording your name and the date

- Do **not** add extra columns to the review CSVs.
- Write your name and the date you checked each row in `tracking/review_tracking.csv`. That `review_date` is
  stored with your verdict, separately from the date the maintainer imports it, so please fill it in for every
  row you review.
- **One person fills one set of files.** The import is done per reviewer, and it refuses a tracking sheet signed by
  someone else. A second reviewer should work on a fresh copy of the folder. Both reviews are kept, and any
  disagreement between you is shown in the results.

## 8. The tracking sheet

`tracking/review_tracking.csv` has one row per label (166). Fill in:

| Column | What to write |
|---|---|
| `reviewer_name` | your full name |
| `review_status` | `not started` → `in progress` → `done`, or `skipped` (with a reason in `reviewer_comments`) |
| `verdict` | the same verdict you wrote in the review CSV (the review CSV is the official record) |
| `correction_required` | `yes` if you marked it `incorrect`, otherwise `no` |
| `reviewer_comments` | anything for the maintainer: questions, doubts, time spent |
| `review_date` | the date you checked the row (YYYY-MM-DD) |

Keep the tracking sheet in the `tracking/` folder. Do not move it next to the review CSVs: the import tool reads every CSV in the main folder.

## 9. Saving and submitting

1. Save each file as **CSV UTF-8** (in Excel: *File → Save As → "CSV UTF-8 (Comma delimited)"*). Ordinary "CSV" in Excel can damage names with special characters.
2. Keep the file names and the column order unchanged. Do not edit the `key` column or any label column; write only in `verdict`, `correction` and `notes`.
3. Watch for Excel changing dates you type in `correction` (e.g. `1983-04-17` turning into `17/04/1983`). If it does, format the column as Text and retype them.
4. Send the five CSVs and `tracking/review_tracking.csv` back to the project maintainer, along with your name, the date you finished, and how many rows you left unreviewed.

You do not run any commands. The maintainer imports your files after checking them.

## 10. Quick checklist

- [ ] Full judgment open for every row I checked
- [ ] Each verdict is based on the text, not on plausibility
- [ ] Every `incorrect` has a correction in the `correction` column (rows without one are refused)
- [ ] Every `uncertain` has a note saying why
- [ ] Unchecked rows have an empty verdict
- [ ] Tracking sheet has my name and dates
- [ ] Files saved as CSV UTF-8
