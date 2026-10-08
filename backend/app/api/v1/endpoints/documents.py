from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.auth import get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.services.ai.document_processor import DocumentProcessor

router = APIRouter()

ALLOWED_TYPES = {
    "application/pdf",
    "text/plain",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


@router.post("/upload", status_code=status.HTTP_202_ACCEPTED)
async def upload_document(
    file: UploadFile = File(...),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if file.content_type not in ALLOWED_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type: {file.content_type}",
        )

    content = await file.read()
    if len(content) > settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds {settings.MAX_UPLOAD_SIZE_MB}MB limit",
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
