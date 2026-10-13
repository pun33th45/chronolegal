"""Summaries of exp_results.json: metrics per config on all / tune / holdout,
candidate recall, latency (median, p95, per stage), per-question changes vs
the production config, BM25 wins, and where missed passages are lost."""
import json, statistics, sys

R = json.load(open(sys.argv[1], encoding="utf-8"))
rel = {k: set(v) for k, v in R["relevant"].items()}
tune, hold = set(R["split"]["tune"]), set(R["split"]["holdout"])
PARTS = {"all": set(rel), "tune": tune, "hold": hold}


def rec(ranked, qid, k):
    return len(set(ranked[:k]) & rel[qid]) / len(rel[qid])


def rr(ranked, qid, k=10):
    for i, p in enumerate(ranked[:k]):
        if p in rel[qid]:
            return 1 / (i + 1)
    return 0.0


def p95(xs):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(0.95 * (len(xs) - 1))))]


def summary(rows, part):
    rows = [r for r in rows if r["id"] in PARTS[part]]
    m = lambda f: round(sum(f(r) for r in rows) / len(rows), 3)  # noqa: E731
    out = {"n": len(rows), "R@5": m(lambda r: rec(r["ranked"], r["id"], 5)), "R@10": m(lambda r: rec(r["ranked"], r["id"], 10)),
           "MRR": m(lambda r: rr(r["ranked"], r["id"])), "p50": round(statistics.median(r["latency_ms"] for r in rows)),
           "p95": round(p95([r["latency_ms"] for r in rows]))}
    if "candidates" in rows[0] and isinstance(rows[0]["candidates"], list):
        out["candR"] = m(lambda r: len(set(r["candidates"]) & rel[r["id"]]) / len(rel[r["id"]]))
        out["cand"] = round(sum(len(r["candidates"]) for r in rows) / len(rows), 1)
    return out


def score(r):
    return (rec(r["ranked"], r["id"], 10), rr(r["ranked"], r["id"]))


bm = {r["id"]: r for r in R["bm25"]}
base = {r["id"]: r for r in R["configs"]["base"]["rows"]}

print("config            part  n   R@5   R@10  MRR   candR  cand   p50   p95   vs base (+/-, by R@10 then RR)")
for part in ("all", "tune", "hold"):
    s = summary(R["bm25"], part)
    print(f"{'bm25':<17} {part:<5} {s['n']:<3} {s['R@5']:.3f} {s['R@10']:.3f} {s['MRR']:.3f}   {'':>5}  {'':>5}  {s['p50']:>4}  {s['p95']:>4}")
for name, c in R["configs"].items():
    for part in ("all", "tune", "hold"):
        s = summary(c["rows"], part)
        rows = {r["id"]: r for r in c["rows"]}
        ids = PARTS[part]
        up = sum(score(rows[i]) > score(base[i]) for i in ids)
        down = sum(score(rows[i]) < score(base[i]) for i in ids)
        print(f"{name:<17} {part:<5} {s['n']:<3} {s['R@5']:.3f} {s['R@10']:.3f} {s['MRR']:.3f}   {s.get('candR', 0):.3f}  {s.get('cand', 0):>5}  {s['p50']:>4}  {s['p95']:>4}   +{up}/-{down}")
    print()

# Stage latency for the production config.
st = [r["stages"] for r in R["configs"]["base"]["rows"]]
print("base stage medians (ms):", {k: round(statistics.median(x[k] for x in st), 1) for k in st[0]})
print("base stage p95 (ms):    ", {k: round(p95([x[k] for x in st]), 1) for k in st[0]})
st = [r["stages"] for r in R["configs"]["base_repeat"]["rows"]]
print("repeat stage medians:   ", {k: round(statistics.median(x[k] for x in st), 1) for k in st[0]})

# BM25 wins and misses at the production config.
print("\nper question at base (R@10 / RR): hybrid vs bm25; pool misses = relevant not in candidates; rank misses = in candidates but not top 10")
pool_miss = rank_miss = 0
for qid in sorted(rel):
    h, b = base[qid], bm[qid]
    cands = set(h["candidates"])
    pm = len(rel[qid] - cands)
    rm = len((rel[qid] & cands) - set(h["ranked"][:10]))
    pool_miss += pm
    rank_miss += rm
    tag = "BM25 WINS" if score(b) > score(h) else ("hybrid wins" if score(h) > score(b) else "tie")
    print(f"  {qid} [{'T' if qid in tune else 'H'}] hyb {rec(h['ranked'], qid, 10):.2f}/{rr(h['ranked'], qid):.2f}  bm25 {rec(b['ranked'], qid, 10):.2f}/{rr(b['ranked'], qid):.2f}  rel {len(rel[qid])} pool-miss {pm} rank-miss {rm}  {tag}")
print(f"total relevant {sum(len(v) for v in rel.values())}: lost before ranking {pool_miss}, lost in ranking {rank_miss}")

# Rerank: relevance of the top 10 before (fused order) vs after reranking.
nr = {r["id"]: r for r in R["configs"]["norerank"]["rows"]}
for part in ("all", "tune", "hold"):
    ids = PARTS[part]
    pre = sum(rec(nr[i]["ranked"], i, 10) for i in ids) / len(ids)
    post = sum(rec(base[i]["ranked"], i, 10) for i in ids) / len(ids)
    pre_rr = sum(rr(nr[i]["ranked"], i) for i in ids) / len(ids)
    post_rr = sum(rr(base[i]["ranked"], i) for i in ids) / len(ids)
    print(f"rerank effect {part}: R@10 {pre:.3f} -> {post:.3f}, MRR {pre_rr:.3f} -> {post_rr:.3f}")

# Replay vs off, per question.
rp = {r["id"]: r for r in R["configs"]["replay"]["rows"]}
helps = [q for q in rel if score(rp[q]) > score(base[q])]
hurts = [q for q in rel if score(rp[q]) < score(base[q])]
print(f"\nrewrite replay vs off: helps {len(helps)} {sorted(helps)}; hurts {len(hurts)} {sorted(hurts)}")
# RRF with reranking: identical rankings?
r20 = {r["id"]: r for r in R["configs"]["rrf20"]["rows"]}
print("rrf20 with rerank: identical top-10 on", sum(r20[q]["ranked"] == base[q]["ranked"] for q in rel), "of", len(rel), "questions")
print("fingerprint unchanged during experiments:", R["fingerprint_before"] == R["fingerprint_after"])
