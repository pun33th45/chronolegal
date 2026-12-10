import uuid
from datetime import date
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.models.case import CaseChunk, LegalCase
from app.services.legal.access import VISIBLE_SQL, visible_params, visible_to


class CaseService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create_case(
        self,
        case_id: str,
        case_name: str,
        full_text: str,
        court: str | None = None,
        source_file: str | None = None,
    ) -> LegalCase:
        """Persists an uploaded document as a real LegalCase row so it
        shows up in Case Viewer / list_cases / analytics like any seeded
        case — not just as vectors floating in Chroma."""
        case = LegalCase(
            case_id=case_id,
            case_name=case_name,
            court=court,
            full_text=full_text,
            text_length=len(full_text),
            source_file=source_file,
        )
        self.db.add(case)
        await self.db.flush()
        return case

    async def add_chunks(
        self,
        case_db_id: uuid.UUID,
        chunks: list[tuple[str, dict[str, Any]]],
        chroma_ids: list[str],
    ) -> None:
        """chunks: (text, metadata) pairs from LegalChunker.chunk_legal();
        chroma_ids: the matching Chroma document ids, same order/length,
        stored for bidirectional lookup between the two stores (ADR-002)."""
        for (chunk_text, meta), chroma_id in zip(chunks, chroma_ids, strict=True):
            self.db.add(
                CaseChunk(
                    case_id=case_db_id,
                    chunk_index=meta["chunk_index"],
                    content=chunk_text,
                    chroma_id=chroma_id,
                    page_number=meta.get("page_number"),
                    start_char=meta.get("start_char"),
                    end_char=meta.get("end_char"),
                    chunk_metadata={"section_header": meta.get("section_header")},
                )
            )

    async def get_by_case_id(self, case_id: str) -> LegalCase | None:
        result = await self.db.execute(
            select(LegalCase).where(LegalCase.case_id == case_id)
        )
        return result.scalar_one_or_none()

    async def get_db_id(self, case_id: str) -> uuid.UUID | None:
        """Primary key only — for endpoints that just need to know the case
        exists, without loading its (up to ~400KB) full text."""
        result = await self.db.execute(select(LegalCase.id).where(LegalCase.case_id == case_id))
        return result.scalar_one_or_none()

    async def get_summary_by_case_id(self, case_id: str) -> LegalCase | None:
        """The case without its full text (headers, lists, inspectors)."""
        result = await self.db.execute(
            select(LegalCase).options(defer(LegalCase.full_text)).where(LegalCase.case_id == case_id)
        )
        return result.scalar_one_or_none()

    async def get_by_db_id(self, db_id: uuid.UUID) -> LegalCase | None:
        result = await self.db.execute(select(LegalCase).where(LegalCase.id == db_id))
        return result.scalar_one_or_none()

    async def list_cases(
        self,
        page: int = 1,
        page_size: int = 20,
        court: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        act: str | None = None,
        q: str | None = None,
        sort_by: str | None = None,
        uploaded_by: uuid.UUID | None = None,
        visible_for: Any = None,
    ) -> list[LegalCase]:
        # The list response (LegalCaseSummary) never includes full_text, and a
        # single judgment can be ~400KB: loading it here pulled megabytes per
        # Knowledge Base page from the database for nothing.
        query = select(LegalCase).options(defer(LegalCase.full_text))
        if visible_for is not None:
            query = query.where(visible_to(visible_for))
        if uploaded_by:
            query = query.where(self._uploaded_by(uploaded_by))
        if court:
            query = query.where(LegalCase.court == court)
        if date_from:
            query = query.where(LegalCase.judgment_date >= date_from)
        if date_to:
            query = query.where(LegalCase.judgment_date <= date_to)
        if act:
            # SQLAlchemy's ARRAY comparator .any(scalar) compiles to
            # `scalar = ANY(array_column)` — the documented ARRAY-specific
            # overload, distinct from the boolean-criteria relationship
            # .any() overload mypy's stub resolves to here. Verified
            # correct against real PostgreSQL by
            # tests/integration/test_array_queries.py.
            query = query.where(LegalCase.acts.any(act))  # type: ignore[arg-type]
        if q:
            # Simple case-insensitive substring match — the Knowledge Base
            # page's "search judgments" box. Deliberately not routed through
            # SearchService's semantic/BM25 pipeline, which answers a
            # different question ("what's relevant to this query") than
            # what this needs ("find the judgment named roughly this").
            query = query.where(LegalCase.case_name.ilike(f"%{q}%"))

        # sort_by is additive and optional: omitting it keeps every existing
        # caller's behavior (judgment_date desc) unchanged.
        if sort_by == "name":
            query = query.order_by(LegalCase.case_name.asc())
        elif sort_by == "chunks":
            query = query.order_by(LegalCase.chunk_count.desc())
        elif sort_by == "recent":
            query = query.order_by(LegalCase.created_at.desc())
        else:
            query = query.order_by(LegalCase.judgment_date.desc())

        offset = (page - 1) * page_size
        query = query.offset(offset).limit(page_size)
        result = await self.db.execute(query)
        return list(result.scalars().all())

    @staticmethod
    def _uploaded_by(user_id: uuid.UUID):
        """Judgments this user uploaded: uploads are id'd
        "upload_{user_id}_{task}" (document_processor.py) — the existing
        ownership record, there is no separate owner column."""
        return LegalCase.case_id.startswith(f"upload_{user_id}_", autoescape=True)

    async def get_stats(self, visible_for: Any = None) -> dict:
        """Corpus overview for the dashboard in one query: totals, distinct
        courts (excluding the upload placeholder), judgment-date range and
        when the latest judgment was indexed. No full text, no vector store.
        With visible_for, only the judgments that user may read."""
        court = func.lower(func.trim(LegalCase.court))
        stmt = select(
            func.count(LegalCase.id),
            func.count(func.distinct(LegalCase.court)).filter(
                LegalCase.court.isnot(None), court != "uploaded document", court != ""
            ),
            func.min(LegalCase.judgment_date),
            func.max(LegalCase.judgment_date),
            func.max(LegalCase.created_at),
            func.coalesce(func.sum(LegalCase.chunk_count), 0),
        )
        if visible_for is not None:
            stmt = stmt.where(visible_to(visible_for))
        row = (await self.db.execute(stmt)).one()
        return {
            "total_judgments": row[0],
            "courts": row[1],
            "earliest_judgment_date": row[2],
            "latest_judgment_date": row[3],
            "last_indexed_at": row[4],
            "total_passages": int(row[5] or 0),
        }

    async def count_cases(
        self,
        court: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        act: str | None = None,
        q: str | None = None,
        uploaded_by: uuid.UUID | None = None,
        visible_for: Any = None,
    ) -> int:
        query = select(func.count(LegalCase.id))
        if visible_for is not None:
            query = query.where(visible_to(visible_for))
        if uploaded_by:
            query = query.where(self._uploaded_by(uploaded_by))
        if court:
            query = query.where(LegalCase.court == court)
        if date_from:
            query = query.where(LegalCase.judgment_date >= date_from)
        if date_to:
            query = query.where(LegalCase.judgment_date <= date_to)
        if act:
            query = query.where(LegalCase.acts.any(act))  # type: ignore[arg-type]
        if q:
            query = query.where(LegalCase.case_name.ilike(f"%{q}%"))
        result = await self.db.execute(query)
        return result.scalar_one() or 0

    async def get_chunks(
        self,
        case_db_id: uuid.UUID,
        page: int = 1,
        page_size: int = 20,
        q: str | None = None,
    ) -> list[CaseChunk]:
        offset = (page - 1) * page_size
        query = select(CaseChunk).where(CaseChunk.case_id == case_db_id)
        if q:
            query = query.where(CaseChunk.content.ilike(f"%{q}%"))
        result = await self.db.execute(
            query.order_by(CaseChunk.chunk_index).offset(offset).limit(page_size)
        )
        return list(result.scalars().all())

    async def count_chunks(self, case_db_id: uuid.UUID, q: str | None = None) -> int:
        query = select(func.count(CaseChunk.id)).where(CaseChunk.case_id == case_db_id)
        if q:
            query = query.where(CaseChunk.content.ilike(f"%{q}%"))
        return (await self.db.execute(query)).scalar_one() or 0

    async def get_chunk_by_index(
        self, case_db_id: uuid.UUID, chunk_index: int
    ) -> CaseChunk | None:
        result = await self.db.execute(
            select(CaseChunk).where(
                CaseChunk.case_id == case_db_id, CaseChunk.chunk_index == chunk_index
            )
        )
        return result.scalars().first()

    async def delete_case(self, case: LegalCase) -> None:
        """Deletes the LegalCase row; the DB-level ON DELETE CASCADE on
        CaseChunk.case_id (see app/models/case.py) removes its chunks in
        the same statement. Callers are responsible for deleting the
        corresponding Chroma vectors separately — see the delete endpoint
        in app/api/v1/endpoints/cases.py for why that must happen first."""
        await self.db.delete(case)

    async def get_unembedded(self, limit: int = 1000) -> list[LegalCase]:
        result = await self.db.execute(
            select(LegalCase)
            .where(
                LegalCase.is_embedded
                == False  # noqa: E712 -- SQLAlchemy column, not a bool
            )
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_filter_options(self, visible_for: Any) -> dict[str, list[str]]:
        """The four get_distinct_* lists below in ONE round trip (~0.45 s
        each to Supabase from this backend; the queries take ~1 ms), from
        the judgments `visible_for` may read only."""
        vis = VISIBLE_SQL
        row = (
            await self.db.execute(
                text(
                    f"""
                    SELECT
                      ARRAY(SELECT DISTINCT court FROM legal_cases
                            WHERE court IS NOT NULL AND court <> '' AND {vis} ORDER BY court) AS courts,
                      ARRAY(SELECT v FROM (SELECT DISTINCT unnest(judges) AS v FROM legal_cases
                                           WHERE judges IS NOT NULL AND {vis}) t
                            WHERE v IS NOT NULL AND v <> '' ORDER BY v LIMIT 500) AS judges,
                      ARRAY(SELECT v FROM (SELECT DISTINCT unnest(acts) AS v FROM legal_cases
                                           WHERE acts IS NOT NULL AND {vis}) t
                            WHERE v IS NOT NULL AND v <> '' ORDER BY v LIMIT 500) AS acts,
                      ARRAY(SELECT DISTINCT decision_type FROM legal_cases
                            WHERE decision_type IS NOT NULL AND decision_type <> '' AND {vis}
                            ORDER BY decision_type) AS decision_types
                    """
                ),
                visible_params(visible_for),
            )
        ).mappings().one()
        return {k: list(row[k] or []) for k in ("courts", "judges", "acts", "decision_types")}

    async def get_distinct_courts(self) -> list[str]:
        result = await self.db.execute(
            select(LegalCase.court)
            .where(LegalCase.court.isnot(None))
            .distinct()
            .order_by(LegalCase.court)
        )
        return [r[0] for r in result.all() if r[0]]

    async def get_distinct_judges(self) -> list[str]:
        result = await self.db.execute(
            select(func.unnest(LegalCase.judges).label("judge"))
            .where(LegalCase.judges.isnot(None))
            .distinct()
            .order_by("judge")
            .limit(500)
        )
        return [r[0] for r in result.all() if r[0]]

    async def get_distinct_acts(self) -> list[str]:
        result = await self.db.execute(
            select(func.unnest(LegalCase.acts).label("act"))
            .where(LegalCase.acts.isnot(None))
            .distinct()
            .order_by("act")
            .limit(500)
        )
        return [r[0] for r in result.all() if r[0]]

    async def get_distinct_decision_types(self) -> list[str]:
        result = await self.db.execute(
            select(LegalCase.decision_type)
            .where(LegalCase.decision_type.isnot(None))
            .distinct()
            .order_by(LegalCase.decision_type)
        )
        return [r[0] for r in result.all() if r[0]]

    async def total_count(self) -> int:
        result = await self.db.execute(select(func.count(LegalCase.id)))
        return result.scalar_one() or 0
