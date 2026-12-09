---
marp: true
paginate: true
title: ChronoLegal — evidence-grounded, time-aware legal research
---

<!-- Render with Marp (VS Code "Marp for VS Code" extension, or
`npx @marp-team/marp-cli SLIDES.md --pdf`). Image paths are relative to
this file. Audience: final-year examiners. About 12 minutes with the live
demo. -->

# ChronoLegal

### Evidence-grounded, time-aware question answering over Indian judgments

Final-year project · [team names] · [institution] · [guide]

---

## The problem

- Judgments are long; research questions are about **evidence and sequence**:
  what was held, when, and how long a delay lasted.
- General chatbots answer fluently from memory and can **invent a holding or
  a date**: unacceptable in law.
- Goal: answer **only from the judgments**, show the evidence, check every
  claim, and compute dates exactly.

---

## What ChronoLegal does

- Upload a judgment, which is structured, embedded and indexed
- Ask questions, with cited answers and *View Source* at the PDF page
- **Claim-level verification**: unsupported sentences removed
- **Temporal knowledge graph**: deterministic WHEN / BEFORE / GAP answers
- Summaries, timelines, case comparison, search, analytics

---

## Architecture

![w:1000](diagrams/01_system_architecture.png)

---

## Question-answering pipeline

![w:1000](diagrams/02_question_answering_pipeline.png)

History rewrite → dense (LegalBERT) + BM25 → RRF → cross-encoder rerank →
**evidence gate (0.6)** → temporal facts → LLM draft → **NLI verification**

---

## Temporal reasoning

![w:950](diagrams/03_temporal_reasoning.png)

Rule-based extraction keeps the source sentence and the date precision;
arithmetic is done in code, with no LLM.

---

## Claim verification

![w:950](diagrams/05_claim_verification.png)

Each sentence is checked with NLI (`deberta-v3-small`) plus fact checks →
supported / partly supported / unsupported (removed).

---

## Live demo

1. Upload · 2. Cited answer + verification · 3. View Source
4. Follow-up "When was that case decided?" · 5. Summary, timeline
6. Events graph + deterministic gap · 7. Scoped question · 8. Compare
9. Refusal outside the corpus · 10. Analytics

*(Backup: recorded screenshots from the 4 December test run.)*

---

## Results: temporal module

| | Development (3 judgments) | Held-out (1 judgment) |
|---|---|---|
| Event extraction F1 | **0.935** | **0.308** |
| Relation accuracy | 28/33 (0.85) | 1/6 (0.17) |
| Temporal QA | 17/20 (0.85) | 3/6 (0.50) |

Development data was used while writing the rules. **Extraction does not yet
generalise.** Re-run from the current code on 2026-12-04, matching the stored
results exactly.

---

## Results: claim verification (39 claims)

| | Accuracy (95% CI) | Unsupported recall |
|---|---|---|
| NLI verifier | **33/39 = 0.85** (0.70–0.93) | 0.77 |
| Word-overlap baseline | 25/39 = 0.64 (0.48–0.77) | 0.23 |

Small sample. **Labels are AI-drafted and not yet human-reviewed.**

---

## Engineering quality

- 1,080 backend unit/API + 23 integration tests pass (5 Dec); frontend: 233
  tests, type-check and lint clean (4 Dec)
- Per-user document privacy; old answers citing unreadable judgments hidden
- All 14 demo features checked end to end in a browser on an isolated stack
- 3 defects found and fixed during demo preparation (duplicate timeline
  events, uncached timelines/summaries, ignored search date filters)
- Graceful handling of LLM rate limits; refusal outside the corpus

---

## Limitations

- Case/order attribution checked, but only small live spot checks
  (3/5, then 5/7 with 2 partial); no human review
- Correct "not ordered" sentences can be removed (F3); allegations can be
  restated as fact (F4)
- Phrasing-sensitive retrieval for some questions
- Temporal extraction generalises poorly; small, AI-drafted evaluation sets
- Free LLM plan: 8K tokens/min, 200K/day
- Single-process embedded vector store; not legal advice

---

## Future work

1. Human-reviewed labels, then a larger held-out set
2. Human-labelled evaluation of attribution; negation/allegation-aware
   verification
3. Learned or hybrid event extraction
4. BM25 for the Search page; multi-process vector store
5. Redis-backed token refresh; independent security review

---

# Thank you

Questions?

*Source evidence: `docs/demo-sprint/RESEARCH_EVIDENCE.md`*
