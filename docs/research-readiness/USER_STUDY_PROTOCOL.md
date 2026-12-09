# ChronoLegal user study protocol

**For:** the project team running the study, and the supervisor approving it.

**Status:** protocol ready. **No sessions have been run. Results are PENDING.**
Do not report any finding from this study until real sessions have been
recorded on the sheet below.

## 1. Question
Compared with their usual way of reading judgments, do law students or junior
lawyers answer questions about these six judgments **faster**, **as
correctly**, and **with traceable citations** when they use ChronoLegal?

This is a small usability study (5–10 people). It can show direction and
collect feedback. It cannot prove a general effect, so no significance claims
will be made.

## 2. Participants
- 5–10 law students (any year) or junior lawyers, recruited through the
  college. Nobody on the project team.
- Record only: role (student year / practising), and self-rated familiarity
  with legal research tools (1–5). **No names on the recording sheet**; use
  P01, P02, … Keep the consent forms separately.
- Check whether the college requires ethics or department approval for a
  study with human participants, and obtain it before the first session.

## 3. Materials
- **Usual method (baseline):** the six judgments as PDFs on the same laptop,
  plus any free tool the participant normally uses (Ctrl-F, Indian Kanoon,
  Google). No ChronoLegal.
- **ChronoLegal:** the demo account on the demo stack (run
  `bash scripts/demo/healthcheck.sh` first).
- **Tasks:** two sets of 4 questions, A and B, drawn from the frozen held-out
  set `benchmark_results/heldout_2026-12-08/heldout_questions.json`. Each set
  has 1 factual, 1 operative-order, 1 temporal and 1 case-identification
  question, from different judgments. The question ids go in §8 before the
  first session and are not changed afterwards. Each question has an answer
  key (`answer` in `heldout_annotations.json`).
- A timer, the recording sheet (§7), and the consent text (§6).

## 4. Procedure (about 35 minutes per person)
1. **Consent** (2 min). Read §6 aloud, get a signature or recorded verbal
   consent.
2. **Training** (5 min). Show ChronoLegal once on a practice question that is
   not in A or B. Show how citations open the source page.
3. **Block 1** (10 min). Answer one task set with one method.
4. **Block 2** (10 min). Answer the other set with the other method.
   - **Counterbalance:** odd-numbered participants do A with the usual method
     then B with ChronoLegal; even-numbered do A with ChronoLegal then B with
     the usual method. This spreads learning effects and question difficulty
     across both methods.
5. **Questionnaire** (5 min). §5 ratings and two open questions.
6. **Debrief** (3 min). Explain that ChronoLegal is a research prototype and
   not legal advice.

**Rules:**
- **Time limit:** 2.5 minutes per question. Record "timeout" if it runs out.
- **Answers:** participants write each answer and the paragraph or passage
  they relied on.
- **Facilitator:** do not help with answers, and do not correct ChronoLegal
  when it is wrong. Note what happened.

## 5. Measures
| Measure | How |
|---|---|
| Time per question | Seconds from reading the question to finishing the written answer (timeout = 150 s). |
| Correctness | Graded afterwards against the answer key: correct / partial / incorrect / no answer. Grade blind to method if possible (a second team member, with the method column hidden). |
| Citation usefulness | Did the cited source let the participant locate the supporting text? yes / partly / no. With ChronoLegal, also: did the participant open a citation? |
| Ease of use | 1–5: "It was easy to find the answer with this method." Asked once per method. |
| Trust | 1–5: "I would rely on the answer I found without re-reading the judgment." Asked once per method. |
| Feedback | "What helped most?" and "What would stop you using ChronoLegal?" Record the participant's words verbatim. Quote only with permission. |

**Analysis:**
- **Per method:** median time per question, share of correct answers,
  share of useful citations, and median ratings.
- **Per participant:** whether each person was faster or slower with
  ChronoLegal.
- **Table:** report every participant's numbers, not only the averages.
- **No significance claims:** with n < 10 there are no p-values. Write
  "n participants, descriptive only".

## 6. Consent wording
> You are invited to take part in a short study of ChronoLegal, a student
> research prototype for answering questions about court judgments. You will
> answer eight questions about six public Supreme Court of India judgments,
> half with your usual research method and half with ChronoLegal, and then
> rate both. It takes about 35 minutes.
>
> We record how long each answer takes, the answer you write, and your
> ratings and comments. We do not record your name with your answers; you
> will be identified only by a participant number. We will not record audio
> or video unless you agree separately. Your answers are used only for this
> project report and its competition submission, in summary form; we will
> quote your comments only if you say we may.
>
> ChronoLegal is not legal advice and may be wrong. This study tests the
> tool, not you. Taking part is voluntary; you may stop at any time without
> giving a reason, and you may ask us to delete your answers until
> [date — when results are written up].
>
> ☐ I agree to take part. ☐ You may quote my comments anonymously.
> Signature / date: ______________

## 7. Recording sheet
One row per participant per question. Columns:

`participant, role, familiarity_1to5, session_date, set, method, order_in_session, question_id, seconds, timed_out, answer_text, source_cited, opened_citation, correctness, citation_useful, grader, notes`

And one row per participant per method for the ratings:

`participant, method, ease_1to5, trust_1to5, helped_most, would_stop_using, quote_permission`

Blank CSVs with these headers: `USER_STUDY_RECORDING_SHEET.csv` (answers)
and `USER_STUDY_RATINGS_SHEET.csv` (ratings).

## 8. Task sets (fill in before the first session, then freeze)
| Set | Question ids (from heldout_questions.json) |
|---|---|
| A | _to be chosen: 1 factual, 1 operative_order, 1 temporal, 1 case_identification, 4 different judgments_ |
| B | _same rule, the other judgments_ |

## 9. Results
**PENDING. No participants have been run as of 2026-12-08.**
