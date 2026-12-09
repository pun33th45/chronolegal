"""Legal event extraction, temporal knowledge graph and temporal QA.

GET  /temporal/{case_id}/graph   — events, relations, contradictions, graph
GET  /temporal/{case_id}/events  — events only (+ contradictions)
POST /temporal/{case_id}/extract — rebuild the graph from the indexed passages
POST /temporal/{case_id}/query   — answer a temporal question from the graph: chronology
                                   (reasoning.py), or which court / which cited cases
                                   (graph_questions.py); deterministic, no language model
"""

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.middleware.rate_limit import llm_limit
from app.api.v1.endpoints.auth import get_current_user
from app.core.database import get_db
from app.schemas.chat import TemporalQueryRequest
from app.services.legal.case_service import CaseService
from app.services.legal.access import readable_case
from app.services.temporal import store as temporal_store
from app.services.temporal.graph_questions import answer_question

router = APIRouter()


async def _graph(case_id: str, db: AsyncSession, user, force: bool = False) -> dict:
    # 404 unless this user may read the judgment (services/legal/access.py).
    await readable_case(db, case_id, user, full_text=False, svc=CaseService(db))
    from app.services.ai.embedding_service import get_collection

    try:
        doc = await temporal_store.get_or_build(case_id, get_collection(), force=force)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid case id")
    if doc is None:
        raise HTTPException(
            status_code=409,
            detail="This judgment has no indexed passages yet, so no events can be extracted.",
        )
    return doc


@router.get("/{case_id}/graph")
async def get_graph(case_id: str, current_user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await _graph(case_id, db, current_user)


@router.get("/{case_id}/events")
async def get_events(case_id: str, current_user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    doc = await _graph(case_id, db, current_user)
    return {
        "case_id": doc["case_id"], "case_name": doc["case_name"], "events": doc["events"],
        "contradictions": doc["contradictions"], "stats": doc["stats"],
        "extractor_version": doc["extractor_version"],
    }


@router.post("/{case_id}/extract")
@llm_limit()
async def extract(case_id: str, current_user=Depends(get_current_user), db: AsyncSession = Depends(get_db), request: Request = None):
    return await _graph(case_id, db, current_user, force=True)


@router.post("/{case_id}/query")
async def query(
    case_id: str,
    payload: TemporalQueryRequest,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    doc = await _graph(case_id, db, current_user)
    # Chronology questions go to the reasoning engine unchanged; "which court"
    # and "which cases are cited" questions are answered from the same graph.
    return answer_question(payload.question, doc)
