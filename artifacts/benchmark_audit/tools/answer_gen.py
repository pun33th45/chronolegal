"""Answer-quality experiment, step 1: generate answers from each system's
retrieved evidence with the SAME production generation path.

Evidence: the top TOP_K_RERANKED (5) passages each system ranked in a saved,
completed retrieval run (per_question.csv) — no new retrieval. Generation:
RAGPipeline.run's own context format, LEGAL_QA_SYSTEM / LEGAL_QA_USER prompts,
generate_text (settings.LLM_PROVIDER model), _strip_invalid_citations.
Temperature is set to 0 for both systems (this process only). Passage text is
read from the read-only copy of the vector store. Production's abstention gate
(max rerank score < SIMILARITY_THRESHOLD) is recorded for ChronoLegal but not
applied, so both systems are judged on generated answers from their evidence.

Usage: python answer_gen.py <chroma_copy> <run_dir> <questions.json> <out.json> <qid,qid,...>
"""
import asyncio, csv, hashlib, json, sys, time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, ".")
chroma, run_dir, qpath, out_path, qids = sys.argv[1:6]
qids = qids.split(",")
from app.core.config import settings  # noqa: E402

settings.CHROMA_PERSIST_DIRECTORY = chroma
settings.LLM_TEMPERATURE = 0.0  # deterministic as available; same for both systems
from app.core import redis as redis_cache  # noqa: E402

redis_cache._host_unresolvable = True
from app.services.ai.embedding_service import _get_chroma_client  # noqa: E402
from app.services.ai.llm_provider import generate_text  # noqa: E402
from app.services.ai.prompt_templates import LEGAL_QA_SYSTEM, LEGAL_QA_USER  # noqa: E402
from app.services.ai.rag_pipeline import RAGPipeline  # noqa: E402
from benchmarks.retrieval.runner import corpus_fingerprint  # noqa: E402
from benchmarks.retrieval.systems import ReadOnlyCollection, load_corpus  # noqa: E402

K = settings.TOP_K_RERANKED


async def main():
    coll = ReadOnlyCollection(_get_chroma_client().get_collection(settings.CHROMA_COLLECTION_NAME))
    corpus = load_corpus(coll)
    fp = corpus_fingerprint(corpus)["sha256"]
    text = dict(zip(corpus.ids, corpus.documents))
    meta = dict(zip(corpus.ids, corpus.metadatas))
    run_cfg = json.loads((Path(run_dir) / "run_config.json").read_text(encoding="utf-8"))
    assert run_cfg["corpus"]["sha256"] == fp, "run corpus differs from the store copy"
    rows = {(r["question_id"], r["system"]): r for r in csv.DictReader(open(Path(run_dir) / "per_question.csv", encoding="utf-8"))}
    ds = {q["id"]: q for q in json.loads(Path(qpath).read_text(encoding="utf-8"))["questions"]}
    out = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "retrieval_run": str(Path(run_dir).resolve()), "corpus_sha256": fp,
        "dataset": run_cfg["dataset"], "questions": qids,
        "generation": {"provider": settings.LLM_PROVIDER, "model": getattr(settings, f"{settings.LLM_PROVIDER.upper()}_MODEL", None),
                       "temperature": settings.LLM_TEMPERATURE, "max_tokens": settings.LLM_MAX_TOKENS,
                       "context_passages": K, "system_prompt_sha256": hashlib.sha256(LEGAL_QA_SYSTEM.encode()).hexdigest()[:16],
                       "user_template_sha256": hashlib.sha256(LEGAL_QA_USER.encode()).hexdigest()[:16],
                       "path": "RAGPipeline.run context format + LEGAL_QA prompts + generate_text + _strip_invalid_citations",
                       "abstention_gate": f"recorded, not applied (max rerank score < {settings.SIMILARITY_THRESHOLD})"},
        "answers": [],
    }
    for qid in qids:
        q = ds[qid]
        for system in ("bm25", "hybrid"):
            r = rows[(qid, system)]
            ranked = [x for x in r["ranked_ids"].split("|") if x][:K]
            parts = []
            for n, pid in enumerate(ranked, 1):
                m = meta[pid]
                parts.append(f"[Document {n}]\nCase: {m.get('case_name', 'Unknown')}\n"
                             f"Court: {m.get('court', 'N/A')} | Date: {m.get('date', 'N/A')}\nContent: {text[pid]}\n")
            prompt = LEGAL_QA_USER.format(context="\n\n---\n\n".join(parts), history="", question=q["question"])
            details = json.loads(r.get("details_json") or "{}")
            scores = details.get("rerank_scores") or []
            gate = (max(scores[:K]) < settings.SIMILARITY_THRESHOLD) if scores else None
            t0 = time.perf_counter()
            error, answer, raw = None, None, None
            try:
                raw = await generate_text(prompt, system_prompt=LEGAL_QA_SYSTEM)
                answer = RAGPipeline._strip_invalid_citations(raw, len(ranked))
            except Exception as e:  # recorded, never dropped
                error = f"{type(e).__name__}: {e}"[:300]
            out["answers"].append({
                "question_id": qid, "system": system, "question": q["question"],
                "evidence": [{"n": n, "passage_id": pid, "case_name": meta[pid].get("case_name"),
                              "page": meta[pid].get("page_number"), "text": text[pid]} for n, pid in enumerate(ranked, 1)],
                "relevant_in_evidence": [pid for pid in ranked if pid in set(q["relevant_passage_ids"])],
                "would_abstain_in_production": gate if system == "hybrid" else None,
                "answer": answer, "raw_answer_changed_by_citation_strip": (raw != answer) if raw else None,
                "error": error, "latency_ms": round((time.perf_counter() - t0) * 1000),
            })
            print(qid, system, "error" if error else f"{len(answer)} chars", flush=True)
    Path(out_path).write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print("written", out_path)


asyncio.run(main())
