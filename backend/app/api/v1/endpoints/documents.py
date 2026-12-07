from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, status, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.middleware.rate_limit import upload_limit
from app.api.v1.endpoints.auth import get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.services.ai.document_processor import DocumentProcessor

router = APIRouter()

PDF = "application/pdf"
TXT = "text/plain"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
# Legacy binary .doc is not accepted: python-docx cannot read it, so such
# uploads always failed after processing had started.
ALLOWED_TYPES = {PDF, TXT, DOCX}


def content_matches_type(content: bytes, content_type: str) -> bool:
    """The declared type is only a client-supplied header; check the bytes."""
    if content_type == PDF:
        # PDF readers (Acrobat, pypdf) accept the "%PDF-" header anywhere in
        # the first 1024 bytes; some court copies carry a few junk bytes before
        # it (e.g. Prakash Singh v. Union of India starts with 4 junk bytes, then %PDF-1.2).
        return b"%PDF-" in content[:1024]
    if content_type == DOCX:
        return content.startswith(b"PK\x03\x04")  # a .docx is a ZIP container
    if content_type == TXT:
        # Binary data disguised as text contains NUL bytes; real text does
        # not. Encodings other than UTF-8 (e.g. Windows-1252 court copies)
        # stay accepted — the extractor decodes leniently, as before.
        return b"\x00" not in content[:8192]
    return False


@router.post("/upload", status_code=status.HTTP_202_ACCEPTED)
@upload_limit()
async def upload_document(
    file: UploadFile = File(...),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    if file.content_type not in ALLOWED_TYPES:
        raise HTTPException(
            status_code=400,
            detail="Unsupported file type. Upload a PDF, DOCX or plain-text (.txt) judgment.",
        )

    # Read at most one byte past the limit instead of the whole body.
    limit = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds {settings.MAX_UPLOAD_SIZE_MB}MB limit",
        )
    if not content.strip():
        raise HTTPException(status_code=400, detail="The file is empty.")
    if not content_matches_type(content, file.content_type):
        raise HTTPException(
            status_code=400,
            detail="The file's contents do not match its type, or the file is damaged.",
        )

    in_flight = DocumentProcessor.in_flight_task_for(content, str(current_user.id))
    if in_flight is not None:
        raise HTTPException(
            status_code=409,
            detail="This file is already being processed. Wait for that upload to finish.",
        )

    processor = DocumentProcessor()
    task_id = await processor.process_upload(
        content=content,
        filename=file.filename or "document",
        content_type=file.content_type,
        user_id=str(current_user.id),
    )

    return {"task_id": task_id, "message": "Document processing started"}


@router.get("/upload/estimate")
async def estimate_upload(
    size_bytes: int = Query(..., ge=1, le=settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024),
    filename: str = Query(..., min_length=1, max_length=255),
    current_user=Depends(get_current_user),
):
    """Rough processing-time estimate before upload, from the file's size and
    type only (low confidence — refined once processing reveals the real
    text length and chunk count)."""
    return DocumentProcessor.initial_estimate(size_bytes, filename)


@router.get("/upload/status/{task_id}")
async def get_upload_status(
    task_id: str,
    current_user=Depends(get_current_user),
):
    processor = DocumentProcessor()
    status = await processor.get_task_status(task_id, str(current_user.id))
    if status is None:
        raise HTTPException(status_code=404, detail="Upload task not found")
    return status
