# ChronoLegal: briefing for endorsers

**For:** people asked to write an endorsement letter for the ChronoLegal
team's nomination to the IEEE Computer Society AI Rising Stars Award. The
nomination is made by [college name].

This briefing gives you facts you can check, so that your letter reflects
your own assessment. The team will not draft or edit your letter. Please write
only what you have seen or can verify.

## What the award asks for

- The nomination needs at least two endorsement letters "from a recognized
  authority". The nominator will confirm whether at least one endorser must be
  from outside the nominee's institution.
- The award recognises undergraduate AI projects that show originality,
  clear AI integration, and measurable societal or technological impact. The
  criteria give the most weight to innovation and originality (40%) and to
  impact and applicability (30%).
- Deadline: the nominator is aiming for **14 December 2026**. Please send
  your letter to [nominator name and email] by **[date, e.g. 12 December]**.
- Not eligible to endorse: current IEEE CS Award Committee members and
  voting members of the IEEE CS Board of Governors.

## The project in brief

ChronoLegal is a web application for researching Indian Supreme Court
judgments. A user uploads a judgment and asks questions in plain English.
Each answer is built from retrieved passages of the judgments and cites them;
each citation opens at its page in the original document. Three components go
beyond a standard AI chatbot:

1. **Evidence gate:** the system refuses to answer when the retrieved
   evidence is too weak, including for questions about judgments that are not
   in its library.
2. **Temporal knowledge graph:** events and their dates are extracted from
   each judgment with their source sentences. Questions about order and
   duration are computed from the graph rather than by the language model.
3. **Claim-level verification:** every answer is split into claims. Each
   claim is checked against the cited passages with a natural-language-
   inference model plus date, number and name checks. Unsupported claims are
   removed before the user sees the answer.

## What you can check yourself (about 15 minutes)

Ask the team for a live demonstration or a recording. Then:

1. **Grounded answer with citations.**
   - Ask "What safeguards must the police follow when arresting a person?"
   - Open a citation. It goes to the page of *D.K. Basu v. State of West
     Bengal* (1996) that it came from.
2. **Verification.** Expand "Claim-level evidence check" under the answer. It
   shows how many claims were supported, partly supported or removed, and the
   original draft.
3. **Temporal reasoning.**
   - On *Rudul Sah v. State of Bihar*, open "Events & Graph".
   - Ask "How long was it between the acquittal and the release?"
   - The answer (14 years, 4 months, 13 days) is computed from two dated
     events, each shown with its sentence from the judgment.
4. **Refusal.** Ask about a judgment that is not in the library, for example
   *Navtej Singh Johar v. Union of India*. The system declines.

## Results, with their limits

| Evaluation | Result | Caveat |
|---|---|---|
| Event extraction on the 3 judgments used for development | F1 0.94 | The system was tuned on these |
| Event extraction on 1 judgment never used for development | **F1 0.31** | Shows the extractor does not yet generalise |
| Temporal question answering (development / held-out) | 17/20 / 3/6 | Very small held-out set |
| Claim verification on 39 test claims | 85% accuracy, vs 64% for a word-overlap baseline | Claims written by the same team |

- The deterministic evaluations above were re-run on the current code on
  4 December 2026 and gave identical numbers.
- **All evaluation labels were drafted with AI assistance and have not yet
  been reviewed by a person.** The team's own review is in progress and will
  not be independent.

## Known limitations the team discloses

- small datasets: 6 judgments, one held-out;
- case and order attribution are now checked (Dec 2026), but the evidence is
  regression tests, a replay of stored development answers and two small live
  spot checks (5 and 7 questions). No person has reviewed the answers.
- the verifier can wrongly remove a correct "the court did not order this
  amount" sentence, and can miss an allegation restated as fact;
- some question phrasings fail to retrieve the key passage;
- answers depend on a hosted language model and its rate limits;
- uploads are private to their uploader, which is tested but not
  independently reviewed. There is no deployment with real users.

## Points an endorsement letter usually covers

These are prompts, not text to copy:
- how you know the team or the work, and for how long;
- what you observed directly, such as a demonstration or the code;
- your view of its originality, technical depth and potential impact;
- how it compares with other undergraduate work you have seen.

Please do not include claims you have not verified, such as deployment
numbers or user adoption.

Contact for questions or a demonstration: [team contact].
