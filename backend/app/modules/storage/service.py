from datetime import datetime, timezone

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.infrastructure.storage.exceptions import (
    InvalidFileError,
    StorageObjectNotFoundError,
    StorageUnavailableError,
)
from app.infrastructure.storage.storage_schemas import (
    StorageDocumentType,
    StorageEntityType,
)
from app.infrastructure.storage.storage_service import (
    StorageService,
    build_object_key,
    get_storage_service,
    validate_upload_file,
)
from app.modules.audit.service import record_audit_log
from app.modules.auth.models import User
from app.modules.storage.models import FileObject
from app.modules.storage.repository import FileObjectRepository


class StorageApplicationService:
    def __init__(self, db: Session, storage: StorageService | None = None):
        self.db = db
        self.repository = FileObjectRepository(db)
        self.storage = storage or get_storage_service()

    def _authorize_entity_upload(
        self,
        actor: User,
        entity_type: StorageEntityType,
        entity_id: str,
    ) -> None:
        if actor.role == "admin":
            return

        if entity_type == "customer":
            if actor.role != "customer" or actor.id != entity_id:
                raise HTTPException(status_code=403, detail="Insufficient permissions for customer file")
            return

        if entity_type == "booking":
            booking = self.repository.get_booking(entity_id)
            if not booking:
                raise HTTPException(status_code=404, detail="Booking not found")
            if booking.customer_id != actor.id:
                raise HTTPException(status_code=403, detail="Insufficient permissions for booking file")
            return

        if entity_type == "employee":
            emp = self.repository.get_employee(entity_id)
            if not emp:
                raise HTTPException(status_code=404, detail="Employee not found")
            if actor.role != "employee" or emp.user_id != actor.id:
                raise HTTPException(status_code=403, detail="Insufficient permissions for employee file")
            return

        raise HTTPException(status_code=403, detail="Insufficient permissions to upload to this entity")

    def _authorize_file_access(self, actor: User, file_obj: FileObject) -> None:
        if actor.role == "admin":
            return
        if file_obj.owner_user_id == actor.id:
            return
        if file_obj.entity_type == "employee":
            emp = self.repository.get_employee(file_obj.entity_id)
            if emp and emp.user_id == actor.id:
                return
        if file_obj.entity_type == "booking":
            booking = self.repository.get_booking(file_obj.entity_id)
            if booking and booking.customer_id == actor.id:
                return
        raise HTTPException(status_code=403, detail="You do not have permission to access this file")

    async def store_validated_object(
        self,
        owner_user_id: str | None,
        entity_type: StorageEntityType,
        entity_id: str,
        document_type: StorageDocumentType,
        file: UploadFile,
    ) -> FileObject:
        try:
            validated = await validate_upload_file(file)
        except InvalidFileError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

        object_key, stored_filename = build_object_key(
            entity_type=entity_type,
            entity_id=entity_id,
            document_type=document_type,
            extension=validated.extension,
        )

        try:
            bucket = self.storage.upload_bytes(
                object_key=object_key,
                content=validated.content,
                content_type=validated.content_type,
            )
        except StorageUnavailableError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc

        try:
            file_obj = self.repository.create(
                owner_user_id=owner_user_id,
                entity_type=entity_type,
                entity_id=entity_id,
                document_type=document_type,
                bucket_name=bucket,
                object_key=object_key,
                original_filename=validated.original_filename,
                stored_filename=stored_filename,
                content_type=validated.content_type,
                file_size=validated.file_size,
                checksum=validated.checksum,
                upload_status="uploaded",
                verification_status="pending",
            )
            return file_obj
        except Exception:
            self.repository.rollback()
            try:
                self.storage.delete_object(object_key, bucket)
            except Exception:
                pass
            raise

    async def upload_file(
        self,
        actor: User,
        entity_type: StorageEntityType,
        entity_id: str,
        document_type: StorageDocumentType,
        file: UploadFile,
    ) -> FileObject:
        self._authorize_entity_upload(actor, entity_type, entity_id)
        file_obj = await self.store_validated_object(
            owner_user_id=actor.id,
            entity_type=entity_type,
            entity_id=entity_id,
            document_type=document_type,
            file=file,
        )
        self.repository.commit()
        self.repository.refresh(file_obj)
        return file_obj

    def get_file(self, actor: User, file_id: str) -> FileObject:
        file_obj = self.repository.get_by_id(file_id)
        if not file_obj or file_obj.upload_status == "deleted":
            raise HTTPException(status_code=404, detail="File not found")
        self._authorize_file_access(actor, file_obj)
        return file_obj

    def get_presigned_download_url(self, actor: User, file_id: str) -> dict:
        file_obj = self.get_file(actor, file_id)
        try:
            url = self.storage.generate_presigned_download_url(
                object_key=file_obj.object_key,
                bucket_name=file_obj.bucket_name,
            )
        except StorageObjectNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except StorageUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        return {
            "file_id": file_obj.id,
            "download_url": url,
            "expires_in": settings.MINIO_PRESIGNED_URL_EXPIRY,
        }

    def download_file_bytes(self, actor: User, file_id: str) -> tuple[bytes, str, str]:
        file_obj = self.get_file(actor, file_id)
        try:
            content, content_type = self.storage.download_bytes(
                object_key=file_obj.object_key,
                bucket_name=file_obj.bucket_name,
            )
            return content, content_type, file_obj.original_filename
        except StorageObjectNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except StorageUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    def delete_file(self, actor: User, file_id: str) -> dict:
        file_obj = self.get_file(actor, file_id)
        try:
            self.storage.delete_object(file_obj.object_key, file_obj.bucket_name)
        except StorageUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        file_obj.upload_status = "deleted"
        file_obj.updated_at = datetime.now(timezone.utc)
        record_audit_log(
            self.db,
            actor_user_id=actor.id,
            action="storage_file_deleted",
            entity_type="file_object",
            entity_id=file_obj.id,
        )
        self.repository.commit()
        return {"message": "File deleted successfully"}
