import hashlib
import io
import uuid
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from fastapi import UploadFile
from minio.error import S3Error

from app.core.config import settings
from app.infrastructure.storage.exceptions import (
    InvalidFileError,
    StorageObjectNotFoundError,
    StorageUnavailableError,
)
from app.infrastructure.storage.minio_client import MinioClientManager, get_minio_manager


MAGIC_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    "application/pdf": (b"%PDF-",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
}

EXT_TO_MIME: dict[str, str] = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}

ENTITY_PREFIX_MAP: dict[str, str] = {
    "employee_application": "employee-applications",
    "employee": "employees",
    "booking": "bookings",
    "customer": "customers",
}


@dataclass
class ValidatedFile:
    original_filename: str
    extension: str
    content_type: str
    content: bytes
    file_size: int
    checksum: str


def sanitize_filename(filename: str | None) -> str:
    base = Path(filename or "upload").name
    cleaned = "".join(ch if ch.isalnum() or ch in {".", "-", "_"} else "_" for ch in base)
    return cleaned[:255] or "upload"


def _matches_magic_bytes(content: bytes, expected_mime: str) -> bool:
    if expected_mime == "image/webp":
        return len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP"
    sigs = MAGIC_SIGNATURES.get(expected_mime, ())
    return any(content.startswith(sig) for sig in sigs)


async def validate_upload_file(file: UploadFile) -> ValidatedFile:
    safe_name = sanitize_filename(file.filename)
    ext = Path(safe_name).suffix.lower()

    if ext not in settings.ALLOWED_DOCUMENT_EXTENSIONS:
        raise InvalidFileError("Unsupported file extension", status_code=400)

    expected_mime = EXT_TO_MIME.get(ext)
    if (
        not expected_mime
        or file.content_type not in settings.ALLOWED_DOCUMENT_CONTENT_TYPES
        or file.content_type != expected_mime
    ):
        raise InvalidFileError("Unsupported or mismatched file content type", status_code=400)

    content = await file.read()
    if not content:
        raise InvalidFileError("Uploaded file is empty", status_code=400)

    if len(content) > settings.MAX_DOCUMENT_SIZE_BYTES:
        raise InvalidFileError("File exceeds maximum allowed size", status_code=413)

    if not _matches_magic_bytes(content, expected_mime):
        raise InvalidFileError("File signature does not match declared file type", status_code=400)

    checksum = hashlib.sha256(content).hexdigest()
    return ValidatedFile(
        original_filename=safe_name,
        extension=ext,
        content_type=expected_mime,
        content=content,
        file_size=len(content),
        checksum=checksum,
    )


def build_object_key(entity_type: str, entity_id: str, document_type: str, extension: str) -> tuple[str, str]:
    prefix = ENTITY_PREFIX_MAP.get(entity_type, "misc")
    stored_filename = f"{uuid.uuid4()}{extension}"
    object_key = f"{prefix}/{entity_id}/{document_type}/{stored_filename}"
    return object_key, stored_filename


class StorageService:
    """Encapsulates all MinIO object operations independent of business/HTTP layers."""

    def __init__(self, manager: MinioClientManager | None = None) -> None:
        self.manager = manager or get_minio_manager()

    def upload_bytes(
        self,
        object_key: str,
        content: bytes,
        content_type: str,
        bucket_name: str | None = None,
    ) -> str:
        bucket = self.manager.ensure_bucket_exists(bucket_name)
        client = self.manager.get_client()
        try:
            client.put_object(
                bucket_name=bucket,
                object_name=object_key,
                data=io.BytesIO(content),
                length=len(content),
                content_type=content_type,
            )
            return bucket
        except (S3Error, Exception) as exc:
            raise StorageUnavailableError(f"Failed to upload object to MinIO: {exc}") from exc

    def download_bytes(self, object_key: str, bucket_name: str | None = None) -> tuple[bytes, str]:
        bucket = bucket_name or settings.MINIO_BUCKET
        client = self.manager.get_client()
        response = None
        try:
            stat = client.stat_object(bucket, object_key)
            response = client.get_object(bucket, object_key)
            data = response.read()
            return data, (stat.content_type or "application/octet-stream")
        except S3Error as exc:
            if exc.code in {"NoSuchKey", "NoSuchBucket"}:
                raise StorageObjectNotFoundError("Requested object not found in storage") from exc
            raise StorageUnavailableError(f"Storage download failed: {exc}") from exc
        except Exception as exc:
            raise StorageUnavailableError(f"Storage download failed: {exc}") from exc
        finally:
            if response is not None:
                response.close()
                response.release_conn()

    def delete_object(self, object_key: str, bucket_name: str | None = None) -> None:
        bucket = bucket_name or settings.MINIO_BUCKET
        client = self.manager.get_client()
        try:
            client.remove_object(bucket, object_key)
        except (S3Error, Exception) as exc:
            raise StorageUnavailableError(f"Failed to delete object: {exc}") from exc

    def object_exists(self, object_key: str, bucket_name: str | None = None) -> bool:
        bucket = bucket_name or settings.MINIO_BUCKET
        client = self.manager.get_client()
        try:
            client.stat_object(bucket, object_key)
            return True
        except S3Error as exc:
            if exc.code in {"NoSuchKey", "NoSuchBucket"}:
                return False
            raise StorageUnavailableError(f"Storage stat failed: {exc}") from exc
        except Exception as exc:
            raise StorageUnavailableError(f"Storage stat failed: {exc}") from exc

    def generate_presigned_download_url(
        self,
        object_key: str,
        expires_seconds: int | None = None,
        bucket_name: str | None = None,
    ) -> str:
        bucket = bucket_name or settings.MINIO_BUCKET
        if not self.object_exists(object_key, bucket):
            raise StorageObjectNotFoundError("Requested object not found in storage")
        expiry = expires_seconds or settings.MINIO_PRESIGNED_URL_EXPIRY
        client = self.manager.get_presign_client()
        try:
            return client.presigned_get_object(
                bucket_name=bucket,
                object_name=object_key,
                expires=timedelta(seconds=expiry),
            )
        except (S3Error, Exception) as exc:
            raise StorageUnavailableError(f"Failed to generate presigned URL: {exc}") from exc


def get_storage_service() -> StorageService:
    return StorageService()
