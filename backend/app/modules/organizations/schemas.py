from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.modules.auth.schemas import normalize_mobile_number


OrganizationStatus = Literal["submitted", "under_review", "approved", "suspended", "rejected"]
LedgerStatus = Literal["pending", "approved", "payable", "processing", "paid", "on_hold", "reversed"]


class OrganizationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=150)
    organization_type: str = Field(default="care_agency", min_length=2, max_length=60)
    license_number: str | None = Field(default=None, max_length=100)
    registration_number: str | None = Field(default=None, max_length=100)
    tax_id: str | None = Field(default=None, max_length=50)
    contact_person: str = Field(min_length=2, max_length=150)
    contact_mobile: str = Field(min_length=10, max_length=15, pattern=r"^\+?[1-9]\d{9,14}$")
    contact_email: EmailStr | None = None
    address: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    pincode: str | None = Field(default=None, pattern=r"^[1-9]\d{5}$")
    description: str | None = Field(default=None, max_length=1000)
    service_categories: list[str] | None = None

    @field_validator("contact_mobile", mode="before")
    @classmethod
    def normalize_mobile(cls, value: str) -> str:
        return normalize_mobile_number(value)


class OrganizationApplyRequest(OrganizationCreateRequest):
    terms_accepted: bool

    @field_validator("terms_accepted")
    @classmethod
    def must_accept_terms(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Terms and agreement acceptance is required")
        return value


class OrganizationProfileUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=150)
    organization_type: str | None = Field(default=None, min_length=2, max_length=60)
    contact_person: str | None = Field(default=None, min_length=2, max_length=150)
    contact_email: EmailStr | None = None
    address: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    pincode: str | None = Field(default=None, pattern=r"^[1-9]\d{5}$")
    description: str | None = Field(default=None, max_length=1000)


class OrganizationStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: OrganizationStatus
    is_active: bool | None = None
    admin_remarks: str | None = Field(default=None, max_length=500)


class OrganizationFinancialConfigRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    commission_rate_percent: Decimal = Field(ge=0, le=50)
    employee_share_percent: Decimal = Field(ge=10, le=100)

    @model_validator(mode="after")
    def validate_split(self) -> "OrganizationFinancialConfigRequest":
        if self.commission_rate_percent + self.employee_share_percent > Decimal("100.00"):
            raise ValueError("commission_rate_percent + employee_share_percent cannot exceed 100%")
        return self


class OrganizationEmployeeCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mobile_number: str = Field(min_length=10, max_length=15, pattern=r"^\+?[1-9]\d{9,14}$")
    full_name: str = Field(min_length=1, max_length=150)
    email: EmailStr | None = None
    designation: str = Field(min_length=1, max_length=100)
    date_of_joining: date
    employment_type: Literal["full_time", "part_time", "contract"]
    department: str | None = Field(default=None, max_length=100)
    experience: str | None = Field(default=None, max_length=100)
    skills: str | None = Field(default=None, max_length=300)
    languages: str | None = Field(default=None, max_length=200)
    compensation_notes: str | None = Field(default=None, max_length=255)
    emergency_contact_name: str | None = Field(default=None, max_length=150)
    emergency_contact_number: str | None = Field(default=None, pattern=r"^\+?[1-9]\d{9,14}$")
    address: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    pincode: str | None = Field(default=None, pattern=r"^[1-9]\d{5}$")

    @field_validator("mobile_number", "emergency_contact_number", mode="before")
    @classmethod
    def normalize_mobile(cls, value: str | None) -> str | None:
        return normalize_mobile_number(value) if value else value


class OrganizationEmployeeUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=1, max_length=150)
    email: EmailStr | None = None
    designation: str | None = Field(default=None, min_length=1, max_length=100)
    employment_type: Literal["full_time", "part_time", "contract"] | None = None
    department: str | None = Field(default=None, max_length=100)
    experience: str | None = Field(default=None, max_length=100)
    skills: str | None = Field(default=None, max_length=300)
    languages: str | None = Field(default=None, max_length=200)
    compensation_notes: str | None = Field(default=None, max_length=255)
    emergency_contact_name: str | None = Field(default=None, max_length=150)
    emergency_contact_number: str | None = Field(default=None, pattern=r"^\+?[1-9]\d{9,14}$")
    address: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    pincode: str | None = Field(default=None, pattern=r"^[1-9]\d{5}$")
    is_available: bool | None = None


class OrganizationEmployeeStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_status: Literal["active", "inactive", "suspended", "terminated"]
    is_available: bool | None = None
    reason: str | None = Field(default=None, max_length=255)


class OrganizationBookingAssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: str = Field(min_length=1, max_length=36)
    assignment_notes: str | None = Field(default=None, max_length=500)


class SettlementRequestPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entry_ids: list[str] | None = None
    notes: str | None = Field(default=None, max_length=500)


class AdminLedgerStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: LedgerStatus
    settlement_reference: str | None = Field(default=None, max_length=60)
    adjustment_amount: Decimal | None = None
    notes: str | None = Field(default=None, max_length=500)


class FinancialLedgerEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    organization_id: str
    employee_id: str
    booking_id: str
    booking_reference: str
    entry_type: str
    gross_amount: Decimal
    discount_amount: Decimal
    adjustment_amount: Decimal
    platform_commission_amount: Decimal
    organization_share_amount: Decimal
    employee_payable_amount: Decimal
    status: str
    settlement_reference: str | None = None
    settled_at: datetime | None = None
    notes: str | None = None
    created_at: datetime


class OrganizationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    organization_code: str
    name: str
    organization_type: str = "care_agency"
    license_number: str | None = None
    registration_number: str | None = None
    tax_id: str | None = None
    contact_person: str
    contact_mobile: str
    contact_email: str | None = None
    address: str | None = None
    city: str | None = None
    state: str | None = None
    pincode: str | None = None
    description: str | None = None
    logo_object_key: str | None = None
    terms_accepted: bool = True
    commission_rate_percent: Decimal = Decimal("15.00")
    employee_share_percent: Decimal = Decimal("70.00")
    service_categories: list[str] | None = None
    status: str
    admin_remarks: str | None = None
    is_active: bool
    owner_user_id: str
    approved_by: str | None = None
    approved_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class PaginatedOrganizationsResponse(BaseModel):
    items: list[OrganizationResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
