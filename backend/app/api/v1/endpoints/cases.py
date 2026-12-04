from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import FileResponse
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.auth import get_current_admin, get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.schemas.case import (
    CaseChunkRead,
    CasePassageRead,
    LegalCaseRead,
    LegalCaseSummary,
    SimilarCaseResult,
)
from app.services.legal.access import can_read, readable_case, readable_db_id
from app.services.legal.case_service import CaseService
from app.services.legal.provenance import uploader_id

router = APIRouter()

def _can_delete(case_id: str, current_user) -> bool:
    """Deletion policy. Reading is decided by services/legal/access.py
    (an upload is private to its uploader unless published; corpus
    judgments are shared). Deleting is destructive and irreversible, so it is
    limited to:
      * the user who uploaded the judgment, and
      * administrators (who may also delete seeded/imported judgments, and
        other users' uploads for moderation; they cannot read those).
    A user who can read but not delete the judgment gets 403; one who cannot
    read it gets 404, exactly as for a judgment that does not exist."""
    if current_user is None:
        return False
    if getattr(current_user, "is_admin", False):
        return True
    owner = uploader_id(case_id)
    return owner is not None and owner == str(current_user.id).lower()


@router.get("/", response_model=list[LegalCaseSummary])
async def list_cases(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    court: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    act: str | None = None,
    q: str | None = Query(default=None, description="Case name search"),
    sort_by: str | None = Query(default=None, pattern="^(recent|name|chunks)$"),
    mine: bool = Query(default=False, description="Only judgments uploaded by the current user"),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    svc = CaseService(db)
    cases = await svc.list_cases(
        visible_for=current_user,
        uploaded_by=current_user.id if mine else None,
        page=page,
        page_size=page_size,
        court=court,
        date_from=date_from,
        date_to=date_to,
        act=act,
        q=q,
        sort_by=sort_by,
    )
    return [
        LegalCaseSummary.model_validate(c).model_copy(
            update={"can_delete": _can_delete(c.case_id, current_user)}
        )
        for c in cases
    ]


@router.get("/count")
async def count_cases(
    court: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    act: str | None = None,
    q: str | None = None,
    mine: bool = Query(default=False, description="Only judgments uploaded by the current user"),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    svc = CaseService(db)
    total = await svc.count_cases(
        visible_for=current_user,
        court=court, date_from=date_from, date_to=date_to, act=act, q=q,
        uploaded_by=current_user.id if mine else None,
    )
    return {"total": total}


@router.get("/stats")
async def get_case_stats(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lightweight overview of the judgments this user can read (one query)."""
    return await CaseService(db).get_stats(visible_for=current_user)


@router.get("/index-info")
async def get_index_info(current_user=Depends(get_current_admin)):
    """Read-only facts about the search index (Index Inspector page)."""
    import asyncio

    from app.services.ai.index_info import index_info

    return await asyncio.get_event_loop().run_in_executor(None, index_info)


@router.get("/{case_id}", response_model=LegalCaseRead)
async def get_case(
    case_id: str,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    case = await readable_case(db, case_id, current_user, svc=CaseService(db))
    return LegalCaseRead.model_validate(case).model_copy(
        update={"can_delete": _can_delete(case.case_id, current_user)}
    )


@router.get("/{case_id}/chunks", response_model=list[CaseChunkRead])
async def get_case_chunks(
    case_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    q: str | None = Query(default=None, max_length=200, description="Filter passages containing this text"),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    db_id = await readable_db_id(db, case_id, current_user, svc=CaseService(db))
    return await CaseService(db).get_chunks(db_id, page=page, page_size=page_size, q=q or None)


@router.get("/{case_id}/chunks/count")
async def count_case_chunks(
    case_id: str,
    q: str | None = Query(default=None, max_length=200),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    db_id = await readable_db_id(db, case_id, current_user, svc=CaseService(db))
    return {"total": await CaseService(db).count_chunks(db_id, q=q or None)}


@router.get("/{case_id}/summary", response_model=LegalCaseSummary)
async def get_case_summary(
    case_id: str,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Case metadata without the full judgment text."""
    case = await readable_case(db, case_id, current_user, full_text=False, svc=CaseService(db))
    return LegalCaseSummary.model_validate(case).model_copy(
        update={"can_delete": _can_delete(case.case_id, current_user)}
    )


@router.get("/{case_id}/chunks/{chunk_index}/vector")
async def get_chunk_vector(
    case_id: str,
    chunk_index: int,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """The stored embedding of one passage, read-only, straight from the
    vector index (loaded only when the user opens it)."""
    import asyncio
    import math

    from app.services.ai.embedding_service import get_collection

    await readable_db_id(db, case_id, current_user, svc=CaseService(db))
    if chunk_index < 0:
        raise HTTPException(status_code=404, detail="Case not found")
    found = await asyncio.get_event_loop().run_in_executor(
        None,
        lambda: get_collection().get(ids=[f"{case_id}__chunk_{chunk_index}"], include=["embeddings"]),
    )
    embeddings = found.get("embeddings")
    if embeddings is None or len(embeddings) == 0:
        raise HTTPException(status_code=404, detail="No vector stored for this passage")
    values = [float(v) for v in embeddings[0]]
    return {
        "chunk_index": chunk_index,
        "dimensions": len(values),
        "l2_norm": round(math.sqrt(sum(v * v for v in values)), 6),
        "min": round(min(values), 6),
        "max": round(max(values), 6),
        "values": [round(v, 6) for v in values],
    }


class RetrieveRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    top_k: int = Field(default=5, ge=1, le=10)


@router.post("/{case_id}/retrieve")
async def retrieve_case_passages(
    case_id: str,
    payload: RetrieveRequest,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Which passages of this judgment the real retrieval pipeline returns for
    a question (the same case-scoped path Compare uses: query rewrite, dense
    retrieval with the question and the rewrite, BM25 fusion, cross-encoder
    rerank). No answer is generated."""
    import time

    from app.services.ai.rag_pipeline import RAGPipeline

    case = await readable_case(db, case_id, current_user, full_text=False, svc=CaseService(db))
    start = time.perf_counter()
    from app.services.legal.access import retrieval_scope

    rag = RAGPipeline(scope=await retrieval_scope(db, current_user))
    passages = await rag._case_evidence(
        payload.question, case.case_id, case.case_name, payload.top_k
    )
    return {
        "question": payload.question,
        "threshold": settings.SIMILARITY_THRESHOLD,
        "latency_ms": int((time.perf_counter() - start) * 1000),
        "results": [
            {
                "chunk_index": meta.get("chunk_index"),
                "page_number": meta.get("page_number"),
                "relevance": round(float(score), 4),  # cross-encoder score, 0–1
                "excerpt": doc[:400],
            }
            for doc, meta, score in passages
        ],
    }


@router.get("/{case_id}/passages/{chunk_index}", response_model=CasePassageRead)
async def get_case_passage(
    case_id: str,
    chunk_index: int,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """The exact passage a citation points to (citation chunk_id is
    "{case_id}__chunk_{chunk_index}"). Uploaded judgments have it in
    case_chunks; seeded cases were embedded straight into the vector index,
    so fall back to reading that same passage from Chroma by its id."""
    import asyncio

    svc = CaseService(db)
    db_id = await readable_db_id(db, case_id, current_user, svc=CaseService(db))

    chunk = await svc.get_chunk_by_index(db_id, chunk_index)
    if chunk is not None:
        return CasePassageRead(
            chunk_index=chunk.chunk_index,
            content=chunk.content,
            section_header=(chunk.chunk_metadata or {}).get("section_header"),
            page_number=chunk.page_number,
            start_char=chunk.start_char,
            end_char=chunk.end_char,
        )

    from app.services.ai.embedding_service import get_collection

    try:
        collection = get_collection()
        found = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: collection.get(
                ids=[f"{case_id}__chunk_{chunk_index}"],
                include=["documents", "metadatas"],
            ),
        )
    except Exception as e:
        logger.warning(f"Passage lookup failed for case_id={case_id}: {e}")
        found = {"documents": []}
    if not found.get("documents"):
        raise HTTPException(status_code=404, detail="Source passage unavailable")
    meta = (found.get("metadatas") or [{}])[0] or {}
    return CasePassageRead(
        chunk_index=chunk_index,
        content=found["documents"][0],
        section_header=meta.get("section_header"),
        start_char=meta.get("start_char"),
        end_char=meta.get("end_char"),
    )


_MEDIA_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain; charset=utf-8",
}


@router.get("/{case_id}/file")
async def get_case_file(
    case_id: str,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """The original uploaded file, so a citation can be checked against the
    judgment itself. 404 for seeded cases and uploads made before files were
    kept."""
    from app.services.ai.document_processor import DocumentProcessor

    await readable_db_id(db, case_id, current_user, svc=CaseService(db))
    path = DocumentProcessor.original_path(case_id)
    if path is None:
        raise HTTPException(status_code=404, detail="Original file not available")
    return FileResponse(
        path,
        media_type=_MEDIA_TYPES.get(path.suffix, "application/octet-stream"),
        headers={"Cache-Control": "private, no-store"},
    )


@router.get("/{case_id}/similar", response_model=list[SimilarCaseResult])
async def get_similar_cases(
    case_id: str,
    top_k: int = Query(default=5, ge=1, le=20),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.services.ai.search_service import SearchService

    from app.services.legal.access import retrieval_scope

    case = await readable_case(db, case_id, current_user, full_text=False, svc=CaseService(db))
    scope = await retrieval_scope(db, current_user)
    search_svc = SearchService()
    return await search_svc.find_similar_cases(
        case_id=case_id, case_name=case.case_name, top_k=top_k, scope=scope
    )


@router.delete("/{case_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_case(
    case_id: str,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Deletes a judgment, its chunks and its vectors as one unit.

    Order: the Postgres rows are deleted inside the open transaction (case
    row + case_chunks via ON DELETE CASCADE) and flushed but NOT committed;
    then the judgment's Chroma vectors are removed; only then is the
    transaction committed. If the vector delete fails, the transaction is
    rolled back and nothing is deleted — no half-deleted judgment and no
    orphaned vectors that RAG could still retrieve.

    A judgment with no vectors (e.g. an older upload whose indexing never
    completed) or no chunks is still deletable: Chroma's filtered delete is
    a no-op when nothing matches.
    """
    import asyncio
    import time

    t0 = time.perf_counter()
    marks: dict[str, float] = {}

    def mark(stage: str) -> None:
        marks[stage] = round((time.perf_counter() - t0) * 1000 - sum(marks.values()), 1)

    # Unreadable is reported as missing, before any lookup, except to
    # administrators, who may delete any judgment (moderation) without being
    # able to read it.
    if not (can_read(case_id, current_user) or getattr(current_user, "is_admin", False)):
        raise HTTPException(status_code=404, detail="Case not found")
    svc = CaseService(db)
    case = await svc.get_summary_by_case_id(case_id)  # full text isn't needed to delete
    mark("lookup")
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")

    if not _can_delete(case_id, current_user):
        raise HTTPException(
            status_code=403,
            detail="You do not have permission to delete this judgment",
        )

    from app.services.ai.embedding_service import get_collection

    try:
        await svc.delete_case(case)
        await db.flush()
        mark("db_delete")
    except Exception as e:
        await db.rollback()
        logger.error(f"Postgres deletion failed for case_id={case_id}: {e}")
        raise HTTPException(
            status_code=500,
            detail="Unable to delete this judgment. Please try again.",
        )

    loop = asyncio.get_event_loop()
    try:
        collection = get_collection()
        await loop.run_in_executor(
            None, lambda: collection.delete(where={"case_id": case_id})
        )
        mark("chroma_delete")
    except Exception as e:
        await db.rollback()
        logger.error(
            f"Chroma deletion failed for case_id={case_id}; database changes "
            f"rolled back, nothing was deleted: {e}"
        )
        raise HTTPException(
            status_code=500,
            detail="Unable to delete this judgment. Please try again.",
        )

    try:
        await db.commit()
        mark("commit")
    except Exception as e:
        await db.rollback()
        logger.error(
            f"Commit failed for case_id={case_id} after its vectors were "
            f"removed; the case record remains and deleting it again will "
            f"complete cleanly: {e}"
        )
        raise HTTPException(
            status_code=500,
            detail="Unable to delete this judgment. Please try again.",
        )
    logger.info(f"Deleted judgment case_id={case_id}")

    # Its stored original file goes with it (best effort, after the commit).
    from app.services.ai.document_processor import DocumentProcessor

    original = DocumentProcessor.original_path(case_id)
    if original is not None:
        try:
            original.unlink()
        except OSError as e:
            logger.warning(f"Could not remove original file for case_id={case_id}: {e}")

    # Its derived temporal event graph too (best effort).
    from app.services.temporal import store as temporal_store

    temporal_store.delete(case_id)

    # The RAG answer cache is keyed by a hash of (query, filters) — a
    # question identical to one asked before this deletion would otherwise
    # still resolve to its cached pre-deletion answer, even though the
    # underlying Chroma vectors are now genuinely gone. Clearing the whole
    # namespace (not just this case_id, which isn't recoverable from an
    # opaque hash) is cheap: it only costs the next asker one real
    # round-trip instead of a cache hit.
    from app.core.redis import cache

    await cache.delete_pattern("rag:*")
    mark("file_and_cache")
    logger.info(f"Delete timing for case_id={case_id} (ms): {marks}, total={sum(marks.values()):.1f}")

    return Response(status_code=status.HTTP_204_NO_CONTENT)
