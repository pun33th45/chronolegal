"""Clean up the stored bench of already-indexed judgments.

Judgments indexed before judge-name normalisation store every way the
extractor saw a judge named (D.K. Basu: "Kuldip Singh", "A.S. Anand",
"Dr. Anand, J." for a two-judge bench). This applies the same
normalize_judges() new uploads now use. API responses already show the
normalised bench; this makes the stored data (search filters, analytics
"top judges") match.

DRY RUN BY DEFAULT — it only reads and prints the proposed changes. Writes
happen only with --apply.

Run from backend/ (see docs/deployment.md "Backfills" for the run order):
    .venv/Scripts/python.exe scripts/backfill_judges.py            # preview
    .venv/Scripts/python.exe scripts/backfill_judges.py --apply    # write
"""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.core.database import AsyncSessionLocal, engine  # noqa: E402
from app.models.case import LegalCase  # noqa: E402
from app.services.ai.judge_names import normalize_judges  # noqa: E402


async def main(apply: bool) -> int:
    changed = 0
    async with AsyncSessionLocal() as db:
        cases = (
            (await db.execute(select(LegalCase).order_by(LegalCase.created_at)))
            .scalars()
            .all()
        )
        for case in cases:
            current = list(case.judges or [])
            proposed = normalize_judges(current)
            if proposed == current:
                print(f"ok     {case.case_name[:60]}  {current}")
                continue
            print(f"change {case.case_name[:60]}")
            print(f"       {current} -> {proposed}")
            changed += 1
            if apply:
                case.judges = proposed or None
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
