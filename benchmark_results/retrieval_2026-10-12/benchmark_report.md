# ChronoLegal retrieval benchmark: BM25 vs the hybrid pipeline

Run date: 2026-10-12 · Code: commit `aa1498b` plus the benchmark files (not yet committed; see `run_config.json` → `git`) · All numbers below are measured, from the CSV files in this folder.

## 1. Question

Does ChronoLegal's hybrid retrieval find the relevant passages of a judgment better than keyword search (BM25)?

## 2. Systems compared

| | BM25 baseline | ChronoLegal hybrid pipeline |
|---|---|---|
| Component | `RAGPipeline._bm25_rank` (rank_bm25 0.2.2 `BM25Okapi`, lowercase whitespace tokens) | The retrieval stages of `RAGPipeline.run()`, called in the same order with the same arguments |
| Candidates | All 238 passages | LegalBERT dense retrieval, top `TOP_K_RETRIEVAL` = 12 for the question (and for the LLM rewrite when enabled, merged) |
| Ranking | BM25 score | BM25 + dense order fused by RRF (k = 60), then the cross-encoder `ms-marco-MiniLM-L-6-v2` (sigmoid), keeping the better of the question and rewrite scores |
| Query | The question | The question (A) or the question plus the LLM rewrite (A2) |

Embedding model: LegalBERT (`./.model_cache/legalbert`, masked mean pooling, L2-normalised); Chroma collection `legal_documents`, cosine distance. Production settings were not changed. The only benchmark-specific choice is that the reranker returns 10 results instead of `TOP_K_RERANKED` = 5, so that @10 metrics can be measured.

**Important asymmetry (by design of the product):** in production BM25 never searches the corpus. It only re-orders the 12 dense candidates. The BM25 baseline here searches all passages. Experiment B removes this asymmetry.

## 3. Corpus and dataset

- **Corpus:** 2 Supreme Court of India judgments, 238 passages (`<case_id>__chunk_<n>`):
  - *D.K. Basu v. State of West Bengal* (1996): 186 passages;
  - *Arnesh Kumar v. State of Bihar* (2014): 52 passages.
  - Passages are about 480 characters and overlap with their neighbours.
- **Dataset:** `dataset/questions.json`, with 30 questions (12 Arnesh Kumar, 17 D.K. Basu, 1 spanning both) and **100 labelled relevant passages** (89 distinct; 1–6 per question, mean 3.33).
  - All questions search the whole corpus.
  - Dataset SHA-256: `a37c1845…`, recorded in `run_config.json`.
- **How the labels were made:**
  - I (Claude, the AI assistant) read every passage of both judgments in order *before any retrieval run*, then wrote the questions and marked as relevant every passage containing a substantive part of the answer.
  - Because passages overlap, an answer split across a boundary marks both passages.
  - No system ranking or keyword search was used to choose questions or labels. Each label carries a verification note.
  - `dataset/labels_audit.csv` lists every labelled passage with its full text for review.
  - **The labels have not been checked by a human.** That should be done before the results are relied on.

## 4. Experiments

| ID | What is compared | Candidate set | Purpose |
|---|---|---|---|
| **A** | BM25 vs the full hybrid pipeline, query rewrite **off** | Each system's own (BM25: 238; hybrid: 12) | End-to-end, as deployed |
| **A2** | As A, with the live LLM query rewrite (Groq `openai/gpt-oss-20b`) | BM25: 238; hybrid: 12–23 | Production behaviour; rewrites saved to `rewrites.json`; a replay run reproduced identical rankings for all 60 (question, system) pairs |
| **B1** | BM25 ranking vs hybrid ranking (RRF + rerank) | **Identical:** all 238 passages | Ranking quality alone |
| **B2** | BM25 ranking vs hybrid ranking | **Identical:** the production dense pool (12 passages) | Ranking quality given production candidates |

All metrics use cutoffs 5 and 10 (MRR@10). B pools are built without labels. B latency is ranking time only.

## 5. Results

### Effectiveness (hybrid minus BM25)

Differences are in percentage points (pp). Relative change is shown because every BM25 value is non-zero. The 95% confidence intervals use a paired bootstrap over questions (10,000 resamples), and *p* is an exact two-sided sign test. Both are exploratory.

| Exp. | Metric | BM25 | Hybrid | Difference | Relative | 95% CI (pp) | Questions H > B / B > H / tie | Sign *p* |
|---|---|---|---|---|---|---|---|---|
| A | Recall@5 | 0.474 | 0.427 | −4.7 pp | −9.8% | [−19.9, +9.8] | 8 / 10 / 12 | 0.81 |
| A | Recall@10 | 0.569 | 0.445 | −12.4 pp | −21.9% | [−28.2, +2.7] | 6 / 11 / 13 | 0.33 |
| A | MRR@10 | 0.700 | 0.675 | −2.5 pp | −3.5% | [−19.7, +13.9] | 5 / 4 / 21 | 1.00 |
| A2 | Recall@5 | 0.474 | 0.443 | −3.1 pp | −6.6% | [−18.2, +11.3] | 9 / 8 / 13 | 1.00 |
| A2 | Recall@10 | 0.569 | 0.485 | −8.4 pp | −14.8% | [−24.7, +6.9] | 7 / 9 / 14 | 0.80 |
| A2 | MRR@10 | 0.700 | 0.682 | −1.8 pp | −2.6% | [−18.7, +15.2] | 5 / 4 / 21 | 1.00 |
| **B1** | Recall@5 | 0.474 | **0.663** | **+18.9 pp** | +40.0% | [+9.3, +28.7] | 16 / 3 / 11 | 0.004 |
| **B1** | Recall@10 | 0.569 | **0.777** | **+20.8 pp** | +36.5% | [+8.4, +33.7] | 15 / 3 / 12 | 0.008 |
| **B1** | MRR@10 | 0.700 | **0.811** | **+11.2 pp** | +16.0% | [+0.7, +23.3] | 6 / 1 / 23 | 0.13 |
| B2 | Recall@5 | 0.352 | 0.427 | +7.5 pp | +21.3% | [+2.3, +14.0] | 7 / 0 / 23 | 0.016 |
| B2 | Recall@10 | 0.439 | 0.445 | +0.6 pp | +1.3% | [+0.0, +1.7] | 1 / 0 / 29 | 1.00 |
| B2 | MRR@10 | 0.619 | 0.675 | +5.6 pp | +9.0% | [−3.8, +15.9] | 4 / 2 / 24 | 0.69 |

Questions with at least one relevant passage in the top 10:

| | BM25 | Hybrid |
|---|---|---|
| A | 24 / 30 | 22 / 30 |
| A2 | 24 / 30 | 23 / 30 |
| B1 | 24 / 30 | 27 / 30 |
| B2 | 22 / 30 | 22 / 30 |

### Candidate generation vs ranking

| | Candidates per question | Candidate recall (labelled passages present in the pool) | Recall@10 |
|---|---|---|---|
| BM25 (A) | 238 | 1.000 | 0.569 |
| Hybrid (A, no rewrite) | 12 | **0.445** | 0.445 |
| Hybrid (A2, with rewrite) | 12–23 (mean 17.2) | 0.492 | 0.485 |
| Hybrid ranking over all passages (B1) | 238 | 1.000 | 0.777 |

### Latency (milliseconds, per question; 30 questions; one CPU machine)

| | Mean | Median | p95 |
|---|---|---|---|
| A: BM25 (index built per query over 238 passages, as the production function does) | 9.6 | 9.3 | 12.7 |
| A: hybrid (dense 12 + fusion + rerank) | 211.1 | 202.7 | 284.8 |
| A2: hybrid incl. LLM query rewrite | 1,099.1 | 1,049.2 | 1,619.2 |
| B1: hybrid ranking only (rerank of 238 passages) | 3,803.6 | 3,796.0 | 4,136.3 |
| B2: hybrid ranking only (12 passages) | 163.0 | 159.2 | 215.8 |

Models were warmed up before timing. Latency excludes the LLM answer generation.

## 6. Answers

1. **Recall@5:** end to end, hybrid did **not** beat BM25 (0.427 vs 0.474, −4.7 pp; with rewrite −3.1 pp). Given the same candidates, hybrid ranking did beat BM25 (+18.9 pp on all passages; +7.5 pp on the production pool).
2. **Recall@10:** end to end, **no** (0.445 vs 0.569, −12.4 pp; with rewrite −8.4 pp). With the same candidates, yes on all passages (+20.8 pp); on the 12-passage pool both are capped by the pool (+0.6 pp).
3. **MRR@10:** end to end, slightly lower (−2.5 pp; −1.8 pp with rewrite) and not distinguishable from zero. With the same candidates, higher: +11.2 pp on all passages, +5.6 pp on the production pool.
4. **Latency cost:**
   - BM25: about 10 ms.
   - Hybrid pipeline: about 0.2 s, or about 1.1 s with the LLM rewrite (roughly 20× and 110× BM25).
   - Hybrid ranking over the whole corpus: about 3.8 s per question.
5. **Where hybrid helped (A, Recall@10):** ak03, ak06, dk04, dk08, dk09, dk13. These are paraphrased questions such as "misuse of the dowry-harassment provision" (ak03) and "why prosecutions end in acquittal" (dk08). Hybrid also ranked a relevant passage higher (better RR@10) on ak03, dk02, dk09, dk13, dk17.
6. **Where it regressed (A, Recall@10):** ak05, ak08, ak11, x01, dk05, dk06, dk10, dk12, dk14, dk15, dk16.
   - In **all 11**, the relevant passages BM25 found were missing from the hybrid's 12 dense candidates.
   - In 8 of them (ak05, ak08, ak11, dk05, dk06, dk12, dk14, dk16), hybrid ranking over all passages (B1) recovers them.
7. **Candidate generation vs ranking:**
   - **The end-to-end deficit is a candidate-generation effect.** On every one of the 30 questions, the hybrid's Recall@10 equals its candidate recall: given 12 candidates, the ranker places every relevant one in the top 10.
   - The dense pool contains only 44.5% of the relevant passages (49.2% with rewrites).
   - When candidate generation is equalised, the hybrid ranking stages are better than BM25: B1 shows +20.8 pp Recall@10, and B2 shows +7.5 pp Recall@5 on the production pool.
   - Hypothesis (not tested): enlarging the unscoped dense pool (e.g. `TOP_K_RETRIEVAL`), or adding BM25 candidates to the pool before RRF, would recover most of the gap at a latency cost.
8. **Strength of evidence:** preliminary.
   - **No superiority claim for the deployed end-to-end pipeline is supported.** It scored lower than BM25 here, though not significantly (every interval includes 0).
   - **The hybrid ranking stages show a consistent advantage under matched candidates.** B1's Recall@5 and Recall@10 intervals exclude 0, with sign-test *p* < 0.01. This rests on 30 questions over 2 judgments with AI-assigned labels, so treat it as indicative, not established.

### Questions no system answered

Four questions (ak10, ak12, dk01, dk07) have no relevant passage in either system's top 10 end to end; ak12 is recovered in B1. In each case the top results are adjacent passages from the right judgment:
- **ak10:** the passage introducing the directions, just before the penalties.
- **dk01:** the *second* letter (Johri's), which the labels exclude.
- **dk07:** the facts and High Court stage of the Shyamsunder Trivedi case, rather than the final decision.

These are near-misses under strict labels, worth reviewing.

## 7. Limitations

- **Corpus:** only 2 judgments (238 passages), so the "global" search space is small and homogeneous (both about arrest and custody). Results may not generalise to a larger, more varied corpus.
- **Questions and labels:** 30 questions, labelled by an AI assistant rather than legal experts, without inter-annotator agreement. Questions were written by the same person who labelled them.
- **Statistics:** the confidence intervals and sign tests are exploratory, with no correction for multiple comparisons across 12 tests.
- **Baseline fairness:**
  - BM25 here searches the whole corpus, which the product does not do.
  - Experiment A therefore compares a stronger-than-deployed lexical baseline with the deployed hybrid. Experiment B is the like-for-like ranking comparison.
- **Latency:** measured on one Windows CPU machine with the backend also running. BM25 timing includes building its index per query (as `_bm25_rank` does). A2 latency includes a network LLM call.
- **Determinism:** A, B1 and B2 are deterministic (rewrite off). A2 uses the live LLM, but its rewrites are saved and the replay reproduced identical rankings.

## 8. Reproducing

From `backend/`:

```
.venv/Scripts/python.exe scripts/run_retrieval_benchmark.py --dataset ../benchmark_results/retrieval_2026-10-12/dataset/questions.json --out <dir> --rewrite off                          # A
.venv/Scripts/python.exe scripts/run_retrieval_benchmark.py ... --rewrite off --experiment matched_all     # B1
.venv/Scripts/python.exe scripts/run_retrieval_benchmark.py ... --rewrite off --experiment matched_dense   # B2
.venv/Scripts/python.exe scripts/run_retrieval_benchmark.py ... --replay-rewrites ../benchmark_results/retrieval_2026-10-12/rewrites.json   # A2, reproducibly
```

Then, in this folder, run `python analyze.py` and `python make_chart.py`.

**Data safety:**
- The benchmark is read-only: Chroma is opened with `get_collection` behind a write-blocking wrapper, there is no database access, and caches stay in process.
- Collection fingerprint (IDs, text, metadata and embeddings), SHA-256: `7d51d44b1e1873ab5ed8460fb61a56b64c5f7d506260113fc7fed75c5f57c0f8`. It was identical before and after the experiments (`integrity_before.txt`, `integrity_after.txt`).

## 9. Files

| File | Contents |
|---|---|
| `dataset/questions.json`, `dataset/labels_audit.csv`, `dataset/build_questions.py` | Questions, labels with source text, generator |
| `exp_A_*`, `exp_A2_*`, `exp_A2_replay_check`, `exp_B1_*`, `exp_B2_*` | Raw outputs of each run (aggregate, per question, config, rewrites) |
| `aggregate_metrics.csv`, `per_question.csv` | All experiments combined |
| `comparisons.csv`, `question_outcomes.csv` | Differences, intervals and per-question outcomes |
| `run_config.json`, `rewrites.json` | Configurations of all runs; A2 rewrites |
| `results_chart.png` / `.svg` | Chart of A and B1 |
| `presentation_summary.md` | Presentation-ready summary |
