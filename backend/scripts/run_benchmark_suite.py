"""Run one additional benchmark suite from the command line.

Uses exactly the code path of POST /benchmark-suites/{suite}/runs
(app.services.benchmark_suites) and writes to the same results directory, so
the run appears on the /benchmarks page. Run from backend/:

    python scripts/run_benchmark_suite.py ablation --dataset retrieval_2026-10-12_v2 --trials 3
    python scripts/run_benchmark_suite.py robustness --dataset retrieval_2026-10-12_v2 --trials 3
    python scripts/run_benchmark_suite.py answer_quality --dataset retrieval_2026-10-12_v2 --judge llm

The vector store is opened read-only. The run refuses to start while another
benchmark (started by the server or another process) is marked active, so
latency measurements never overlap.
"""

import argparse
import asyncio
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import benchmark_runs as runs  # noqa: E402
from app.services import benchmark_suites as svc  # noqa: E402

ACTIVE = ("queued", "running", "finalizing")


def other_active_runs(max_age_hours: float = 6.0) -> list[str]:
    """Status files of benchmark runs that still say they are running (recent
    ones only: a run interrupted long ago keeps its last state on disk)."""
    root = runs.results_root()
    cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)
    found = []
    for status in list((root / "runs").glob("*/status.json")) + list((root / "suites").glob("*/*/status.json")):
        try:
            st = json.loads(status.read_text(encoding="utf-8"))
            created = datetime.fromisoformat(st.get("created_at"))
        except (OSError, ValueError, TypeError):
            continue
        if st.get("state") in ACTIVE and created > cutoff:
            found.append(str(status.parent.relative_to(root)))
    return found


async def main(args) -> int:
    busy = other_active_runs()
    if busy:
        print(f"Another benchmark is marked active: {busy}. Not starting.", file=sys.stderr)
        return 2
    corpus, collection = await asyncio.to_thread(runs.load_corpus_cached, True)
    req = {"dataset_id": args.dataset, "rewrite": args.rewrite}
    if args.trials:
        req["trials"] = args.trials
    if args.suite == "answer_quality":
        req.update(judge=args.judge, include_unsupported=not args.no_unsupported)
        if args.judge_model:
            req["judge_model"] = args.judge_model
    status = svc.start(args.suite, req, "cli", loaded=(corpus, collection))
    run_id = status["id"]
    print(f"Started {args.suite} run {run_id}", flush=True)
    task = svc._active[f"{args.suite}:{run_id}"]
    last = None
    while not task.done():
        await asyncio.sleep(5)
        st = svc._read_json(svc._run_dir(args.suite, run_id) / "status.json") or {}
        line = f"{st.get('state')} · {st.get('phase')} · {(st.get('progress') or {}).get('label')} {(st.get('progress') or {}).get('done')}/{(st.get('progress') or {}).get('total')}"
        if line != last:
            print(line, flush=True)
            last = line
    st = svc._read_json(svc._run_dir(args.suite, run_id) / "status.json") or {}
    print(f"Finished: {st.get('state')} {st.get('error') or ''}".strip(), flush=True)
    return 0 if st.get("state") == "completed" else 1


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("suite", choices=list(svc.SUITES))
    p.add_argument("--dataset", required=True)
    p.add_argument("--rewrite", choices=["off", "llm"], default="off")
    p.add_argument("--trials", type=int)
    p.add_argument("--judge", choices=["none", "llm"], default="none")
    p.add_argument("--judge-model", choices=list(svc.JUDGE_MODELS))
    p.add_argument("--no-unsupported", action="store_true")
    sys.exit(asyncio.run(main(p.parse_args())))
