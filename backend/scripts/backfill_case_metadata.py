"""Re-extract judgment metadata for already-indexed judgments.

Judgments indexed before the full-text metadata extractor
(app/services/ai/case_metadata.py) carry the old NER output: benches missing
judges named only in the signature block (Arnesh Kumar: 1 of 2 judges),
statutes that were passing mentions ("Societies Registration Act", "Law
Commission Report"), duplicated provisions ("Section 41" and "Section
41(1)(b)"), no constitutional articles, no outcome, and "vs" case names.

For each judgment this re-reads the stored full text with the same extractor
(and the same LLM one-liners for core issue and outcome) that new uploads
use, and prints the before/after of every field.

DRY RUN BY DEFAULT — it reads and prints, and calls the LLM for the core
issue/outcome, but writes nothing. With --apply it updates the case record
and, when the case name changed, the case_name metadata on that judgment's
Chroma vectors (metadata only, nothing re-embedded). Stop the backend before
--apply: embedded Chroma must not be written by two processes at once.

Run from backend/ (see docs/deployment.md "Backfills"):
    .venv/Scripts/python.exe scripts/backfill_case_metadata.py                     # preview all
    .venv/Scripts/python.exe scripts/backfill_case_metadata.py --case-id <id> ...  # preview some
    .venv/Scripts/python.exe scripts/backfill_case_metadata.py --apply [--case-id <id> ...]
"""

import argparse
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")

from sqlalchemy import select  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.database import AsyncSessionLocal, engine  # noqa: E402
from app.models.case import LegalCase  # noqa: E402
from app.services.ai.case_metadata import apply_case_metadata, extract_case_metadata, summarize_case  # noqa: E402
from app.services.ai.llm_provider import generate_text  # noqa: E402

FIELDS = ["case_name", "judges", "acts", "sections", "decision_type", "outcome"]
EXTRA = ["constitutional_provisions", "core_issue", "directions"]


def snapshot(case) -> dict:
    extra = case.extra_metadata or {}
    d = {f: getattr(case, f) for f in FIELDS}
    d.update({k: extra.get(k) for k in EXTRA})
    if isinstance(d["directions"], dict):
        d["directions"] = f"{len(d['directions'].get('items') or [])} {d['directions'].get('kind')}"
    return d


def update_chroma_case_name(case_id: str, name: str) -> int:
    import chromadb

    if settings.CHROMA_MODE == "embedded":
        client = chromadb.PersistentClient(path=settings.CHROMA_PERSIST_DIRECTORY)
    else:
        client = chromadb.HttpClient(host=settings.CHROMA_HOST, port=settings.CHROMA_PORT)
    col = client.get_collection(settings.CHROMA_COLLECTION_NAME)
    got = col.get(where={"case_id": case_id}, include=["metadatas"])
    stale = [(i, m) for i, m in zip(got["ids"], got["metadatas"]) if m.get("case_name") != name]
    for b in range(0, len(stale), 1000):
        part = stale[b:b + 1000]
        col.update(ids=[i for i, _ in part], metadatas=[{**m, "case_name": name} for _, m in part])
    return len(stale)


async def main(apply: bool, case_ids: list[str]) -> int:
    changed = 0
    renamed: list[tuple[str, str]] = []
    async with AsyncSessionLocal() as db:
        q = select(LegalCase).order_by(LegalCase.created_at)
        if case_ids:
            q = q.where(LegalCase.case_id.in_(case_ids))
        cases = (await db.execute(q)).scalars().all()
        for case in cases:
            before = snapshot(case)
            meta = extract_case_metadata(case.full_text or "", case.judges or [])
            core_issue, outcome = await summarize_case(case.full_text or "", meta, generate_text)
            old_name = case.case_name
            apply_case_metadata(case, meta, core_issue, outcome)
            after = snapshot(case)
            diff = [f for f in before if before[f] != after[f]]
            print(f"\n{'change' if diff else 'ok    '} {case.case_name}  [{case.case_id}]")
            for f in diff:
                print(f"   {f}:\n      before: {before[f]}\n      after:  {after[f]}")
            if diff:
                changed += 1
            if case.case_name != old_name:
                renamed.append((case.case_id, case.case_name))
        if apply and changed:
            await db.commit()
        else:
            await db.rollback()
    await engine.dispose()

    if apply:
        for case_id, name in renamed:
            n = update_chroma_case_name(case_id, name)
            print(f"   Chroma: case_name updated on {n} vector(s) of {case_id}")
        print(f"\n{changed} judgment(s) updated.")
    else:
        print(f"\n{changed} judgment(s) would change"
              + (f" ({len(renamed)} renamed — their Chroma case_name metadata too)" if renamed else "")
              + ". Re-run with --apply to write (backend stopped).")
    return 0


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--apply", action="store_true", help="write the changes (default: preview only)")
    p.add_argument("--case-id", action="append", default=[], help="limit to these case ids (repeatable)")
    a = p.parse_args()
    sys.exit(asyncio.run(main(a.apply, a.case_id)))
