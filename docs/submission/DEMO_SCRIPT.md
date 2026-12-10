# ChronoLegal: demo script (4 minutes)

Judgment: *Rudul Sah v. State of Bihar* (Supreme Court of India, 1 August 1983).

**Sources of the expected behaviour:**
- **Temporal answers:** checked on the live stack on 2026-12-10. These answers are deterministic and come out the same every time.
- **Chat answers:** recorded in the held-out answer run (`benchmark_results/heldout_2026-12-08/results/answers_run1/`). Chat answers come from an LLM, so the wording will differ.

## Before the demo (10 minutes ahead)

1. Run `bash scripts/demo/healthcheck.sh`. It must end with `READY: all checks passed`.
2. Sign in with **the account that uploaded the Rudul Sah judgment**. Other accounts cannot see it.
3. Open Library → Rudul Sah → **Timeline & graph** once, so the graph is cached.
4. Keep "Show verification" **off** at the start.
5. Have the backup material open in another tab (see the end of this script).

## Script

| Time | Action | What to say | Expected on screen |
|---|---|---|---|
| 0:00–0:30 | Landing page, then Library | "ChronoLegal answers questions about court judgments with citations, checks every claim it can against the source, and builds a timeline of each case." | Library with the uploaded judgments |
| 0:30–1:15 | Chat: *"According to the jailor's affidavit, what did the Additional Sessions Judge, Muzaffarpur direct about the accused's custody?"* | "Every sentence cites a numbered passage; click a citation to see the exact text." | Recorded run (graded correct): the accused was acquitted but directed to remain in custody, quoting "the accused is acquitted but he should be detained …", with citation chips. Click one chip and show the passage. |
| 1:15–1:45 | Turn **Show verification** on | "Each claim is checked against the evidence by an entailment model. Green means a passage entails it. This is a model check, not legal proof." | Claim marks and the summary bar. Some correct claims may show "partly supported" (a known limitation). |
| 1:45–2:10 | Chat: *"How old was Rudul Sah when he was finally released from Muzaffarpur Central Jail in October 1982?"* | "The judgment doesn't state his age, so the system declines instead of guessing." | Recorded run: "The … corpus does not contain sufficient evidence to answer this question." |
| 2:10–2:40 | Rudul Sah → Timeline & graph → Timeline | "Events are extracted from the judgment by rules, each linked to its sentence." | 18 events, each with its source sentence |
| 2:40–3:05 | In the box **"Ask about order, durations, courts and cited cases"** (same tab), ask: *"Which court issued the order of release?"* | "The judgment says the release was directed by the Law Department of the Government of Bihar, an executive authority, not a court. The system says so instead of naming a court." | Status: not a court; authority: Law Department of the Government of Bihar, dated 1982-10-14, linked to its passage |
| 3:05–3:30 | Ask: *"When was the petitioner acquitted?"* | "The judgment gives two dates for what may be the same acquittal. Both are shown, with no ordering between them." | Date conflict shown (`same_act_two_dates`): 3 June 1968 and the order of 30.8.68 |
| 3:30–3:50 | Ask: *"How long between the order of 30.8.68 and the release?"* | "Intervals are computed from stated dates, with a note when the anchor may be the same act." | 5,160 days from 1968-08-30, with the same-act note |
| 3:50–4:00 | Close | "Retrieval was evaluated on a frozen held-out set: Recall@10 0.643 against 0.562 for BM25. The labels and grades are AI-produced and not lawyer-validated; the limitations are documented." | — |

**Optional extra question:** *"Which court decided the case?"* Expected answer: Supreme Court of India.

## What not to say

- That ChronoLegal gives legal advice, replaces lawyers, or has been validated by lawyers.
- That every claim is verified. Only the first 15 claims are checked, and the streamed draft appears before verification.
- That the evaluation numbers come from the live corpus. They come from the frozen 6-judgment snapshot; the live index has 5 judgments.

## Backup plan

| Problem | Action |
|---|---|
| Public URL down | Use `http://127.0.0.1:8180` on the laptop. |
| Stack down | Run `START_CHRONOLEGAL.bat` and wait 60–75 s; check with `healthcheck.sh`. |
| LLM (Groq) quota or outage | Skip the chat steps. The temporal questions need no LLM. Show the recorded answers in `answers_run1/answers.jsonl`, or the screenshots in `docs/screenshots/after/` (`chat-factual.png`, `chat-unanswerable.png`). |
| Signed in with the wrong account | The library looks empty and chat declines. Sign out and use the uploader's account. |
| Everything fails | Present the slides (`docs/submission/ChronoLegal_Presentation.pptx`) and the screenshots. |
