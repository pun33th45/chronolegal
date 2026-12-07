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


def _provenance() -> dict:
    """What a re-run needs to match: code version, libraries, models, config."""
    import platform
    import subprocess
    from importlib.metadata import PackageNotFoundError, version

    from app.core.config import settings
    from app.services.temporal.event_extractor import EXTRACTOR_VERSION

    def git(*args):
        try:
            return subprocess.run(["git", *args], capture_output=True, text=True, timeout=10).stdout.strip()
        except Exception:  # noqa: BLE001
            return None

    def ver(p):
        try:
            return version(p)
        except PackageNotFoundError:
            return None

    return {
        "git_commit": git("rev-parse", "HEAD"),
        "git_dirty": bool(git("status", "--porcelain", "--", "backend/app", "backend/benchmarks", "backend/scripts")),
        "python": platform.python_version(),
        "packages": {p: ver(p) for p in ("torch", "transformers", "sentence-transformers", "chromadb", "networkx", "rank-bm25")},
        "extractor_version": EXTRACTOR_VERSION,
        "models": {"embedding": settings.EMBEDDING_MODEL, "reranker": settings.RERANKER_MODEL,
                   "verifier_nli": settings.VERIFIER_NLI_MODEL,
                   "llm": f"{settings.LLM_PROVIDER}:{settings.GROQ_MODEL}", "llm_temperature": settings.LLM_TEMPERATURE},
    }


def _write(out: Path, name: str, data: dict) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    data = {"generated_at": datetime.now(timezone.utc).isoformat(), "provenance": _provenance(), **data}
    path = out / name
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    return path


def cmd_temporal(a) -> None:
    from benchmarks.research.eval_temporal import evaluate_heldout, evaluate_real, evaluate_synthetic

    col = _collection()
    real = evaluate_real(col)
    held = evaluate_heldout(col)
    syn = evaluate_synthetic(a.synthetic_docs, a.seed)
    p = _write(Path(a.out), "temporal_eval.json", {"real_judgments": real, "held_out": held, "synthetic": syn})
    print(f"-> {p}")
    for name, r in (("real (development)", real), ("held-out", held), ("synthetic", syn)):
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
                                   graph_dir=str(Path(a.out) / "temporal_graphs"),
                                   checkpoint=Path(a.out) / "ablation_checkpoint.json"))
    p = _write(Path(a.out), "ablation_eval.json", res)
    c = res["completeness"]
    print(f"-> {p}")
    print(f"   completed {c['completed_questions']}/{c['expected_questions']} questions at commit {c['code_commit']}")
    if c["missing"]:
        print(f"   INCOMPLETE - missing: {c['missing']}")
        sys.exit(1)


def cmd_audit(a) -> None:
    from benchmarks.research.audit_labels import run

    res = run(_collection())
    p = _write(Path(a.out), "label_audit.json", res)
    print(f"-> {p}  ({res['total_issues']} issue(s))")


def cmd_review_export(a) -> None:
    from benchmarks.research.review import export

    for f in export(_collection(), Path(a.out)):
        print(f"-> {f}")


def cmd_review_import(a) -> None:
    from benchmarks.research.review import format_plan, import_review

    if not a.reviewer:
        sys.exit("--reviewer is required (the name recorded with every verdict)")
    try:
        res = import_review(Path(a.out), a.reviewer, review_date=a.review_date, dry_run=a.dry_run)
    except ValueError as e:
        sys.exit(str(e))
    print(format_plan(res))
    if res.get("backup"):
        print(f"Gold files before this import: {res['backup']}")


def cmd_report(a) -> None:
    from benchmarks.research.report import build_report

    print(f"-> {build_report(Path(a.out))}")


if __name__ == "__main__":
    import app.core.redis as redis_cache

    redis_cache._host_unresolvable = True  # keep caches in-process: never write to a shared Redis
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("command", choices=["audit", "temporal", "verification", "ablation", "report", "review-export", "review-import"])
    p.add_argument("--out", required=True)
    p.add_argument("--synthetic-docs", type=int, default=40)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--reviewer", help="review-import: reviewer name recorded with each verdict")
    p.add_argument("--review-date", help="review-import: date the review was done (YYYY-MM-DD), for rows without one "
                                         "in the tracking sheet")
    p.add_argument("--dry-run", action="store_true", help="review-import: show every proposed change, write nothing")
    p.add_argument("--limit", type=int, default=0, help="ablation: first N questions only (0 = all)")
    p.add_argument("--pause", type=float, default=8.0, help="ablation: seconds between LLM questions (rate limits)")
    a = p.parse_args()
    {"audit": cmd_audit, "temporal": cmd_temporal, "verification": cmd_verification, "ablation": cmd_ablation, "report": cmd_report,
     "review-export": cmd_review_export, "review-import": cmd_review_import}[a.command](a)
