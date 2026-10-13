import json, statistics, sys

R = json.load(open(sys.argv[1], encoding="utf-8"))
rel = {k: set(v) for k, v in R["relevant"].items()}
tune, hold = set(R["split"]["tune"]), set(R["split"]["holdout"])
PARTS = {"all": set(rel), "tune": tune, "hold": hold}
rec = lambda ranked, q, k: len(set(ranked[:k]) & rel[q]) / len(rel[q])  # noqa: E731


def rr(ranked, q, k=10):
    for i, p in enumerate(ranked[:k]):
        if p in rel[q]:
            return 1 / (i + 1)
    return 0.0


def p95(xs):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(0.95 * (len(xs) - 1))))]


score = lambda r: (rec(r["ranked"], r["id"], 10), rr(r["ranked"], r["id"]))  # noqa: E731
base = {r["id"]: r for r in R["configs"]["base"]["rows"]}
mean = lambda xs: sum(xs) / len(xs)  # noqa: E731

print("config          part  R@5   R@10  MRR    poolR  rerankedR  pool  reranked  +/- vs base (questions)")
for part in ("all", "tune", "hold"):
    ids = PARTS[part]
    b = {r["id"]: r for r in R["bm25"]}
    print(f"{'bm25':<15} {part:<5} {mean([rec(b[i]['ranked'], i, 5) for i in ids]):.3f} {mean([rec(b[i]['ranked'], i, 10) for i in ids]):.3f} {mean([rr(b[i]['ranked'], i) for i in ids]):.3f}")
for name, c in R["configs"].items():
    rows = {r["id"]: r for r in c["rows"]}
    for part in ("all", "tune", "hold"):
        ids = PARTS[part]
        m5 = mean([rec(rows[i]["ranked"], i, 5) for i in ids])
        m10 = mean([rec(rows[i]["ranked"], i, 10) for i in ids])
        mrr = mean([rr(rows[i]["ranked"], i) for i in ids])
        poolr = mean([len(set(rows[i]["pool"]) & rel[i]) / len(rel[i]) for i in ids])
        rrkr = mean([len(set(rows[i]["candidates"]) & rel[i]) / len(rel[i]) for i in ids])
        pool = mean([len(rows[i]["pool"]) for i in ids])
        rrk = mean([len(rows[i]["candidates"]) for i in ids])
        up = [i for i in sorted(ids) if score(rows[i]) > score(base[i])]
        down = [i for i in sorted(ids) if score(rows[i]) < score(base[i])]
        print(f"{name:<15} {part:<5} {m5:.3f} {m10:.3f} {mrr:.3f}  {poolr:.3f}  {rrkr:.3f}      {pool:5.1f} {rrk:6.1f}    +{len(up)}/-{len(down)} {down if down else ''}")
    print()

print("latency over the interleaved rounds (each round: 30 uncached questions)")
print("config          median of round medians   round medians          pooled p95")
for name, rounds in R["latency_rounds"].items():
    meds = [statistics.median(r) for r in rounds]
    pooled = [x for r in rounds for x in r]
    print(f"{name:<15} {statistics.median(meds):8.0f} ms              {[round(m) for m in meds]}   {p95(pooled):6.0f} ms")
b = {r["id"]: r for r in R["bm25"]}
print(f"bm25 (single pass) median {statistics.median(r['latency_ms'] for r in R['bm25']):.0f} ms, p95 {p95([r['latency_ms'] for r in R['bm25']]):.0f} ms")
print("fingerprint unchanged:", R["fingerprint_before"] == R["fingerprint_after"])
