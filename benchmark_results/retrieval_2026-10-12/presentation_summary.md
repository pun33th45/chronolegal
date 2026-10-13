# ChronoLegal: does hybrid retrieval beat keyword search?

*Final-year project — retrieval evaluation (measured 12 Oct 2026)*

## The problem with keyword search alone

Legal questions rarely use the same words as the judgment. For example, "misuse of the dowry-harassment provision" versus the court's "used as weapons rather than shield". Keyword search (BM25) only matches the words themselves, so it can miss passages that say the same thing differently, and it cannot judge which passage actually answers the question.

## What ChronoLegal adds (implementation)

1. **Semantic retrieval:** LegalBERT embeddings find passages by meaning (top 12 candidates).
2. **Reciprocal Rank Fusion (RRF):** combines the semantic order with BM25's keyword order.
3. **Cross-encoder reranking:** a second model reads each question–passage pair and puts the best answers first.

## Experiment design

- **Corpus:** 2 Supreme Court judgments, *D.K. Basu* (1996) and *Arnesh Kumar* (2014), split into 238 passages.
- **Questions:** 30 realistic legal research questions, with 100 relevant passages labelled from the judgment text before any system was run.
- **Metrics:**
  - Recall@5 and Recall@10: how many of the right passages appear in the top 5 or 10.
  - MRR@10: how high the first right passage appears.
- **Two experiments:**
  - **A, end to end:** each system as deployed.
  - **B, same candidates:** both systems rank exactly the same passages, isolating ranking quality.
- **Safety:** read-only. The vector store's fingerprint was identical before and after the experiments.

## Measured results

| | Recall@5 | Recall@10 | MRR@10 | Median latency |
|---|---|---|---|---|
| **A. End-to-end:** BM25 | 0.47 | 0.57 | 0.70 | 9 ms |
| **A. End-to-end:** ChronoLegal hybrid | 0.43 | 0.45 | 0.68 | 203 ms |
| **B. Same 238 passages:** BM25 ranking | 0.47 | 0.57 | 0.70 | 13 ms |
| **B. Same 238 passages:** hybrid ranking | **0.66** | **0.78** | **0.81** | 3.8 s |

- **End to end:** the hybrid pipeline scored *lower* than BM25 (−4.7 pp Recall@5, −12.4 pp Recall@10, −2.5 pp MRR@10). None of these differences is statistically distinguishable from zero.
- **Same candidates:** hybrid ranking scored *higher* (+18.9 pp Recall@5, +20.8 pp Recall@10, +11.2 pp MRR@10). It was better on 15–16 of 30 questions and worse on 3.
- **Why the end-to-end result is lower:** the hybrid pipeline only considers 12 semantic candidates, and those contain just 44.5% of the relevant passages. Its final Recall@10 equals exactly that ceiling. Every question where it lost to BM25 was a passage missing from those 12 candidates.

![Results](results_chart.png)

## Trade-offs (measured)

- **Latency:** about 10 ms for BM25 vs about 200 ms for the hybrid pipeline (about 1.1 s with LLM query rewriting).
- **Full-corpus reranking:** this is what produces the gains in experiment B, but it costs about 3.8 s per question.

## Conclusion

- **Measured:** ChronoLegal's ranking stages (semantic + RRF + reranker) find relevant legal passages markedly better than keyword ranking when both see the same candidates.
- **Measured:** the deployed pipeline does *not* yet outperform BM25 end to end, because its 12-passage candidate pool is too narrow.
- **Hypothesis, not yet tested:** widening the candidate pool, or adding BM25 candidates before fusion, should turn the ranking advantage into an end-to-end advantage.

## Limitations

- Only 2 judgments and 30 questions, so these results are **preliminary**.
- The relevance labels were made by an AI assistant from the judgment text and have not yet been reviewed by a legal expert.
- The statistics are exploratory, with no correction for multiple comparisons.
- Latency was measured on a single laptop CPU.
