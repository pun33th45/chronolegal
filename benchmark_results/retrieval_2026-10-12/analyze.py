"""Combine the experiment outputs and analyse them (stdlib only, read-only).

Writes, next to this file:
  aggregate_metrics.csv   all experiments, one row per (experiment, system)
  per_question.csv        all experiments, one row per (experiment, question, system)
  comparisons.csv         hybrid minus BM25 per experiment and metric: difference in
                          percentage points, relative change (only when the BM25
                          value is non-zero), paired bootstrap 95% CI, exact sign test
  question_outcomes.csv   per question: BM25 vs hybrid recall@10 / RR@10 in each experiment
  run_config.json         the run_config of every experiment, keyed by experiment
  rewrites.json           the LLM rewrites used in experiment A2 (replayable)

Statistics are exploratory: 30 questions over a 2-judgment corpus.
"""
import csv
import json
import math
import random
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXPERIMENTS = {
    "A_end_to_end_no_rewrite": ("exp_A_end_to_end_no_rewrite", "bm25", "hybrid"),
    "A2_end_to_end_llm_rewrite": ("exp_A2_end_to_end_llm_rewrite", "bm25", "hybrid"),
    "B1_matched_all_passages": ("exp_B1_matched_all_passages", "bm25@all", "hybrid@all"),
    "B2_matched_dense_pool": ("exp_B2_matched_dense_pool", "bm25@dense", "hybrid@dense"),
}
METRICS = [("recall@5", "Recall@5"), ("recall@10", "Recall@10"), ("rr@10", "MRR@10")]
B, SEED = 10_000, 20261012


def read(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write(path, rows, fields=None):
    fields = fields or list(rows[0].keys())
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def bootstrap_ci(diffs, rng):
    n = len(diffs)
    means = sorted(statistics.fmean(diffs[rng.randrange(n)] for _ in range(n)) for _ in range(B))
    return means[int(0.025 * B)], means[int(0.975 * B) - 1]


def sign_test(diffs):
    """Exact two-sided binomial sign test over non-zero differences."""
    pos, neg = sum(d > 0 for d in diffs), sum(d < 0 for d in diffs)
    n = pos + neg
    if n == 0:
        return pos, neg, 1.0
    k = min(pos, neg)
    p = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return pos, neg, min(1.0, 2 * p)


agg_all, pq_all, configs, comparisons, outcomes = [], [], {}, [], {}
rng = random.Random(SEED)
for exp, (folder, bm25, hybrid) in EXPERIMENTS.items():
    d = ROOT / folder
    for row in read(d / "aggregate_metrics.csv"):
        agg_all.append({"experiment": exp, **row})
    rows = read(d / "per_question.csv")
    for row in rows:
        pq_all.append({"experiment": exp, **row})
    configs[exp] = json.loads((d / "run_config.json").read_text(encoding="utf-8"))
    by = {(r["question_id"], r["system"]): r for r in rows}
    qids = list(dict.fromkeys(r["question_id"] for r in rows))
    for key, label in METRICS:
        b = [float(by[(q, bm25)][key]) for q in qids]
        h = [float(by[(q, hybrid)][key]) for q in qids]
        diffs = [y - x for x, y in zip(b, h)]
        mb, mh = statistics.fmean(b), statistics.fmean(h)
        lo, hi = bootstrap_ci(diffs, rng)
        pos, neg, p = sign_test(diffs)
        comparisons.append({
            "experiment": exp, "metric": label, "bm25": round(mb, 4), "hybrid": round(mh, 4),
            "difference_pp": round((mh - mb) * 100, 1),
            "relative_change_pct": round((mh - mb) / mb * 100, 1) if mb else "",
            "bootstrap95_low_pp": round(lo * 100, 1), "bootstrap95_high_pp": round(hi * 100, 1),
            "questions_hybrid_better": pos, "questions_bm25_better": neg, "questions_tied": len(diffs) - pos - neg,
            "sign_test_p_two_sided": round(p, 4),
        })
    for q in qids:
        o = outcomes.setdefault(q, {"question_id": q, "question": by[(q, bm25)]["question"]})
        for key, short in (("recall@10", "R10"), ("rr@10", "RR10")):
            o[f"{exp}:{short}:bm25"] = by[(q, bm25)][key]
            o[f"{exp}:{short}:hybrid"] = by[(q, hybrid)][key]
        if "candidate_recall" in by[(q, hybrid)]:
            o[f"{exp}:hybrid_candidate_recall"] = by[(q, hybrid)]["candidate_recall"]

write(ROOT / "aggregate_metrics.csv", agg_all, list(dict.fromkeys(k for r in agg_all for k in r)))
write(ROOT / "per_question.csv", pq_all, list(dict.fromkeys(k for r in pq_all for k in r)))
write(ROOT / "comparisons.csv", comparisons)
write(ROOT / "question_outcomes.csv", list(outcomes.values()), list(dict.fromkeys(k for r in outcomes.values() for k in r)))
(ROOT / "run_config.json").write_text(json.dumps(configs, indent=1, default=str), encoding="utf-8")
(ROOT / "rewrites.json").write_text((ROOT / "exp_A2_end_to_end_llm_rewrite" / "rewrites.json").read_text(encoding="utf-8"), encoding="utf-8")

for c in comparisons:
    rel = f"{c['relative_change_pct']:+}%" if c["relative_change_pct"] != "" else "n/a"
    print(f"{c['experiment']:28} {c['metric']:9} BM25 {c['bm25']:.3f}  hybrid {c['hybrid']:.3f}  "
          f"diff {c['difference_pp']:+.1f} pp (rel {rel})  95% CI [{c['bootstrap95_low_pp']:+.1f}, {c['bootstrap95_high_pp']:+.1f}] pp  "
          f"better H/B/tie {c['questions_hybrid_better']}/{c['questions_bm25_better']}/{c['questions_tied']}  sign p={c['sign_test_p_two_sided']}")
