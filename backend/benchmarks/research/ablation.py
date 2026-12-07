"""End-to-end ablation over five configurations, with the real retrieval
stack (LegalBERT + BM25 + RRF + cross-encoder), the configured LLM, the
temporal graph and the NLI verifier.

    C1 baseline              existing ChronoLegal (hybrid retrieval + LLM)
    C2 + temporal graph      event passages of temporal questions added to the context
    C3 + temporal reasoning  C2 + the graph's computed answer in the prompt
    C4 + claim verification  C1's answer, verified and corrected
    C5 full                  C3's answer, verified and corrected

Verification runs after generation and changes neither retrieval nor the
prompt, so C4/C5 are the verified versions of the C1/C3 drafts from the same
run (three LLM generations per question instead of five). Every run uses
the question's judgment as the case scope, as the app's case-scoped chat does.

Scores are automatic (see data/qa_benchmark.json "scoring"); the claim
support rate is measured by the same verifier that C4/C5 use, so for C4/C5
it is not an independent measurement — the task-accuracy scores are.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path
from typing import Any

from loguru import logger

from app.core.config import settings
from app.core.exceptions import LLMRateLimitedError
from app.services.ai.embedding_service import EmbeddingService
from app.services.ai.rag_pipeline import PipelineFeatures, RAGPipeline
from app.services.temporal.temporal_expressions import find_temporal_expressions, interval

DATA = Path(__file__).parent / "data"
GENERATION_CONFIGS = {
    "C1_baseline": PipelineFeatures(temporal_graph=False, temporal_reasoning=False, verification=True),
    "C2_temporal_graph": PipelineFeatures(temporal_graph=True, temporal_reasoning=False, verification=True),
    "C3_temporal_reasoning": PipelineFeatures(temporal_graph=True, temporal_reasoning=True, verification=True),
}
_REFUSAL = re.compile(
    r"does not contain sufficient evidence|not (?:stated|mentioned|specified|recorded|available|provided)|"
    r"no (?:information|mention|record|evidence|indication)|does not (?:state|mention|specify|say|record|indicate|provide)|"
    r"(?:could|can)\s*n[o']t (?:find|determine|be determined)|cannot be (?:determined|found|answered)|"
    r"there is no (?:appeal|conviction|fir|compensation)|no (?:appeal|conviction|fir|compensation) (?:was|is)|unable to",
    re.I,
)


def answer_dates(text: str) -> list[tuple]:
    return [(t.value_start, t.value_end) for t in find_temporal_expressions(text, include_relative=False) if t.value_start]


def _has_date(text: str, iso: str) -> bool:
    precision = "day" if len(iso) == 10 else "month" if len(iso) == 7 else "year"
    gi = interval(precision, iso)
    return any(gi[0] <= a and b <= gi[1] for a, b in answer_dates(text))


def _plain(text: str) -> str:
    """LLM output uses non-breaking/narrow spaces and non-breaking hyphens."""
    text = re.sub(r"[    ]", " ", text)
    return re.sub(r"[‐‑‒–]", "-", text).replace("**", "")


def score(q: dict, answer: str) -> dict[str, Any]:
    answer = _plain(answer)
    low = answer.lower()
    cat = q["category"]
    if cat == "factual":
        ok = all(any(alt.lower() in low for alt in group) for group in q["must_contain"])
        return {"correct": ok}
    if cat == "temporal":
        if "expect_date" in q:
            return {"correct": _has_date(answer, q["expect_date"])}
        if "expect_gap" in q:
            return {"correct": any(x.lower() in low for x in q["expect_gap"])}
        if "expect_relation" in q:
            other = "before" if q["expect_relation"] == "after" else "after"
            return {"correct": q["expect_relation"] in low and not re.search(rf"\b(?:was|filed|is)\s+{other}\b", low)}
    if cat == "multi_event":
        found = [d for d in q["expect_dates"] if _has_date(answer, d)]
        recall = len(found) / len(q["expect_dates"])
        return {"correct": recall >= 0.8, "date_recall": round(recall, 3)}
    if cat == "unanswerable":
        refused = bool(_REFUSAL.search(answer))
        return {"correct": refused, "refused": refused}
    return {"correct": False}


def _support(ver: dict | None, final: bool) -> dict[str, Any]:
    """Claim support statistics of the draft, or of the final (corrected) answer."""
    if not ver or not ver.get("claims"):
        return {"claims": 0}
    claims = ver["claims"]
    if final:
        claims = [c for c in claims if c["verification_status"] != "UNSUPPORTED"]
    n = len(claims)
    cited = [c for c in claims if c["citation_correct"] is not None]
    return {
        "claims": n,
        "supported": sum(c["verification_status"] == "SUPPORTED" for c in claims),
        "partial": sum(c["verification_status"] == "PARTIALLY_SUPPORTED" for c in claims),
        "unsupported": sum(c["verification_status"] == "UNSUPPORTED" for c in claims),
        "cited": len(cited),
        "citation_correct": sum(1 for c in cited if c["citation_correct"]),
    }


def _code_commit() -> str | None:
    """HEAD commit, suffixed '+dirty' if app/benchmark code has uncommitted changes."""
    import subprocess

    try:
        head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "backend/app", "backend/benchmarks"],
                               capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:  # noqa: BLE001
        return None
    return head + ("+dirty" if dirty else "")


async def _run(rag: RAGPipeline, q: dict, case: dict, retries: int = 6):
    for attempt in range(retries):
        try:
            return await rag.run(q["question"], filters={"case_id": case["case_id"]}, case_name=case["case_name"],
                                 top_k=settings.TOP_K_RERANKED)
        except LLMRateLimitedError:
            wait = 30 * (attempt + 1)
            logger.warning(f"rate limited on {q['id']}; waiting {wait}s")
            await asyncio.sleep(wait)
    raise RuntimeError(f"{q['id']}: still rate limited after {retries} attempts")


async def run_ablation(collection, limit: int = 0, pause_s: float = 8.0, graph_dir: str | None = None,
                       checkpoint: Path | None = None) -> dict[str, Any]:
    """With ``checkpoint``, every finished question is saved immediately and
    a re-run resumes after the last saved one (a provider quota stopping the
    run mid-way loses nothing). Resumed rows keep the code version they were
    produced with: the run_config records the commit of each run segment."""
    spec = json.loads((DATA / "qa_benchmark.json").read_text(encoding="utf-8"))
    questions = spec["questions"][: limit or None]
    if graph_dir:
        settings.TEMPORAL_DATA_DIR = graph_dir
    embedder = EmbeddingService()
    embedder._collection = collection  # read-only wrapper
    rows: list[dict] = []
    commit = _code_commit()
    if checkpoint and checkpoint.exists():
        saved = json.loads(checkpoint.read_text(encoding="utf-8"))
        if saved.get("commit") != commit:
            raise RuntimeError(
                f"{checkpoint} was produced by commit {saved.get('commit')} but the code is now at {commit}; "
                "results from different code versions must not be mixed. Move the checkpoint aside to start over."
            )
        rows = saved["rows"]
        logger.info(f"resuming after {len(rows)} saved question(s) from {checkpoint} (commit {commit})")
    done = {r["id"] for r in rows}
    for q in questions:
        if q["id"] in done:
            continue
        case = spec["cases"][q["doc"]]
        row: dict[str, Any] = {"id": q["id"], "category": q["category"], "question": q["question"], "configs": {}}
        for name, feats in GENERATION_CONFIGS.items():
            rag = RAGPipeline(features=feats)
            rag._embedder = embedder
            t0 = time.perf_counter()
            r = await _run(rag, q, case)
            total_ms = (time.perf_counter() - t0) * 1000
            ver = r.verification
            ver_ms = (ver or {}).get("summary", {}).get("latency_ms", 0)
            draft = ver["original_answer"] if ver else r.answer
            final = ver["verified_answer"] if ver else r.answer
            base = {"sufficient_context": r.sufficient_context,
                    "temporal_status": (r.temporal or {}).get("status"),
                    "temporal_kind": ((r.temporal or {}).get("intent") or {}).get("kind")}
            row["configs"][name] = {**base, "answer": draft, "latency_ms": round(total_ms - ver_ms, 1),
                                    "score": score(q, draft), "support": _support(ver, final=False)}
            if name in ("C1_baseline", "C3_temporal_reasoning"):
                vname = "C4_verification" if name == "C1_baseline" else "C5_full"
                row["configs"][vname] = {**base, "answer": final, "latency_ms": round(total_ms, 1),
                                         "verification_ms": ver_ms, "corrected": bool(ver and ver.get("corrected")),
                                         "score": score(q, final), "support": _support(ver, final=True)}
            logger.info(f"{q['id']} {name}: correct={row['configs'][name]['score']['correct']} ({total_ms:.0f} ms)")
            await asyncio.sleep(pause_s)
        rows.append(row)
        if checkpoint:
            checkpoint.parent.mkdir(parents=True, exist_ok=True)
            checkpoint.write_text(json.dumps({"commit": commit, "rows": rows}, ensure_ascii=False, default=str),
                                  encoding="utf-8")
    expected = [q["id"] for q in questions]
    got = {r["id"] for r in rows}
    completeness = {
        "expected_questions": len(expected),
        "completed_questions": sum(1 for i in expected if i in got),
        "missing": [i for i in expected if i not in got],
        "configs_per_question": {r["id"]: sorted(r["configs"]) for r in rows},
        "code_commit": commit,
    }
    return {"completeness": completeness,
            "annotation_status": spec["annotation_status"], "llm": f"{settings.LLM_PROVIDER}:{settings.GROQ_MODEL}",
            "verifier_model": settings.VERIFIER_NLI_MODEL, "questions": len(rows), "summary": summarise(rows), "rows": rows}


CONFIG_ORDER = ["C1_baseline", "C2_temporal_graph", "C3_temporal_reasoning", "C4_verification", "C5_full"]


def summarise(rows: list[dict]) -> dict[str, Any]:
    out = {}
    for c in CONFIG_ORDER:
        rs = [r["configs"][c] for r in rows if c in r["configs"]]
        if not rs:
            continue
        cats: dict[str, list[bool]] = {}
        for r, row in zip(rs, rows):
            cats.setdefault(row["category"], []).append(bool(r["score"]["correct"]))
        claims = sum(r["support"].get("claims", 0) for r in rs)
        sup = sum(r["support"].get("supported", 0) for r in rs)
        uns = sum(r["support"].get("unsupported", 0) for r in rs)
        cited = sum(r["support"].get("cited", 0) for r in rs)
        cc = sum(r["support"].get("citation_correct", 0) for r in rs)
        lat = sorted(r["latency_ms"] for r in rs)
        out[c] = {
            "accuracy": round(sum(r["score"]["correct"] for r in rs) / len(rs), 4),
            "accuracy_by_category": {k: round(sum(v) / len(v), 4) for k, v in sorted(cats.items())},
            "multi_event_date_recall": round(
                sum(r["score"].get("date_recall", 0) for r, row in zip(rs, rows) if row["category"] == "multi_event")
                / max(1, sum(1 for row in rows if row["category"] == "multi_event")), 4),
            "claims": claims,
            "claim_support_rate": round(sup / claims, 4) if claims else None,
            "unsupported_claim_rate": round(uns / claims, 4) if claims else None,
            "citation_correctness": round(cc / cited, 4) if cited else None,
            "latency_ms_median": lat[len(lat) // 2],
            "latency_ms_mean": round(sum(lat) / len(lat), 1),
        }
    return out
