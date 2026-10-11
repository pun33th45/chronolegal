"""Calibrate the Search page's relevance bands (frontend/src/lib/relevance.ts).

Runs ~20 realistic queries through the search service's own steps (query
rewrite, vector retrieval, cross-encoder rerank of ALL candidates) and prints:

* the reranker score distribution for on-topic vs off-topic queries,
* how the current cut-offs split them into High / Medium / Low,
* the top-3 passages per query (to sanity-check what each band contains),
* optionally (--compare-rerank N) the top-5 / top-10 agreement between
  reranking all candidates and only the N closest by vector distance.

READ-ONLY: calls the service directly, not the endpoint, so it writes no
search_logs rows and nothing else. It does call the query-rewrite LLM once
per query. Run with the backend stopped or running — it only reads Chroma.

The default queries suit the corpus it was first calibrated on (D.K. Basu
v. State of West Bengal only). Re-calibrate once 20-30 judgments are
indexed, with a queries file that fits the new corpus:

    .venv/Scripts/python.exe scripts/calibrate_relevance.py
    .venv/Scripts/python.exe scripts/calibrate_relevance.py --queries my_queries.json --high 0.8 --medium 0.2
    .venv/Scripts/python.exe scripts/calibrate_relevance.py --compare-rerank 25

my_queries.json: {"on_topic": ["…", …], "off_topic": ["…", …]}
Good bands: off-topic results (almost) never High; most on-topic top-1
results High.
"""

import argparse
import asyncio
import json
import os
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")

from app.services.ai.query_rewriter import rewrite_query  # noqa: E402
from app.services.ai.search_service import SearchService  # noqa: E402

ON_TOPIC = [
    "rights of an arrested person to inform a relative",
    "compensation for custodial death under Article 32",
    "duty of police to prepare an arrest memo",
    "medical examination of detainee every 48 hours",
    "handcuffing and torture in police custody",
    "police officers must wear visible identification during arrest",
    "custodial violence violates Article 21",
    "arrestee entitled to meet a lawyer during interrogation",
    "sovereign immunity no defence to compensation for violation of fundamental rights",
    "requirements laid down in D.K. Basu guidelines",
    "information about arrest to be sent to police control room",
    "third degree methods by police",
    "monetary compensation as public law remedy",
    "deaths in police lock-up",
]
OFF_TOPIC = [
    "basic structure doctrine Kesavananda Bharati",
    "dowry death presumption under Section 113B Evidence Act",
    "land acquisition compensation market value",
    "trademark infringement passing off",
    "income tax deduction for charitable trusts",
    "divorce on ground of cruelty Hindu Marriage Act",
]
N_RESULTS = 30  # per query, as SearchService.search uses for top_k=10


def band(score: float, high: float, medium: float) -> str:
    return "High" if score >= high else "Medium" if score >= medium else "Low"


def describe(values: list[float]) -> str:
    v = sorted(values)
    if not v:
        return "n=0"
    return (f"n={len(v)} min={v[0]:.3f} p25={v[len(v) // 4]:.3f} median={statistics.median(v):.3f} "
            f"p75={v[3 * len(v) // 4]:.3f} max={v[-1]:.3f}")


async def main(args) -> int:
    on, off = ON_TOPIC, OFF_TOPIC
    if args.queries:
        data = json.loads(Path(args.queries).read_text(encoding="utf-8"))
        on, off = data["on_topic"], data["off_topic"]

    svc = SearchService()
    rows = []
    for q in on + off:
        rewritten = await rewrite_query(q)
        queries = [q] if rewritten == q else [q, rewritten]
        raws = await asyncio.gather(*(svc.embedder.similarity_search(query=x, n_results=N_RESULTS) for x in queries))
        docs, metas, _ = svc._merge_candidates(raws)  # ordered by vector distance
        full = await svc.reranker.rerank(q, docs)
        row = {"query": q, "on_topic": q in on, "candidates": len(docs),
               "top10": [s for _, s in full[:10]],
               "top3": [(s, metas[i].get("case_name"), metas[i].get("chunk_index"), docs[i][:120].replace("\n", " "))
                        for i, s in full[:3]]}
        if args.compare_rerank:
            small = await svc.reranker.rerank(q, docs[: args.compare_rerank])
            a, b = [i for i, _ in full[:10]], [i for i, _ in small[:10]]
            row["top5_same"] = a[:5] == b[:5]
            row["top10_overlap"] = len(set(a) & set(b))
        rows.append(row)
        print(f"{'ON ' if row['on_topic'] else 'OFF'} cand={row['candidates']:3} "
              f"top10=[{', '.join(f'{s:.3f}' for s in row['top10'])}]  {q}", flush=True)
        if args.show_passages:
            for s, name, ci, text in row["top3"]:
                print(f"      {s:.3f} {band(s, args.high, args.medium):6} {name} #{ci}: {text}")

    on_rows = [r for r in rows if r["on_topic"]]
    off_rows = [r for r in rows if not r["on_topic"]]
    print("\nScore distribution")
    print("  on-topic  top-1 :", describe([r["top10"][0] for r in on_rows if r["top10"]]))
    print("  on-topic  top-10:", describe([s for r in on_rows for s in r["top10"]]))
    print("  off-topic top-1 :", describe([r["top10"][0] for r in off_rows if r["top10"]]))
    print("  off-topic top-10:", describe([s for r in off_rows for s in r["top10"]]))

    def split(rs):
        bands = [band(s, args.high, args.medium) for r in rs for s in r["top10"]]
        return "/".join(str(bands.count(b)) for b in ("High", "Medium", "Low"))

    print(f"\nBands at High >= {args.high}, Medium >= {args.medium}  (High/Medium/Low over top-10 results)")
    print(f"  on-topic : {split(on_rows)}")
    print(f"  off-topic: {split(off_rows)}   <- off-topic results should (almost) never be High")
    if args.compare_rerank:
        print(f"\nRerank all candidates vs the {args.compare_rerank} closest")
        print(f"  top-5 identical: {sum(r['top5_same'] for r in rows)}/{len(rows)}")
        print(f"  top-10 overlap : mean {statistics.mean(r['top10_overlap'] for r in rows):.1f}/10, "
              f"min {min(r['top10_overlap'] for r in rows)}/10")
    if args.out:
        Path(args.out).write_text(json.dumps(rows, indent=1), encoding="utf-8")
        print(f"\nPer-query detail written to {args.out}")
    return 0


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--queries", help='JSON file {"on_topic": [...], "off_topic": [...]}')
    p.add_argument("--high", type=float, default=0.8, help="High cut-off to evaluate (default 0.8)")
    p.add_argument("--medium", type=float, default=0.2, help="Medium cut-off to evaluate (default 0.2)")
    p.add_argument("--compare-rerank", type=int, metavar="N", help="also compare reranking only the N closest")
    p.add_argument("--show-passages", action="store_true", help="print the top-3 passages per query")
    p.add_argument("--out", help="write per-query detail as JSON")
    sys.exit(asyncio.run(main(p.parse_args())))
