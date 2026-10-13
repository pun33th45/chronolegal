"""Independent re-computation of a saved benchmark run (no project metric code).

Checks: every (question, system) pair present; per-question metrics recomputed
from relevant_ids/ranked_ids match per_question.csv; aggregates match
aggregate_metrics.csv; the API (what the dashboard renders) matches the files;
outcome classes recomputed. Usage: python verify_run.py <run_dir> <run_id> [--api]
"""
import csv, json, math, statistics, sys, urllib.request

run_dir, run_id = sys.argv[1], sys.argv[2]
rows = list(csv.DictReader(open(f"{run_dir}/per_question.csv", encoding="utf-8")))
agg = {r["system"]: r for r in csv.DictReader(open(f"{run_dir}/aggregate_metrics.csv", encoding="utf-8"))}
ds = json.load(open(json.load(open(f"{run_dir}/run_config.json", encoding="utf-8"))["dataset"]["path"], encoding="utf-8"))
labels = {q["id"]: q["relevant_passage_ids"] for q in ds["questions"]}
problems = []


def uniq(seq):
    out = []
    for x in seq:
        if x not in out:
            out.append(x)
    return out


def recall(ranked, rel, k):
    return len(set(uniq(ranked)[:k]) & set(rel)) / len(set(rel))


def first_rank(ranked, rel, k=10):
    for i, p in enumerate(uniq(ranked)[:k], 1):
        if p in set(rel):
            return i
    return None


def nearest_rank_p95(xs):
    xs = sorted(xs)
    return xs[math.ceil(0.95 * len(xs)) - 1]  # textbook nearest-rank definition


systems = sorted({r["system"] for r in rows})
pairs = {(r["question_id"], r["system"]) for r in rows}
for q in labels:
    for s in systems:
        if (q, s) not in pairs:
            problems.append(f"missing result {q}/{s}")
if len(rows) != len(pairs):
    problems.append("duplicate (question, system) rows")

recomputed = {}
for r in rows:
    rel = r["relevant_ids"].split("|")
    if sorted(rel) != sorted(labels[r["question_id"]]):
        problems.append(f"{r['question_id']}: labels in run differ from dataset")
    ranked = [x for x in r["ranked_ids"].split("|") if x]
    fr = first_rank(ranked, rel)
    m = {"recall@5": recall(ranked, rel, 5), "recall@10": recall(ranked, rel, 10), "rr@10": 1 / fr if fr else 0.0}
    for k, v in m.items():
        if abs(float(r[k]) - round(v, 4)) > 1e-9:
            problems.append(f"{r['question_id']}/{r['system']} {k}: file {r[k]} vs recomputed {v:.4f}")
    if (int(r["first_relevant_rank"]) if r["first_relevant_rank"] else None) != fr:
        problems.append(f"{r['question_id']}/{r['system']} first rank: file {r['first_relevant_rank']} vs {fr}")
    if len(ranked) != len(set(ranked)):
        problems.append(f"{r['question_id']}/{r['system']}: duplicate ranked IDs")
    recomputed[(r["question_id"], r["system"])] = {**m, "first": fr, "lat": float(r["latency_ms"])}

summary = {}
for s in systems:
    xs = [v for (q, sy), v in recomputed.items() if sy == s]
    lat = [v["lat"] for v in xs]
    summary[s] = {
        "questions": len(xs), "recall@5": sum(v["recall@5"] for v in xs) / len(xs),
        "recall@10": sum(v["recall@10"] for v in xs) / len(xs), "mrr@10": sum(v["rr@10"] for v in xs) / len(xs),
        "hits@10": sum(1 for v in xs if v["first"]), "median": statistics.median(lat), "p95_nearest_rank": nearest_rank_p95(lat),
    }
    a = agg[s]
    for k, fk in (("recall@5", "recall@5"), ("recall@10", "recall@10"), ("mrr@10", "mrr@10"), ("median", "latency_ms_median")):
        if abs(float(a[fk]) - summary[s][k]) > 6e-5:
            problems.append(f"aggregate {s} {fk}: file {a[fk]} vs recomputed {summary[s][k]:.4f}")
    if int(a["questions_with_hit@10"]) != summary[s]["hits@10"]:
        problems.append(f"aggregate {s} hits@10 mismatch")
    if abs(float(a["latency_ms_p95"]) - summary[s]["p95_nearest_rank"]) > 0.01:
        problems.append(f"aggregate {s} p95: file {a['latency_ms_p95']} vs nearest-rank {summary[s]['p95_nearest_rank']}")

# Outcome classes (R@10, then RR@10; "missed" = both R@10 == 0).
out = {"hybrid": 0, "bm25": 0, "tie": 0, "missed": 0}
cls = {}
for q in labels:
    b, h = recomputed[(q, "bm25")], recomputed[(q, "hybrid")]
    if b["recall@10"] == 0 and h["recall@10"] == 0:
        c = "missed"
    elif (h["recall@10"], h["rr@10"]) > (b["recall@10"], b["rr@10"]):
        c = "hybrid"
    elif (h["recall@10"], h["rr@10"]) < (b["recall@10"], b["rr@10"]):
        c = "bm25"
    else:
        c = "tie"
    out[c] += 1
    cls[q] = c

print(json.dumps({s: {k: round(v, 4) if isinstance(v, float) else v for k, v in d.items()} for s, d in summary.items()}, indent=1))
print("outcomes:", out)
print("by class:", {c: sorted(q for q in cls if cls[q] == c) for c in out})

if "--api" in sys.argv:
    B = "http://127.0.0.1:8000/api/v1/"
    req = urllib.request.Request(B + "auth/login", data=json.dumps({"email": "tester@chronolegal-demo.com", "password": "TestPass123"}).encode(),
                                 headers={"Content-Type": "application/json"})
    tok = json.load(urllib.request.urlopen(req, timeout=60))["access_token"]
    get = lambda p: json.load(urllib.request.urlopen(urllib.request.Request(B + p, headers={"Authorization": "Bearer " + tok}), timeout=120))  # noqa: E731
    run = get(f"benchmarks/runs/{run_id}")
    for sy in run["summary"]["systems"]:
        s = sy["system"]
        for k in ("recall@5", "recall@10", "mrr@10"):
            if abs(sy[k] - summary[s][k]) > 6e-5:
                problems.append(f"API {s} {k}: {sy[k]} vs {summary[s][k]:.4f}")
        if abs(sy["latency_ms_median"] - summary[s]["median"]) > 0.01:
            problems.append(f"API {s} median mismatch")
    for c in run["summary"]["comparisons"]:
        b, h = summary["bm25"][c["metric"].lower()], summary["hybrid"][c["metric"].lower()]
        if abs(c["difference_pp"] - round((h - b) * 100, 1)) > 0.051:
            problems.append(f"API {c['metric']} difference_pp {c['difference_pp']} vs {(h - b) * 100:.2f}")
    qs = get(f"benchmarks/runs/{run_id}/questions")
    for q in qs:
        for s in q["systems"]:
            v = recomputed[(q["question_id"], s["system"])]
            if abs(s["metrics"]["recall@10"] - v["recall@10"]) > 6e-5 or s["first_relevant_rank"] != v["first"]:
                problems.append(f"API question {q['question_id']}/{s['system']} differs")
    print("API comparisons:", [(c["metric"], c["baseline_value"], c["candidate_value"], c["difference_pp"], c["better"]) for c in run["summary"]["comparisons"]])
    print("API questions:", len(qs))

print("PROBLEMS:", problems if problems else "none")
