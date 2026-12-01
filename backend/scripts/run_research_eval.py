"""Research evaluation of the temporal and verification extensions.

    python scripts/run_research_eval.py temporal      --out ../benchmark_results/research_2026-12-01
    python scripts/run_research_eval.py verification  --out ...
    python scripts/run_research_eval.py ablation      --out ...   (calls the configured LLM)
    python scripts/run_research_eval.py report        --out ...   (tables + SVG charts from the JSON outputs)

Reads the local vector index (read-only); never writes to PostgreSQL. Gold
files in benchmarks/research/data are DRAFT (AI-prepared, unreviewed) and
every output repeats that status.
"""

import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _collection():
    from app.core.config import settings
    from scripts.run_retrieval_benchmark import open_collection

    return open_collection(settings)


def _write(out: Path, name: str, data: dict) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    data = {"generated_at": datetime.now(timezone.utc).isoformat(), **data}
    path = out / name
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    return path


def cmd_temporal(a) -> None:
    from benchmarks.research.eval_temporal import evaluate_real, evaluate_synthetic

    real = evaluate_real(_collection())
    syn = evaluate_synthetic(a.synthetic_docs, a.seed)
    p = _write(Path(a.out), "temporal_eval.json", {"real_judgments": real, "synthetic": syn})
    print(f"-> {p}")
    for name, r in (("real", real), ("synthetic", syn)):
        e = r["extraction_micro"]
        print(f"[{name}] extraction strict F1 {e['strict']['f1']:.3f} lenient F1 {e['lenient']['f1']:.3f} | "
              f"relations acc {r['relations']['accuracy']:.3f} macro-F1 {r['relations']['macro_f1']:.3f} | "
              f"QA acc {r['qa']['accuracy']:.3f} (n={r['qa']['n']})")


def cmd_verification(a) -> None:
    from benchmarks.research.eval_verification import evaluate

    col = _collection()
    res = {"nli": evaluate(col, use_nli=True), "lexical": evaluate(col, use_nli=False)}
    p = _write(Path(a.out), "verification_eval.json", res)
    print(f"-> {p}")
    for k, r in res.items():
        t = r["three_way"]
        print(f"[{k}:{r['method']}] acc {t['accuracy']:.3f} macro-F1 {t['macro_f1']:.3f} | unsupported-detection "
              f"P {r['unsupported_detection']['precision']:.3f} R {r['unsupported_detection']['recall']:.3f} "
              f"F1 {r['unsupported_detection']['f1']:.3f} | {r['latency_ms_per_claim']} ms/claim")


def cmd_ablation(a) -> None:
    from benchmarks.research.ablation import run_ablation

    res = asyncio.run(run_ablation(_collection(), limit=a.limit, pause_s=a.pause,
                                   graph_dir=str(Path(a.out) / "temporal_graphs")))
    p = _write(Path(a.out), "ablation_eval.json", res)
    print(f"-> {p}")


def cmd_report(a) -> None:
    from benchmarks.research.report import build_report

    print(f"-> {build_report(Path(a.out))}")


if __name__ == "__main__":
    import app.core.redis as redis_cache

    redis_cache._host_unresolvable = True  # keep caches in-process: never write to a shared Redis
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("command", choices=["temporal", "verification", "ablation", "report"])
    p.add_argument("--out", required=True)
    p.add_argument("--synthetic-docs", type=int, default=40)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--limit", type=int, default=0, help="ablation: first N questions only (0 = all)")
    p.add_argument("--pause", type=float, default=8.0, help="ablation: seconds between LLM questions (rate limits)")
    a = p.parse_args()
    {"temporal": cmd_temporal, "verification": cmd_verification, "ablation": cmd_ablation, "report": cmd_report}[a.command](a)
