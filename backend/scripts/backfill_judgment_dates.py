"""Re-derive judgment dates for already-indexed judgments.

Judgments indexed before the judgment-date fix store the first date the
entity extractor found (D.K. Basu: 26 Aug 1986, the letter that started the
case) instead of the decision date (18 Dec 1996). This re-reads each
judgment's stored full text with the same extractor new uploads now use.

DRY RUN BY DEFAULT — it only reads and prints the proposed changes. Writes
happen only with --apply, and only for dates the court states explicitly
(header / "Decided on" / signature block), never for NER fallbacks.

Run from backend/:
    .venv/Scripts/python.exe scripts/backfill_judgment_dates.py            # preview
    .venv/Scripts/python.exe scripts/backfill_judgment_dates.py --apply    # write

Not updated here: the "date" metadata on Chroma vectors (shown on search
results and citations) — run scripts/backfill_chunk_dates.py afterwards (see
docs/deployment.md "Backfills" for the full order).
"""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.core.database import AsyncSessionLocal, engine  # noqa: E402
from app.models.case import LegalCase  # noqa: E402
from app.services.ai.judgment_date import extract_judgment_date  # noqa: E402

TRUSTED_SOURCES = {"header", "decided_on", "signature"}


async def main(apply: bool) -> int:
    changed = 0
    async with AsyncSessionLocal() as db:
        cases = (
            (await db.execute(select(LegalCase).order_by(LegalCase.created_at)))
            .scalars()
            .all()
        )
        for case in cases:
            found = extract_judgment_date(
                case.full_text or "", [case.date_raw] if case.date_raw else []
            )
            current = case.judgment_date.isoformat() if case.judgment_date else "—"
            if not found or found.source not in TRUSTED_SOURCES:
                print(
                    f"keep   {current:10}  {case.case_name[:60]}  (no court-stated date found)"
                )
                continue
            if case.judgment_date == found.value:
                print(f"ok     {current:10}  {case.case_name[:60]}  ({found.source})")
                continue
            proposed = found.value.isoformat()
            print(f"change {current:10} -> {proposed}  {case.case_name[:60]}")
            print(f"       source: {found.source} ({found.raw})")
            changed += 1
            if apply:
                case.judgment_date = found.value
                case.date_raw = found.raw[:100]
                case.extra_metadata = {
                    **(case.extra_metadata or {}),
                    "judgment_date_source": found.source,
                }
        if apply and changed:
            await db.commit()
        else:
            await db.rollback()
    await engine.dispose()
    outcome = "updated" if apply else "would change (re-run with --apply to write)"
    print(f"\n{changed} judgment(s) {outcome}.")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--apply", action="store_true", help="write the changes (default: preview only)"
    )
    sys.exit(asyncio.run(main(parser.parse_args().apply)))
