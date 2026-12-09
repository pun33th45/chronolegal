# Demo video script (about 4½ minutes)

**For:** whoever records the award / project video. This expands
`IEEE_SUBMISSION.md` §9.

**Before recording:**
- Use the demo corpus and demo account only. Never use private documents.
- Pre-warm Rudul Sah's Timeline and Summary (`DEMO_SCRIPT.md` §A).
- The LLM plan allows 200,000 tokens a day. Record on a day with the quota
  unused, in one sitting, and leave about 30 s between LLM questions.
- Record each scene as its own clip. If a rate limit interrupts, cut the
  pause. Never edit or re-type any output on screen.
- Screen at 1440×900, browser zoom 100%, notifications off.

| Scene | Time | On screen | Narration (read at a calm pace) |
|---|---|---|---|
| 1 | 0:00–0:25 | Title slide, then the Dashboard | "Indian judgments run to dozens of pages, and the questions researchers ask are about evidence and time: what the court held, when, and how long things took. A chatbot that invents a date is dangerous here. ChronoLegal answers only from the judgments, and checks itself." |
| 2 | 0:25–0:45 | Architecture diagram (`diagrams/01_system_architecture.png`) | "Passages are embedded with LegalBERT and also indexed for keyword search. The two result lists are fused and reranked. A gate refuses weak evidence, and an NLI model verifies the answer claim by claim." |
| 3 | 0:45–1:30 | Legal AI Chat → New Research → "What safeguards must the police follow when arresting a person?" | "Every statement carries a citation to D.K. Basu, 1996." *(Pause on the answer.)* |
| 4 | 1:30–1:55 | Expand *Claim-level evidence check*, then *Show original draft* | "Each sentence was checked against the passages. Unsupported ones were removed before the answer was shown, and the original draft stays visible for transparency." |
| 5 | 1:55–2:15 | Expand source [1] → *View Source* | "Each citation opens the exact page of the judgment." |
| 6 | 2:15–2:40 | Back in chat: "When was that case decided?" | "'That case' is resolved from the conversation. The date, 18 December 1996, comes from the judgment's event graph." |
| 7 | 2:40–3:30 | Library → Rudul Sah → Events & Graph; ask "How long was it between the acquittal and the release?" | "Events are extracted by rules, each with its source sentence. This answer uses no language model at all: acquittal in June 1968, release in October 1982, 5,248 days, computed exactly." |
| 8 | 3:30–3:50 | New Research → "What did the Supreme Court decide in Navtej Singh Johar v. Union of India?" | "That judgment isn't in the library, so ChronoLegal declines instead of answering from memory." |
| 9 | 3:50–4:30 | Evaluation slide (`SLIDES.md`, the two results slides) | "On development judgments, event extraction reaches F1 0.94. On a held-out judgment it is 0.31, so it does not yet generalise. The verifier classifies 33 of 39 test claims correctly, against 25 for a word-overlap baseline. The labels are AI-drafted and not yet human-reviewed. These are early, small-sample results, and the next step is a larger, human-labelled test set." |
| 10 | 4:30–4:40 | Dashboard | "ChronoLegal: grounded, verifiable, time-aware legal research." |

**Do not:**
- splice in answers from different runs;
- show the "Research starters";
- ask "Which judgment… in which year?" (a known limitation);
- overlay any number that is not in `RESEARCH_EVIDENCE.md`.

**Captions:** add subtitles from the narration column. Add a closing card
listing the corpus: six public Supreme Court of India judgments.
