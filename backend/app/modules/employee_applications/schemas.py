from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.modules.auth.schemas import normalize_mobile_number


ApplicationStatus = Literal[
    "submitted",
    "under_review",
    "shortlisted",
    "interview_scheduled",
    "interview_passed",
    "rejected",
    "approved",
    "onboarding_pending",
    "onboarded",
]

EmploymentType = Literal["full_time", "part_time", "contract"]
AppDocumentType = Literal["identity_proof", "address_proof", "photograph", "resume", "other"]


class EmployeeApplicationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=1, max_length=150)
    mobile_number: str = Field(min_length=10, max_length=15, pattern=r"^\+?[1-9]\d{9,14}$")

    @field_validator("mobile_number", mode="before")
    @classmethod
    def normalize_mobile(cls, value: str) -> str:
        return normalize_mobile_number(value)
    email: EmailStr | None = None
    date_of_birth: date
    gender: Literal["male", "female", "other", "prefer_not_to_say"] | None = None
    address: str = Field(min_length=1, max_length=255)
    city: str = Field(min_length=1, max_length=100)
    state: str = Field(min_length=1, max_length=100)
    pincode: str = Field(pattern=r"^[1-9]\d{5}$")
    preferred_designation: str = Field(min_length=1, max_length=100)
    employment_type: EmploymentType
    experience: str | None = Field(default=None, max_length=100)
    languages: str | None = Field(default=None, max_length=200)
    introduction: str | None = Field(default=None, max_length=1000)
    emergency_contact_name: str = Field(min_length=1, max_length=150)
    emergency_contact_number: str = Field(min_length=10, max_length=15, pattern=r"^\+?[1-9]\d{9,14}$")
    consent_given: bool

    @field_validator("date_of_birth")
    @classmethod
    def validate_dob(cls, value: date) -> date:
        if value >= date.today():
            raise ValueError("date_of_birth must be in the past")
        return value

    @field_validator("consent_given")
    @classmethod
    def validate_consent(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Applicant consent is required")
        return value


class EmployeeApplicationStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal[
        "under_review",
        "shortlisted",
        "interview_scheduled",
        "interview_passed",
        "rejected",
        "approved",
        "onboarding_pending",
    ]
    admin_remarks: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_rejection_reason(self) -> "EmployeeApplicationStatusUpdateRequest":
        remarks = (self.admin_remarks or "").strip()
        if self.status == "rejected" and not remarks:
            raise ValueError("admin_remarks is required when rejecting an application")
        self.admin_remarks = remarks or None
        return self


class EmployeeApplicationInterviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["schedule", "pass", "fail"]
    interview_scheduled_at: datetime | None = None
    interview_score: int | None = Field(default=None, ge=1, le=10)
    interview_notes: str = Field(min_length=3, max_length=1000)

    @model_validator(mode="after")
    def validate_interview_fields(self) -> "EmployeeApplicationInterviewRequest":
        self.interview_notes = self.interview_notes.strip()
        if self.action == "schedule" and self.interview_scheduled_at is None:
            raise ValueError("interview_scheduled_at is required when scheduling an interview")
        if self.action == "pass":
            if self.interview_score is None:
                raise ValueError("interview_score (1-10) is required when passing an interview")
            if self.interview_score < 7:
                raise ValueError("Strict interview pass requires interview_score >= 7 out of 10")
        return self


class EmployeeApplicationOnboardRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date_of_joining: date | None = None
    designation: str | None = Field(default=None, min_length=1, max_length=100)


class ApplicationDocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    application_id: str
    file_object_id: str | None = None
    document_type: str
    original_filename: str
    verification_status: str
    admin_remarks: str | None = None
    uploaded_at: datetime
    reviewed_at: datetime | None = None


class EmployeeApplicationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    application_reference: str
    full_name: str
    mobile_number: str
    email: str | None = None
    date_of_birth: date
    gender: str | None = None
    address: str
    city: str
    state: str
    pincode: str
    preferred_designation: str
    employment_type: str
    experience: str | None = None
    languages: str | None = None
    introduction: str | None = None
    emergency_contact_name: str
    emergency_contact_number: str
    consent_given: bool
    status: str
    interview_scheduled_at: datetime | None = None
    interview_status: str = "pending"
    interview_score: int | None = None
    interview_notes: str | None = None
    interviewed_by: str | None = None
    admin_remarks: str | None = None
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    onboarded_employee_id: str | None = None
    created_at: datetime
    updated_at: datetime
    documents: list[ApplicationDocumentResponse] = []


class PaginatedApplicationsResponse(BaseModel):
    items: list[EmployeeApplicationResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
