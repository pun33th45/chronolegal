# Experiment C — retrieval improvements (2026-10-12)

All runs: 30 questions / 100 labelled passages (`../dataset/questions.json`, unchanged), cutoffs 5/10, MRR@10,
query rewrite off, BM25 baseline unchanged. Corpus: a read-only **copy** of the production store taken at
21:10 — 1,311 passages, 4 judgments, fingerprint `9ceda6227f8b02c6…` (unchanged before/after every run; the
live store had the same fingerprint afterwards). This is not the 1,206-passage corpus of run
`20261012T153757Z-c348bb`: Prakash Singh v. Union of India (105 passages, unlabelled) was added in between.

## Official before / after (scripts/run_retrieval_benchmark.py)

| | Recall@5 | Recall@10 | MRR@10 |
|---|---:|---:|---:|
| BM25 (unchanged) | 0.475 | 0.546 | 0.618 |
| ChronoLegal — before (`before_whitespace_tokens/`) | 0.583 | 0.627 | 0.811 |
| ChronoLegal — after (`after_punctuation_free_tokens/`) | 0.629 | 0.679 | 0.811 |

Change adopted: `app/services/ai/lexical_index.py` tokenises with lowercase alphanumeric runs instead of
whitespace, so words with punctuation attached ("custody,") match. Only ChronoLegal's lexical candidate
index changed; `RAGPipeline._bm25_rank` (BM25 baseline, RRF) still uses whitespace tokens.

## Method

* Split (session -30's, reused verbatim): deterministic, label-blind, alternating questions within each
  judgment — 16 tuning, 14 held out. Selection used the tuning half only; held-out results are reported.
* Rule fixed before looking at round-3 held-out results: highest tuning Recall@10, with no tuning question
  worse, tuning Recall@5 and MRR@10 not lower, and median latency ≤ 1.5× production.
* One factor per config (round 1–2), then combinations with the tokenizer (round 3). Settings changed in the
  experiment process only. Query-embedding cache cleared before each config (uncached latency).
* Latency: round 2 = 3, round 3 = 5 interleaved rounds in rotated order; single-pass medians vary by up to ±40 %.

## Findings (see `experiments/round*_summary.txt`)

* 37 of 100 labelled passages never reached the candidate pool; 1 was lost in ranking.
* Reranking: R@10 0.557 → 0.627, MRR 0.661 → 0.811 (without → with). RRF k has no effect while reranking is on
  (identical top-10 on 30/30 questions); it matters only with reranking off.
* Rewrite replay vs off: tuning R@10 0.635 → 0.700, held-out 0.617 → 0.624 with MRR 0.857 → 0.768, 3.4× latency.
* Tokenizer: R@10 +5.2 pp (tuning +3.2, held-out +7.7), no question worse, latency not higher.
* Snowball stemming on top: similar recall, one held-out regression (dk10), 6× slower index build.
* Dense pool with the tokenizer: 18 → R@10 0.706, 24 → 0.712, 36 → 0.757 (all questions); latency medians
  703 / 829 / 1,058 ms vs 577 ms (tokenizer alone) and 607 ms (production) in round 3.
* The rule selected tokenizer + 24 dense; on the held-out half it equals tokenizer + 18 dense (R@5 0.656,
  R@10 0.726, MRR 0.857), loses dk10 (4th relevant passage drops from rank 10 to 11, displaced by an
  unlabelled Prakash Singh passage) and is slower. Not adopted: left for a latency/quality decision.

Small evaluation (30 questions, 14 held out, labels by AI not yet human-reviewed): treat differences of one
or two questions as noise.
