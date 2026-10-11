"""Copy each judgment's date from its case record into the "date" metadata of
its Chroma vectors — metadata only, nothing is re-embedded.

The vectors' "date" is what search results and citations show and what the
answer prompt's "Court: … | Date: …" line carries. Judgments indexed before
the judgment-date fix store the extractor's first date in its raw form
(D.K. Basu: "26th August 1986"). The value written is the case record's
judgment_date as ISO YYYY-MM-DD, which every reader handles: the citation
card's year regex, the Search page, the browser's Date parser (it rejects
"26th August 1986" and day-first "18/12/1996") and the prompt text. New
uploads write the same format. With no judgment_date, the raw date is kept.

DRY RUN BY DEFAULT — it only reads and prints. With --apply, writes are made
with Collection.update(metadatas=...) — embeddings and documents are not
passed, so they are left exactly as they are.

Run order: AFTER scripts/backfill_judgment_dates.py --apply, since the case
record is the source (see docs/deployment.md "Backfills"). The dry run also
shows what would change once that pending date backfill is applied.
Stop the backend before --apply: embedded Chroma is not safe to write from
two processes at once.

Run from backend/:
    .venv/Scripts/python.exe scripts/backfill_chunk_dates.py            # preview
    .venv/Scripts/python.exe scripts/backfill_chunk_dates.py --apply    # write
"""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")

from sqlalchemy import select  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.database import AsyncSessionLocal, engine  # noqa: E402
from app.models.case import LegalCase  # noqa: E402
from app.services.ai.judgment_date import extract_judgment_date  # noqa: E402

TRUSTED_SOURCES = {"header", "decided_on", "signature"}  # as backfill_judgment_dates.py
BATCH = 1000


def chunk_date(judgment_date, date_raw) -> str:
    """The value vectors carry — must match document_processor's."""
    return judgment_date.isoformat() if judgment_date else (date_raw or "")


def open_collection():
    import chromadb

    if settings.CHROMA_MODE == "embedded":
        client = chromadb.PersistentClient(path=settings.CHROMA_PERSIST_DIRECTORY)
    else:
        client = chromadb.HttpClient(host=settings.CHROMA_HOST, port=settings.CHROMA_PORT)
    return client.get_collection(settings.CHROMA_COLLECTION_NAME)  # never creates one


async def main(apply: bool) -> int:
    async with AsyncSessionLocal() as db:
        rows = (
            await db.execute(
                select(
                    LegalCase.case_id, LegalCase.case_name, LegalCase.judgment_date,
                    LegalCase.date_raw, LegalCase.full_text,
                ).order_by(LegalCase.created_at)
            )
        ).all()
        await db.rollback()
    await engine.dispose()

    col = open_collection()
    now_total = projected_total = 0
    sample_shown = False
    for case in rows:
        got = col.get(where={"case_id": case.case_id}, include=["metadatas"])
        ids, metas = got["ids"], got["metadatas"]
        target = chunk_date(case.judgment_date, case.date_raw)
        found = extract_judgment_date(case.full_text or "", [case.date_raw] if case.date_raw else [])
        projected = (
            chunk_date(found.value, found.raw) if found and found.source in TRUSTED_SOURCES else target
        )
        stale_now = [i for i, m in enumerate(metas) if m.get("date") != target]
        stale_projected = [i for i, m in enumerate(metas) if m.get("date") != projected]
        now_total += len(stale_now)
        projected_total += len(stale_projected)
        current = sorted({m.get("date") for m in metas}, key=str)
        print(f"{case.case_name[:60]}")
        print(f"  vectors: {len(ids)}   stored date(s): {current}")
        print(f"  from case record now:            {target!r:16} -> {len(stale_now)} would change")
        if projected != target:
            print(f"  after judgment-date backfill:    {projected!r:16} -> {len(stale_projected)} would change")
        if not sample_shown and (stale_now or stale_projected):
            i = (stale_now or stale_projected)[0]
            before = metas[i]
            print(f"  sample {ids[i]}:")
            print(f"    before:                        {json.dumps(before, sort_keys=True)}")
            print(f"    after (case record now):       {json.dumps({**before, 'date': target}, sort_keys=True)}")
            if projected != target:
                print(f"    after (dates backfilled first): {json.dumps({**before, 'date': projected}, sort_keys=True)}")
            sample_shown = True
        if apply and stale_now:
            for b in range(0, len(stale_now), BATCH):
                part = stale_now[b : b + BATCH]
                col.update(ids=[ids[i] for i in part], metadatas=[{**metas[i], "date": target} for i in part])

    if apply:
        print(f"\n{now_total} vector(s) updated (metadata only).")
    else:
        print(f"\n{now_total} vector(s) would change from the case records as they are now.")
        print(f"{projected_total} vector(s) would change once backfill_judgment_dates.py --apply has run.")
        print("Re-run with --apply to write (after the judgment-date backfill).")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--apply", action="store_true", help="write the changes (default: preview only)")
    sys.exit(asyncio.run(main(parser.parse_args().apply)))
