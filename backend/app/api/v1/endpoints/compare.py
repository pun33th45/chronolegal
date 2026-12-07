from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.middleware.rate_limit import llm_limit
from app.api.v1.endpoints.auth import get_current_user
from app.core.database import get_db
from app.schemas.chat import Citation
from app.services.ai.prompt_templates import COMPARE_GENERAL_QUESTION
from app.services.ai.rag_pipeline import RAGPipeline
from app.services.legal.case_service import CaseService
from app.services.legal.access import readable_case, retrieval_scope

router = APIRouter()



class CompareRequest(BaseModel):
    case_a: str = Field(min_length=1, max_length=255)
    case_b: str = Field(min_length=1, max_length=255)
    question: str | None = Field(default=None, max_length=500)


class CompareResponse(BaseModel):
    case_a: str
    case_b: str
    question: str
    answer: str
    sufficient_context: bool
    citations: list[Citation]
    latency_ms: int


@router.post("/", response_model=CompareResponse)
@llm_limit()
async def compare_cases(
    payload: CompareRequest,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    """Grounded comparison of two judgments already in the knowledge base:
    representative passages from each (facts, issue, reasoning, decision,
    directions) plus passages matching the question, if one is given.
    Nothing is re-uploaded or re-embedded."""
    if payload.case_a == payload.case_b:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Select two different judgments to compare.",
        )

    cases = []
    for case_id in (payload.case_a, payload.case_b):
        # 404 unless this user may read both judgments (the same response
        # as for a judgment that does not exist).
        case = await readable_case(db, case_id, current_user, full_text=False, svc=CaseService(db))
        if not case.is_embedded:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"“{case.case_name}” is still being indexed. Try again shortly.",
            )
        cases.append({"case_id": case.case_id, "case_name": case.case_name})

    question = (payload.question or "").strip() or None
    rag = RAGPipeline(scope=await retrieval_scope(db, current_user))
    result = await rag.compare(cases[0], cases[1], question)
    return CompareResponse(
        case_a=payload.case_a,
        case_b=payload.case_b,
        question=question or COMPARE_GENERAL_QUESTION,
        answer=result.answer,
        sufficient_context=result.sufficient_context,
        citations=result.citations,
        latency_ms=result.latency_ms,
    )
