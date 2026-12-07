import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from app.middleware.rate_limit import llm_limit
from app.api.v1.endpoints.auth import get_current_user
from app.core.database import AsyncSessionLocal, get_db
from app.schemas.chat import ChatRequest, ChatResponse, StreamChunk
from app.schemas.conversation import (
    ConversationCreate,
    ConversationRead,
    ConversationUpdate,
    ConversationWithMessages,
)
from app.services.ai.rag_pipeline import RAGPipeline
from app.services.legal.access import (
    HIDDEN_ANSWER_NOTICE,
    can_read,
    hidden_message_ids,
    retrieval_scope,
    visible_history,
)
from app.services.legal.case_service import CaseService
from app.services.legal.conversation_service import ConversationService

router = APIRouter()

# Strong references to in-flight "save the user's message" tasks so they
# are not garbage-collected mid-write (see chat_stream).
_background_saves: set = set()


def _analysis(temporal: dict | None, verification: dict | None) -> dict | None:
    """What is stored with an assistant message besides its text."""
    out = {k: v for k, v in (("temporal", temporal), ("verification", verification)) if v is not None}
    return out or None


def _metadata_kwarg(temporal: dict | None, verification: dict | None) -> dict:
    analysis = _analysis(temporal, verification)
    return {"metadata": analysis} if analysis else {}


async def _resolve_case_name(filters: dict | None, db: AsyncSession, user) -> str | None:
    """When a question is scoped to one case, check the case exists and look
    up its real name so the query rewriter has something concrete to
    substitute for "this case" / "this judgment" instead of inventing a
    placeholder — real, per-request data, not a hardcoded case name.

    A scoped request for a malformed or unknown case id is rejected (422/404)
    before any retrieval runs: it must never be answered from the whole
    corpus, nor reach the vector-store filter as anything but a plain id.
    A judgment this user may not read (services/legal/access.py) is
    reported exactly like one that does not exist."""
    if not filters or "case_id" not in filters:
        return None
    case_id = filters["case_id"]
    if not isinstance(case_id, str) or not case_id.strip() or len(case_id) > 200:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid case id for case-scoped research.",
        )
    case = await CaseService(db).get_by_case_id(case_id) if can_read(case_id, user) else None
    if not case:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The selected judgment was not found, so case-scoped research cannot run.",
        )
    return case.case_name


@router.post("/", response_model=ChatResponse)
@llm_limit()
async def chat(
    payload: ChatRequest,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    conv_svc = ConversationService(db)

    if payload.stream:
        raise HTTPException(
            status_code=400,
            detail="Use /chat/stream for streaming responses",
        )

    # Validate the case scope first: a bad case id is rejected before anything
    # is saved or retrieved.
    case_name = await _resolve_case_name(payload.filters, db, current_user)
    # Retrieval may draw only on judgments this user can read.
    rag = RAGPipeline(scope=await retrieval_scope(db, current_user))

    # Create or fetch conversation
    if payload.conversation_id:
        conversation = await conv_svc.get(payload.conversation_id, current_user.id)
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
    else:
        conversation = await conv_svc.create(
            ConversationCreate(title="New Conversation"), current_user.id
        )

    # Save user message. is_first_message must be read before add_message():
    # its bulk UPDATE gets synchronized back into this in-memory `conversation`
    # object, so checking message_count afterwards always sees the
    # post-increment value.
    history = await visible_history(
        db, await conv_svc.get_messages(conversation.id, limit=10), current_user
    )
    is_first_message = conversation.message_count == 0
    await conv_svc.add_message(conversation.id, role="user", content=payload.message)

    # Run RAG pipeline
    result = await rag.run(
        query=payload.message,
        conversation_history=history,
        top_k=payload.top_k,
        filters=payload.filters,
        case_name=case_name,
    )

    # Save assistant message
    message = await conv_svc.add_message(
        conversation_id=conversation.id,
        role="assistant",
        content=result.answer,
        citations=result.citations,
        latency_ms=result.latency_ms,
        **_metadata_kwarg(result.temporal, result.verification),
    )

    # Auto-title conversation from first message
    if is_first_message:
        title = payload.message[:80] + ("..." if len(payload.message) > 80 else "")
        await conv_svc.update(
            conversation.id, current_user.id, ConversationUpdate(title=title)
        )

    return ChatResponse(
        conversation_id=conversation.id,
        message_id=message.id,
        answer=result.answer,
        citations=result.citations,
        related_cases=result.related_cases,
        query_rewritten=result.rewritten_query,
        context_used=result.context_used,
        sufficient_context=result.sufficient_context,
        latency_ms=result.latency_ms,
        token_count=result.token_count,
        generated_at=datetime.now(timezone.utc),
        temporal=result.temporal,
        verification=result.verification,
    )


@router.post("/stream")
@llm_limit()
async def chat_stream(
    payload: ChatRequest,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    # Only what the research itself needs runs before the stream starts: an
    # existing conversation's ownership check (so a bad id is still a real
    # 404) and history, plus the scoped case's name. Creating a new
    # conversation and saving the user's message don't affect the answer, so
    # they run concurrently with retrieval in their own session (Supabase is
    # ~300ms per round trip away; doing them first delayed the first event by
    # several seconds). They are awaited before the assistant reply is saved,
    # so message order in the conversation is unchanged.
    import asyncio

    conv_svc = ConversationService(db)
    user_id = current_user.id

    existing_id = None
    history = []
    if payload.conversation_id:
        conversation = await conv_svc.get(payload.conversation_id, user_id)
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
        existing_id = conversation.id
        history = await visible_history(
            db, await conv_svc.get_messages(conversation.id, limit=10), current_user
        )
    case_name = await _resolve_case_name(payload.filters, db, current_user)
    rag = RAGPipeline(scope=await retrieval_scope(db, current_user))

    async def save_user_message() -> tuple[uuid.UUID, bool]:
        async with AsyncSessionLocal() as session:
            svc = ConversationService(session)
            if existing_id is not None:
                conv = await svc.get(existing_id, user_id)
            else:
                conv = await svc.create(ConversationCreate(title="New Conversation"), user_id)
            # Must read message_count before add_message(): its bulk UPDATE
            # (`message_count = message_count + 1`) is synchronized back into
            # this in-memory object, so checking afterwards would never
            # detect "this was the first message".
            is_first = conv.message_count == 0
            await svc.add_message(conv.id, role="user", content=payload.message)
            await session.commit()
            return conv.id, is_first

    async def event_generator():
        full_answer = ""
        citations = []
        temporal = None
        verification = None
        conversation_id = existing_id
        # Not cancelled if the client disconnects: the question is still saved.
        persist = asyncio.create_task(save_user_message())
        _background_saves.add(persist)
        persist.add_done_callback(_background_saves.discard)
        try:
            async for chunk in rag.stream(
                query=payload.message,
                conversation_history=history,
                top_k=payload.top_k,
                filters=payload.filters,
                case_name=case_name,
            ):
                if chunk.type == "text":
                    full_answer += chunk.content or ""
                elif chunk.type == "citation":
                    citations = chunk.citations or []
                elif chunk.type == "temporal":
                    temporal = chunk.temporal
                elif chunk.type == "verification":
                    verification = chunk.verification

                data = chunk.model_dump_json()
                yield f"data: {data}\n\n"

            conversation_id, is_first_message = await persist
            # Same clean-up run() applies: drop [N] markers that point at no
            # retrieved passage, so the saved answer (which replaces the
            # streamed text on screen) never cites a passage that isn't there.
            # Streamed tokens are passed through as generated; the saved answer
            # uses "[n]" markers ("【n】" from gpt-oss normalised), as run() does.
            from app.services.ai.citations import normalize_citation_markers

            full_answer = rag._strip_invalid_citations(normalize_citation_markers(full_answer), len(citations))
            # The verified answer (unsupported claims removed) is what is saved;
            # the draft stays in the verification record.
            if verification and verification.get("verified_answer"):
                full_answer = verification["verified_answer"]

            # Persist final answer using a fresh session: by the time this
            # generator runs, FastAPI has already torn down the request-scoped
            # `db` (get_db commits + closes it as soon as the endpoint function
            # returns the StreamingResponse object, well before the streamed
            # body — and this generator — actually finish). Writes through the
            # closed `db` silently never commit instead of raising, which is
            # what let the assistant's answer vanish from conversation history
            # on reload without ever surfacing as an error.
            async with AsyncSessionLocal() as fresh_db:
                fresh_conv_svc = ConversationService(fresh_db)
                await fresh_conv_svc.add_message(
                    conversation_id=conversation_id,
                    role="assistant",
                    content=full_answer,
                    citations=citations,
                    **_metadata_kwarg(temporal, verification),
                )
                if is_first_message:
                    title = payload.message[:80] + (
                        "..." if len(payload.message) > 80 else ""
                    )
                    await fresh_conv_svc.update(
                        conversation_id,
                        user_id,
                        ConversationUpdate(title=title),
                    )
                await fresh_db.commit()

            done_chunk = StreamChunk(
                type="done",
                conversation_id=str(conversation_id),
            )
            yield f"data: {done_chunk.model_dump_json()}\n\n"

        except Exception as e:
            from app.core.exceptions import LLMRateLimitedError

            logger.error(
                f"Chat stream failed: conversation_id={conversation_id}, error={e}"
            )
            error_chunk = StreamChunk(
                type="error",
                # A provider rate limit gets its own "wait and retry" message.
                error=e.message if isinstance(e, LLMRateLimitedError)
                else "An internal error occurred while generating the response.",
            )
            yield f"data: {error_chunk.model_dump_json()}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/conversations", response_model=list[ConversationRead])
async def list_conversations(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    svc = ConversationService(db)
    return await svc.list_for_user(current_user.id, page=page, page_size=page_size)


@router.get("/conversations/{conversation_id}", response_model=ConversationWithMessages)
async def get_conversation(
    conversation_id: uuid.UUID,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    svc = ConversationService(db)
    conversation = await svc.get_with_messages(conversation_id, current_user.id)
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    # Stored answers that drew on a judgment this user can no longer read (or
    # that was deleted) are shown as a notice. The response is a copy; the
    # stored messages are not changed.
    hidden = await hidden_message_ids(db, conversation.messages, current_user)
    result = ConversationWithMessages.model_validate(conversation)
    if hidden:
        result.messages = [
            m.model_copy(update={
                "content": HIDDEN_ANSWER_NOTICE, "citations": None,
                "analysis": None, "hidden": True,
            }) if m.id in hidden else m
            for m in result.messages
        ]
    return result


@router.patch("/conversations/{conversation_id}", response_model=ConversationRead)
async def update_conversation(
    conversation_id: uuid.UUID,
    payload: ConversationUpdate,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    svc = ConversationService(db)
    updated = await svc.update(conversation_id, current_user.id, payload)
    if not updated:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return updated


@router.delete(
    "/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def delete_conversation(
    conversation_id: uuid.UUID,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    svc = ConversationService(db)
    deleted = await svc.delete(conversation_id, current_user.id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Conversation not found")
