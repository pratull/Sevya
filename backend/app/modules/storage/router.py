from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_active_user
from app.infrastructure.storage.storage_schemas import (
    FileObjectResponse,
    PresignedDownloadResponse,
    StorageDocumentType,
    StorageEntityType,
)
from app.modules.auth.models import User
from app.modules.storage.service import StorageApplicationService


router = APIRouter()


@router.post("/upload", status_code=status.HTTP_201_CREATED, response_model=FileObjectResponse)
async def upload_file(
    entity_type: StorageEntityType = Form(...),
    entity_id: str = Form(..., min_length=1, max_length=36),
    document_type: StorageDocumentType = Form(...),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    return await StorageApplicationService(db).upload_file(
        actor=current_user,
        entity_type=entity_type,
        entity_id=entity_id,
        document_type=document_type,
        file=file,
    )


@router.get("/files/{file_id}", response_model=FileObjectResponse)
def get_file_metadata(
    file_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    return StorageApplicationService(db).get_file(current_user, file_id)


@router.get("/files/{file_id}/download")
def stream_file(
    file_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    content, content_type, filename = StorageApplicationService(db).download_file_bytes(
        current_user,
        file_id,
    )
    return Response(
        content=content,
        media_type=content_type,
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@router.post("/files/{file_id}/download-url", response_model=PresignedDownloadResponse)
def create_presigned_download_url(
    file_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    return StorageApplicationService(db).get_presigned_download_url(current_user, file_id)


@router.delete("/files/{file_id}")
def delete_file(
    file_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    return StorageApplicationService(db).delete_file(current_user, file_id)
