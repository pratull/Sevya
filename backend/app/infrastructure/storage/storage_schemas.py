from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


StorageEntityType = Literal["employee_application", "employee", "booking", "customer"]
StorageDocumentType = Literal[
    "identity_proof",
    "address_proof",
    "profile_photo",
    "resume",
    "application_attachment",
    "booking_attachment",
    "aadhaar",
    "pan",
    "photograph",
    "other",
]
UploadStatus = Literal["pending", "uploaded", "failed", "deleted"]
FileVerificationStatus = Literal["pending", "approved", "rejected"]


class FileObjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    owner_user_id: str | None = None
    entity_type: str
    entity_id: str
    document_type: str
    original_filename: str
    content_type: str
    file_size: int
    checksum: str
    upload_status: str
    verification_status: str
    admin_remarks: str | None = None
    uploaded_at: datetime
    updated_at: datetime


class PresignedDownloadResponse(BaseModel):
    file_id: str
    download_url: str
    expires_in: int
