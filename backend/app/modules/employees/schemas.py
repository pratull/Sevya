from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.modules.auth.schemas import normalize_mobile_number


EmploymentType = Literal["full_time", "part_time", "contract"]
VerificationStatus = Literal["pending", "approved", "rejected"]
DocumentType = Literal["aadhaar", "pan", "address_proof", "photograph", "other"]


class EmployeeUserSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    mobile_number: str
    full_name: str | None = None
    email: str | None = None
    role: str
    is_active: bool
    is_verified: bool


class EmployeeCreateRequest(BaseModel):
    """Admin onboarding payload for creating an employee account and profile."""

    model_config = ConfigDict(extra="forbid")

    mobile_number: str = Field(
        min_length=10,
        max_length=15,
        pattern=r"^\+?[1-9]\d{9,14}$",
    )
    full_name: str = Field(min_length=1, max_length=150)
    email: EmailStr | None = None

    @field_validator("mobile_number", mode="before")
    @classmethod
    def normalize_mobile(cls, value: str) -> str:
        return normalize_mobile_number(value)
    designation: str = Field(min_length=1, max_length=100)
    date_of_joining: date
    employment_type: EmploymentType
    emergency_contact_name: str | None = Field(default=None, min_length=1, max_length=150)
    emergency_contact_number: str | None = Field(
        default=None,
        min_length=10,
        max_length=15,
        pattern=r"^\+?[1-9]\d{9,14}$",
    )
    address: str | None = Field(default=None, min_length=1, max_length=255)
    city: str | None = Field(default=None, min_length=1, max_length=100)
    state: str | None = Field(default=None, min_length=1, max_length=100)
    pincode: str | None = Field(default=None, pattern=r"^[1-9]\d{5}$")

    @field_validator(
        "full_name",
        "designation",
        "emergency_contact_name",
        "address",
        "city",
        "state",
        mode="before",
    )
    @classmethod
    def strip_text(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            return value.strip()
        return value


class EmployeeAdminUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    designation: str | None = Field(default=None, min_length=1, max_length=100)
    date_of_joining: date | None = None
    employment_type: EmploymentType | None = None
    emergency_contact_name: str | None = Field(default=None, min_length=1, max_length=150)
    emergency_contact_number: str | None = Field(
        default=None,
        min_length=10,
        max_length=15,
        pattern=r"^\+?[1-9]\d{9,14}$",
    )
    address: str | None = Field(default=None, min_length=1, max_length=255)
    city: str | None = Field(default=None, min_length=1, max_length=100)
    state: str | None = Field(default=None, min_length=1, max_length=100)
    pincode: str | None = Field(default=None, pattern=r"^[1-9]\d{5}$")
    is_available: bool | None = None

    @field_validator(
        "designation",
        "emergency_contact_name",
        "address",
        "city",
        "state",
        mode="before",
    )
    @classmethod
    def strip_text(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            return value.strip()
        return value


class EmployeeSelfUpdateRequest(BaseModel):
    """Permitted personal and availability fields for employee self-service updates."""

    model_config = ConfigDict(extra="forbid")

    emergency_contact_name: str | None = Field(default=None, min_length=1, max_length=150)
    emergency_contact_number: str | None = Field(
        default=None,
        min_length=10,
        max_length=15,
        pattern=r"^\+?[1-9]\d{9,14}$",
    )
    address: str | None = Field(default=None, min_length=1, max_length=255)
    city: str | None = Field(default=None, min_length=1, max_length=100)
    state: str | None = Field(default=None, min_length=1, max_length=100)
    pincode: str | None = Field(default=None, pattern=r"^[1-9]\d{5}$")
    is_available: bool | None = None

    @field_validator(
        "emergency_contact_name",
        "address",
        "city",
        "state",
        mode="before",
    )
    @classmethod
    def strip_text(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            return value.strip()
        return value


class EmployeeVerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verification_status: Literal["approved", "rejected"]
    verification_remarks: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_rejection_remarks(self) -> "EmployeeVerificationRequest":
        remarks = (self.verification_remarks or "").strip()
        if self.verification_status == "rejected" and not remarks:
            raise ValueError("verification_remarks is required when rejecting verification")
        self.verification_remarks = remarks or None
        return self


class EmployeeStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: bool
    reason: str | None = Field(default=None, max_length=255)


class EmployeeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    organization_id: str | None = None
    employee_code: str
    designation: str
    date_of_joining: date
    employment_type: str
    department: str | None = None
    experience: str | None = None
    skills: str | None = None
    languages: str | None = None
    compensation_notes: str | None = None
    account_status: str = "active"
    emergency_contact_name: str | None = None
    emergency_contact_number: str | None = None
    address: str | None = None
    city: str | None = None
    state: str | None = None
    pincode: str | None = None
    verification_status: str
    verification_remarks: str | None = None
    is_available: bool
    created_at: datetime
    updated_at: datetime
    user: EmployeeUserSummary


class PaginatedEmployeesResponse(BaseModel):
    items: list[EmployeeResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class EmployeeDocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    employee_id: str
    file_object_id: str | None = None
    document_type: str
    verification_status: str
    admin_remarks: str | None = None
    uploaded_at: datetime
    reviewed_at: datetime | None = None


class EmployeeAvailabilityUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_available: bool


class EmployeeDocumentReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verification_status: Literal["approved", "rejected"]
    admin_remarks: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_remarks(self) -> "EmployeeDocumentReviewRequest":
        remarks = (self.admin_remarks or "").strip()
        if self.verification_status == "rejected" and not remarks:
            raise ValueError("admin_remarks is required when rejecting a document")
        self.admin_remarks = remarks or None
        return self
