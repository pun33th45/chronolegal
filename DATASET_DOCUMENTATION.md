# Dataset Documentation

## Corpus

Six Indian Supreme Court judgments indexed in the local vector store (1,486 passages):
R.C. Poudyal (968 passages), D.K. Basu (186), Hussainara Khatoon (124), Prakash Singh (105),
Arnesh Kumar (52), Rudul Sah (51). Passage ids are `{case_id}__chunk_{n}`, the same ids the
application cites.

## Annotation status — read this first

**None of the gold files below has been reviewed by a human.** They were prepared by the AI
assistant (Claude) on 2026-12-01 by reading the judgment text. Each file says so
(`annotation_status: "DRAFT - NOT HUMAN-VALIDATED"`, `reviewed_by: null`), and every result
computed against them must be described as "against unreviewed draft annotations". The
annotator had also seen the extractor's output on these judgments, so independence is not
guaranteed. A human annotator should review every entry (see the instructions inside
`event_gold.json`), then set `reviewed_by` and `annotation_status`, and the evaluation should be
re-run.

## Files (`backend/benchmarks/research/data/`)

| File | Contents | Size | Used for |
|---|---|---|---|
| `event_gold.json` | Events (type, date, precision, passage, quoted text) and temporal relations (incl. UNDETERMINED pairs) in the factual sections of Rudul Sah (passages 0, 9–30), D.K. Basu (0–10), Arnesh Kumar (0–5, 47–51) | 38 events, 33 relations | Event extraction P/R/F1; relation accuracy / macro-F1 |
| `temporal_qa_gold.json` | Temporal questions on the same three judgments; answers as gold event ids, relations, day counts (computed with Python date arithmetic), dates, or *unanswerable* | 20 questions (BEFORE 2, AFTER 4, BETWEEN 1, ORDER 4, GAP 3, WHEN 5, SEQUENCE 1; 3 unanswerable) | Temporal reasoning accuracy, set-level F1 |
| `claims_gold.json` | Claims written against listed real passages: faithful restatements (SUPPORTED), single perturbations — date, number, entity, negation, fabrication (UNSUPPORTED), and true+false conjunctions (PARTIALLY_SUPPORTED) | 39 claims (20 / 6 / 13) | Verification P/R/F1 |
| `qa_benchmark.json` | End-to-end questions with expected facts: factual (5), temporal (6), multi-event (3), unanswerable (4) | 18 questions | Ablation |

Existing retrieval set (unchanged, from the earlier benchmark): `benchmark_results/retrieval_2026-10-12_v2/dataset/questions.json`
— 30 questions over four judgments, relevance labels also AI-assigned with verbatim-quote audit
(see that file's description).

## Synthetic judgments (`benchmarks/research/synthetic.py`)

Generated deterministically from a seed (`--seed`, default 7; the final report uses seed 2027,
which was not used during development). 40 documents, 5–8 events each plus the judgment date,
written with varied date formats (`3 March 2011`, `March 3, 2011`, `3.3.2011`, `3rd March, 2011`),
month/year precision, cue-only undated events ("Thereafter, …", "On that date, …",
"In response to the notice, …"), citation and statute years, and a cited-precedent narrative.
Gold events, gold relations (derived from what the text states, by code independent of the app)
and questions come from the generator. **Limitation:** templates were written by the author of the
extraction rules, so synthetic text is easier than real text; synthetic results test reasoning
logic and robustness to the listed distractors, not real-world extraction accuracy.

## Matching rules (evaluation)

* Event match: same event type; date equal (strict) or one date's span contains the other's
  (lenient, e.g. gold "July 1986" vs predicted "22 July 1986"); passage within ±1 (undated) or ±3
  (dated); one-to-one greedy alignment. Only this-case events inside the annotated passage ranges
  are scored.
* Relation: predicted with the production reasoning (`_Order.relation`) between the aligned
  events; an unaligned event makes the pair `MISSING` (counted wrong).
