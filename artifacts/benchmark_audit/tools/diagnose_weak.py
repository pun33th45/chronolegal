"""Question-level failure diagnosis from a stage trace (stage_trace.py).

For each question and each relevant passage: is it in BM25's top 10, the
dense candidates, the lexical candidates, the fused pool, and the reranked
top 10 (and at what rerank rank)? Then a failure class per weak question:
  candidate-generation  some relevant passage never reached the pool
  ranking               relevant passage(s) in the pool but outside the top 10,
                        or first relevant rank > 3 although one was pooled
  query-rewrite         (only with evidence from a rewrite comparison file)
  label-review          flagged for human review (evidence listed), labels kept
Writes JSON + a Markdown table. Usage: python diagnose_weak.py <trace.json> <out_prefix> [replay_trace.json]
"""
import json, sys

T = json.load(open(sys.argv[1], encoding="utf-8"))
out_prefix = sys.argv[2]
RP = {q["id"]: q for q in json.load(open(sys.argv[3], encoding="utf-8"))["questions"]} if len(sys.argv) > 3 else {}


def rec(ids, rel, k=10):
    return len(set(ids[:k]) & set(rel)) / len(rel)


def rr(ids, rel, k=10):
    for i, p in enumerate(ids[:k], 1):
        if p in rel:
            return 1 / i
    return 0.0


def short(pid):
    case = {"6b976662": "RCP", "7ae65c23": "DKB", "9a419de9": "PS", "dde485b2": "AK"}
    c, n = pid.split("__chunk_")
    return f"{case.get(c[-8:], c[-8:])}#{n}"


rows = []
for q in T["questions"]:
    rel = q["relevant"]
    dense = set(sum(q["dense"], []))
    lex, pool, top, bm = set(q["lexical"]), q["pool_rrf_order"], q["reranked_top10"], q["bm25_top10"]
    per = []
    for p in rel:
        per.append({"passage": short(p), "bm25_top10": p in bm, "dense": p in dense, "lexical": p in lex,
                    "pool": p in pool, "reranked_top10": p in top,
                    "rerank_rank_in_pool": q["rerank_rank_of_pool"].get(p, [None])[0]})
    h10, b10, hrr, brr = rec(top, rel), rec(bm, rel), rr(top, rel), rr(bm, rel)
    if h10 == 0 and b10 == 0:
        outcome = "both missed"
    elif (h10, hrr) > (b10, brr):
        outcome = "ChronoLegal better"
    elif (h10, hrr) < (b10, brr):
        outcome = "BM25 better"
    else:
        outcome = "tie"
    ceiling = h10 == 1 and hrr == 1 and b10 == 1 and brr == 1
    first = next((i for i, p in enumerate(top, 1) if p in rel), None)
    not_pooled = [x["passage"] for x in per if not x["pool"]]
    pooled_not_top = [x["passage"] for x in per if x["pool"] and not x["reranked_top10"]]
    weak = outcome in ("both missed", "BM25 better") or (outcome == "tie" and not ceiling) or not_pooled or pooled_not_top or (first and first > 3)
    classes, evidence = [], []
    if not_pooled:
        classes.append("candidate-generation")
        evidence.append(f"{len(not_pooled)}/{len(rel)} relevant never reached the pool ({', '.join(not_pooled)}); "
                        f"of these, in BM25 top-10: {sum(1 for x in per if not x['pool'] and x['bm25_top10'])}")
    if pooled_not_top:
        classes.append("ranking")
        evidence.append(f"pooled but reranked outside top 10: {', '.join(pooled_not_top)} (rerank ranks "
                        f"{[x['rerank_rank_in_pool'] for x in per if x['passage'] in pooled_not_top]})")
    if first and first > 3:
        classes.append("ranking")
        evidence.append(f"first relevant passage at rank {first}")
    if RP:
        r = RP.get(q["id"])
        if r:
            rh = rec(r["reranked_top10"], rel)
            if abs(rh - h10) > 1e-9:
                classes.append("query-rewrite")
                evidence.append(f"replayed LLM rewrite changes R@10 {h10:.2f} -> {rh:.2f}")
    rows.append({"id": q["id"], "question": q["question"], "outcome": outcome, "tie_at_ceiling": ceiling, "weak": bool(weak),
                 "chronolegal": {"R@10": round(h10, 3), "RR": round(hrr, 3), "first_rank": first},
                 "bm25": {"R@10": round(b10, 3), "RR": round(brr, 3)}, "relevant": per,
                 "classes": sorted(set(classes)) or (["none (tie at ceiling)"] if ceiling else ["unresolved"]),
                 "evidence": evidence, "ms": q["ms"]})

json.dump(rows, open(out_prefix + ".json", "w", encoding="utf-8"), indent=1)
with open(out_prefix + ".md", "w", encoding="utf-8") as f:
    f.write("| Q | Outcome | ChronoLegal R@10 / RR / first | BM25 R@10 / RR | Relevant passages: BM25 top-10 · dense · lexical · pool · reranked top-10 | Class | Evidence |\n|---|---|---|---|---|---|---|\n")
    for r in rows:
        if not r["weak"]:
            continue
        cells = "<br>".join(f"{x['passage']}: {'B' if x['bm25_top10'] else '·'} {'D' if x['dense'] else '·'} {'L' if x['lexical'] else '·'} {'P' if x['pool'] else '·'} {'R' if x['reranked_top10'] else '·'}"
                            for x in r["relevant"])
        c, b = r["chronolegal"], r["bm25"]
        f.write(f"| {r['id']} | {r['outcome']} | {c['R@10']:.2f} / {c['RR']:.2f} / {c['first_rank'] or '—'} | {b['R@10']:.2f} / {b['RR']:.2f} | {cells} | {', '.join(r['classes'])} | {'; '.join(r['evidence'])} |\n")
from collections import Counter
print("outcomes:", Counter(r["outcome"] for r in rows))
print("weak questions:", sum(r["weak"] for r in rows), "| ties at ceiling:", sum(r["tie_at_ceiling"] for r in rows))
print("classes:", Counter(c for r in rows if r["weak"] for c in r["classes"]))
tot = sum(len(r["relevant"]) for r in rows)
print(f"relevant passages {tot}: in pool {sum(x['pool'] for r in rows for x in r['relevant'])}, dense {sum(x['dense'] for r in rows for x in r['relevant'])}, "
      f"lexical {sum(x['lexical'] for r in rows for x in r['relevant'])}, BM25 top-10 {sum(x['bm25_top10'] for r in rows for x in r['relevant'])}, "
      f"reranked top-10 {sum(x['reranked_top10'] for r in rows for x in r['relevant'])}")
for r in rows:
    if r["weak"]:
        print(r["id"], r["outcome"], r["classes"], "|", "; ".join(r["evidence"])[:230])
