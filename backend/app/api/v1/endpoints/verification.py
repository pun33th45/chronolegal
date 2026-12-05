"""Claim-level evidence verification of an answer against given passages.

POST /verify/ — the same verifier the chat pipeline runs after generation,
exposed for re-checking an answer or for evaluation tooling.
"""

import asyncio

from fastapi import APIRouter, Depends, Request

from app.middleware.rate_limit import verify_limit
from app.api.v1.endpoints.auth import get_current_user
from app.schemas.chat import VerifyRequest
from app.services.verification.verifier import EvidencePassage, verify_answer

router = APIRouter()


@router.post("/")
@verify_limit()
async def verify(payload: VerifyRequest, current_user=Depends(get_current_user), request: Request = None):
    passages = [EvidencePassage(**p.model_dump()) for p in payload.passages]
    return await asyncio.get_running_loop().run_in_executor(
        None, lambda: verify_answer(payload.answer, passages, correct=payload.correct, use_nli=payload.use_nli)
    )
