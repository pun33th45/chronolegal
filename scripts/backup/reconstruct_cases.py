#!/usr/bin/env python
"""Reconstruct legal_cases / case_chunks rows for judgments whose database
records were lost but whose original PDF (backend/uploads/<case_id>.pdf) and
vector-index passages (Chroma, same case_id) survive.

Every field comes from the same deterministic code the upload pipeline uses:
  full_text        DocumentProcessor._extract_pdf on the original PDF
  case_name/court  the passages' metadata in the vector index (the values the
                   app cites today)
  judgment_date    extract_judgment_date(full_text)
  bench, statutes, provisions, decision type, outcome line, directions
                   extract_case_metadata(full_text) + apply_case_metadata
  chunks           the vector index's passages (text, chunk_index, page,
                   offsets, section header) with their original chroma ids
Fields the upload pipeline fills with the LLM (parties via NER, the
"core issue" one-liner) are left EMPTY and listed in the report; fill them
later with scripts/backfill_case_metadata.py. Nothing is invented.

DRY RUN BY DEFAULT: builds every row, checks it, prints a report. --apply
writes to CHRONOLEGAL_RESTORE_DATABASE_URL (never printed). Refused:
Supabase/pooler hosts, a case_id that already exists (no duplicates),
a PDF or index entry that is missing, or a passage count mismatch.

  backend/.venv/Scripts/python.exe scripts/backup/reconstruct_cases.py <case_id> ... [--report out.json]
  backend/.venv/Scripts/python.exe scripts/backup/reconstruct_cases.py <case_id> ... --apply
"""

import argparse
import asyncio
import hashlib
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)

LLM_FIELDS = ["parties (NER)", "extra_metadata.core_issue (LLM one-liner)"]


class Refused(Exception):
    pass


def _collection():
    from app.core.config import settings
    from scripts.run_retrieval_benchmark import open_collection

    return open_collection(settings)


def build(case_id: str, collection) -> dict:
    """Everything needed to insert one case, plus checks; no database access."""
    from app.services.ai.case_metadata import apply_case_metadata, extract_case_metadata
    from app.services.ai.document_processor import DocumentProcessor
    from app.services.ai.judgment_date import extract_judgment_date

    pdf = BACKEND / "uploads" / f"{case_id}.pdf"
    if not pdf.exists():
        raise Refused(f"{case_id}: original PDF not found")
    content = pdf.read_bytes()
    text, _pages = DocumentProcessor()._extract_pdf(content)
    got = collection.get(where={"case_id": case_id}, include=["documents", "metadatas"])
    if not got["ids"]:
        raise Refused(f"{case_id}: no passages in the vector index")
    passages = sorted(zip(got["ids"], got["documents"], got["metadatas"]), key=lambda p: int(p[2]["chunk_index"]))
    indexes = [int(m["chunk_index"]) for _, _, m in passages]
    if indexes != list(range(len(indexes))):
        raise Refused(f"{case_id}: passage indexes are not contiguous 0..{len(indexes) - 1}")
    meta0 = passages[0][2]
    found = extract_judgment_date(text)

    class Row:  # attribute bag mirroring LegalCase for apply_case_metadata
        pass

    row = Row()
    row.case_name = meta0.get("case_name") or case_id
    row.extra_metadata = {
        "provenance": "user_upload",
        "uploaded_by": case_id.split("_")[1] if case_id.startswith("upload_") else None,
        "verified": False,
        "file_sha256": hashlib.sha256(content).hexdigest(),
        **({"judgment_date_source": found.source} if found else {}),
        "reconstructed": {
            "on": "2026-12-01",
            "from": "original PDF + vector-index passages (database record lost with the Supabase project)",
            "not_recovered": LLM_FIELDS + ["original upload filename", "created_at"],
        },
    }
    apply_case_metadata(row, extract_case_metadata(text, None), core_issue=None, outcome=None)
    case = {
        "case_id": case_id,
        "case_name": row.case_name,
        "court": meta0.get("court"),
        "full_text": text,
        "text_length": len(text),
        "source_file": pdf.name,
        "judgment_date": found.value.isoformat() if found else None,
        "date_raw": found.raw if found else None,
        "judges": row.judges,
        "acts": row.acts,
        "sections": row.sections,
        "decision_type": row.decision_type,
        "outcome": row.outcome,
        "extra_metadata": row.extra_metadata,
        "is_embedded": True,
        "chunk_count": len(passages),
    }
    chunks = [{
        "chunk_index": int(m["chunk_index"]), "content": d, "chroma_id": cid, "page_number": m.get("page_number"),
        "start_char": m.get("start_char"), "end_char": m.get("end_char"),
        "chunk_metadata": {"section_header": m.get("section_header")},
    } for cid, d, m in passages]
    index_date = meta0.get("date")
    return {"case": case, "chunks": chunks, "checks": {
        "pdf_bytes": len(content),
        "passages_in_index": len(passages),
        "judgment_date_matches_index": (case["judgment_date"] == index_date) if index_date else None,
        "empty_llm_fields": LLM_FIELDS,
        "filled_fields": sorted(k for k, v in case.items() if v not in (None, [], "")),
        "empty_fields": sorted(k for k, v in case.items() if v in (None, [], "")),
    }}


def check_target(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if not url or not host:
        raise Refused("CHRONOLEGAL_RESTORE_DATABASE_URL is not set")
    if "supabase" in host or "pooler" in host:
        raise Refused("refusing a Supabase/pooler host")
    return url.replace("postgresql+asyncpg://", "postgresql://")


async def apply(built: list[dict], url: str) -> None:
    import asyncpg

    from app.core.database import ssl_connect_args

    conn = await asyncpg.connect(url, **ssl_connect_args(os.environ.get("DATABASE_SSL", "")))
    try:
        ids = [b["case"]["case_id"] for b in built]
        existing = await conn.fetch("SELECT case_id FROM legal_cases WHERE case_id = ANY($1::text[])", ids)
        if existing:
            raise Refused(f"already present (no duplicates): {[r['case_id'] for r in existing]}")
        async with conn.transaction():
            for b in built:
                c = b["case"]
                case_uuid = await conn.fetchval(
                    """INSERT INTO legal_cases (id, case_id, case_name, court, full_text, text_length, source_file,
                       judgment_date, date_raw, judges, acts, sections, decision_type, outcome, extra_metadata,
                       is_embedded, chunk_count, citation_count, created_at, updated_at)
                       VALUES (gen_random_uuid(), $1, $2, $3, $4, $5, $6, $7::date, $8, $9, $10, $11, $12, $13,
                               $14::jsonb, $15, $16, 0, now(), now()) RETURNING id""",
                    c["case_id"], c["case_name"], c["court"], c["full_text"], c["text_length"], c["source_file"],
                    __import__("datetime").date.fromisoformat(c["judgment_date"]) if c["judgment_date"] else None,
                    c["date_raw"], c["judges"], c["acts"], c["sections"], c["decision_type"], c["outcome"],
                    json.dumps(c["extra_metadata"]), c["is_embedded"], c["chunk_count"])
                await conn.executemany(
                    """INSERT INTO case_chunks (id, case_id, chunk_index, content, chroma_id, page_number, start_char,
                       end_char, chunk_metadata, created_at, updated_at)
                       VALUES (gen_random_uuid(), $1, $2, $3, $4, $5, $6, $7, $8::jsonb, now(), now())""",
                    [(case_uuid, k["chunk_index"], k["content"], k["chroma_id"], k["page_number"], k["start_char"],
                      k["end_char"], json.dumps(k["chunk_metadata"])) for k in b["chunks"]])
        for b in built:
            n = await conn.fetchval(
                "SELECT count(*) FROM case_chunks ch JOIN legal_cases c ON c.id = ch.case_id WHERE c.case_id = $1",
                b["case"]["case_id"])
            status = "ok" if n == b["checks"]["passages_in_index"] else "MISMATCH"
            print(f"  {b['case']['case_id']}: {n} chunks written ({status})")
    finally:
        await conn.close()


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("case_ids", nargs="+")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--report", help="write the dry-run report (no full text) to this JSON file")
    a = p.parse_args()
    col = _collection()
    try:
        built = [build(cid, col) for cid in a.case_ids]
    except Refused as e:
        print(f"REFUSED: {e}")
        return 2
    report = [{**{k: v for k, v in b["case"].items() if k != "full_text"}, "checks": b["checks"]} for b in built]
    for r in report:
        c = r["checks"]
        print(f"{r['case_id']}\n  name: {r['case_name']} | court: {r['court']} | judgment date: {r['judgment_date']} "
              f"({r['extra_metadata'].get('judgment_date_source')}) | text {r['text_length']} chars | "
              f"{r['chunk_count']} passages\n  judges: {r['judges']} | acts: {r['acts']} | outcome: {r['outcome']}\n"
              f"  empty (LLM-derived, fill later): {c['empty_llm_fields']}")
    if a.report:
        Path(a.report).write_text(json.dumps(report, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    if not a.apply:
        print("DRY RUN - nothing was written.")
        return 0
    try:
        asyncio.run(apply(built, check_target(os.environ.get("CHRONOLEGAL_RESTORE_DATABASE_URL", ""))))
    except Refused as e:
        print(f"REFUSED: {e}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
