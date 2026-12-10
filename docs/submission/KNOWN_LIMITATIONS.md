# ChronoLegal: known limitations

Status as of 2026-12-10 (local `main`). Every limitation below has been observed or measured; none is hypothetical. IDs refer to `docs/research-readiness/FINAL_PRE_RELEASE_AUDIT.md`.

## What ChronoLegal is not

- It is a research prototype. It does not give legal advice and does not replace a lawyer.
- No lawyer or legal expert has validated its answers, its evaluation labels or its answer grades.
- Answers must be checked against the cited judgment text before any use.

## Evaluation scope

- **Small corpus.** The held-out evaluation covers 6 Supreme Court of India judgments (1,486 passages), with 78 retrieval questions and 45 answer questions (33 answerable, 12 unanswerable).
- **AI labels, AI grades.** The relevance labels and answer keys were written by AI annotators (Claude), one per judgment. The answers were graded by Claude using a rubric written before grading. Neither was reviewed by a legal expert.
- **One run.** The answer evaluation is one run of one system with a hosted LLM (`openai/gpt-oss-20b` via Groq). LLM output varies between runs.
- **Live corpus differs from the evaluated corpus (P1-5).** The live index holds 5 judgments (1,362 passages); the frozen evaluation used 6 (1,486). The numbers describe the frozen snapshot, not the live system.
- **Result files are not in Git (P1-22).** The held-out results are in `benchmark_results/heldout_2026-12-08/`, which is untracked. Publishing them needs a decision by the project owner.
- **User study.** Only the protocol exists (`docs/research-readiness/USER_STUDY_PROTOCOL.md`). No participants have taken part.
- **Temporal extraction on held-out text did not generalise.** Development: 28/33 relations, extraction F1 0.935. Held-out: 1/6 relations, F1 0.308. No improvement may be claimed for the held-out set.

## Answers and verification

| ID | Limitation | Effect |
|---|---|---|
| P1-13 | Over-refusal: 10 of 33 answerable held-out questions were refused (30%). | Some answerable questions get "insufficient evidence". |
| P1-13 | 1 of 12 unanswerable held-out questions got a fabricated answer (hrc-16); its claims passed as "partly supported". | Verification does not catch every fabrication. |
| P1-6 | A claim can be supported by any retrieved passage, not only the one it cites. Draft citation correctness was 0.417. | A citation marker may point to a passage that does not itself state the claim. |
| P1-8 | Only the first 15 factual claims of an answer are verified. | Further claims are not checked; the verification panel shows how many. |
| P1-10 | The small NLI model rejects some correct paraphrases ("The Court held that …"); 14 of 16 correct held-out answers carried "partly supported" marks. | Correct answers can carry warnings or be removed. |
| P1-11 | A question that names a case is scoped to it only when the case is selected in the UI. The temporal analysis uses the top passage's case. | A cross-case question could draw on the wrong judgment's timeline (not reproduced). |
| P1-12 | The streamed draft is shown before verification finishes; the held-out evaluation measured the non-streaming path. | Users briefly see unverified text. |
| — | Speaker attribution (Court, dissent, party) is rule-based and needs explicit markers. | An unmarked dissent or submission can be read as the Court's own text. |
| — | Confidence scores are model scores, not probabilities of legal correctness. | "Supported" means "a passage entails it", not "legally correct". |

Fixed in this release (with tests): P1-7, "absence" statements are skipped only when they are about the sources; P1-9, the lexical fallback no longer ignores negation.

## Temporal knowledge graph

- Event extraction is rule-based (extractor `rule-1.4`). It finds what its triggers cover.
- **P1-18:** the operative outcome of a judgment (for example "must pay Rs 30,000", "petition allowed") is not extracted as an event. "When was compensation ordered?" honestly returns "anchor not found".
- Same-act conflict detection covers acquittal and conviction orders only. Other restatements of one act with two dates are not detected.
- An executive actor is recognised from a fixed vocabulary (department, government, ministry, police, jailor, collector, …).

## Engineering

- **CI is not green.** The backend lint job fails on a style backlog (black would reformat 130 files). Tests run in their own job. The formatting commit is pending.
- 40 backend API and integration tests need a disposable PostgreSQL database and were not run locally.
- 18 backend unit tests are skipped on Windows because they need `bash`.
- The demo deployment runs on one laptop (Docker, Tailscale Funnel). It is not a production deployment.
- Uploaded judgments are private to the uploader. A signed-in user who did not upload a judgment cannot see it.
