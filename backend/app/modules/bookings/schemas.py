from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


BookingStatus = Literal[
    "pending",
    "confirmed",
    "assigned",
    "accepted",
    "in_progress",
    "completed",
    "cancelled",
]

AssignmentResponseStatus = Literal["pending", "accepted", "rejected"]


class BookingCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service_id: str = Field(min_length=1, max_length=36)
    recipient_user_id: str | None = Field(default=None, min_length=1, max_length=36)
    scheduled_date: date
    booking_days: int = 1
    scheduled_end_date: date | None = None
    scheduled_start_time: time
    scheduled_end_time: time | None = None
    booking_days: int = Field(default=1, ge=1, le=365)
    address_line: str = Field(min_length=1, max_length=255)
    city: str = Field(min_length=1, max_length=100)
    state: str = Field(min_length=1, max_length=100)
    pincode: str = Field(pattern=r"^[1-9]\d{5}$")
    latitude: Decimal | None = Field(default=None, ge=-90, le=90)
    longitude: Decimal | None = Field(default=None, ge=-180, le=180)
    destination_name: str | None = Field(default=None, max_length=200)
    destination_address: str | None = Field(default=None, max_length=255)
    destination_city: str | None = Field(default=None, max_length=100)
    destination_state: str | None = Field(default=None, max_length=100)
    destination_pincode: str | None = Field(default=None, pattern=r"^[1-9]\d{5}$")
    destination_latitude: Decimal | None = Field(default=None, ge=-90, le=90)
    destination_longitude: Decimal | None = Field(default=None, ge=-180, le=180)
    location_accuracy_meters: float | None = Field(default=None, ge=0)
    location_source: Literal["gps", "map_click", "marker_drag", "address_search", "manual"] | None = None
    location_confirmed_at: datetime | None = None
    tracking_consent: bool = True
    service_details: dict[str, Any] | None = None
    customer_notes: str | None = Field(default=None, max_length=1000)

    @field_validator("address_line", "city", "state", "customer_notes", mode="before")
    @classmethod
    def strip_text(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            return value.strip()
        return value

    @model_validator(mode="after")
    def validate_schedule(self) -> "BookingCreateRequest":
        if self.scheduled_date < date.today():
            raise ValueError("scheduled_date cannot be in the past")
        if self.scheduled_end_time is not None and self.scheduled_end_time <= self.scheduled_start_time:
            raise ValueError("scheduled_end_time must be after scheduled_start_time")
        return self


class BookingCancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cancellation_reason: str = Field(min_length=3, max_length=500)

    @field_validator("cancellation_reason", mode="before")
    @classmethod
    def strip_reason(cls, value: str) -> str:
        return value.strip() if isinstance(value, str) else value


class BookingRateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: int = Field(ge=1, le=5)
    feedback: str | None = Field(default=None, max_length=500)

    @field_validator("feedback", mode="before")
    @classmethod
    def strip_feedback(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value


class AssignedPartnerSummary(BaseModel):
    employee_code: str
    full_name: str | None = None
    designation: str
    verification_status: str


class BookingStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: BookingStatus
    cancellation_reason: str | None = Field(default=None, max_length=500)


class BookingAssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: str = Field(min_length=1, max_length=36)
    assignment_notes: str | None = Field(default=None, max_length=500)


class EmployeeAssignmentResponseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_response_status: Literal["accepted", "rejected"]
    assignment_notes: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_rejection_reason(self) -> "EmployeeAssignmentResponseRequest":
        notes = (self.assignment_notes or "").strip()
        if self.employee_response_status == "rejected" and not notes:
            raise ValueError("assignment_notes is required when rejecting an assignment")
        self.assignment_notes = notes or None
        return self


class EmployeeBookingStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["in_progress", "completed"]


class BookingCustomerSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    mobile_number: str
    full_name: str | None = None


class BookingEmployeeSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    employee_code: str
    designation: str


class BookingAssignmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    booking_id: str
    employee_id: str
    assigned_by: str
    assigned_at: datetime
    employee_response_status: str
    employee_response_at: datetime | None = None
    assignment_notes: str | None = None
    employee: BookingEmployeeSummary | None = None


class BookingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    booking_reference: str
    customer_id: str
    recipient_user_id: str | None = None
    service_id: str
    service_name_snapshot: str
    service_price_snapshot: Decimal
    scheduled_date: date
    booking_days: int = 1
    scheduled_end_date: date | None = None
    scheduled_start_time: time
    scheduled_end_time: time | None = None
    booking_days: int = Field(default=1, ge=1, le=365)
    address_line: str
    city: str
    state: str
    pincode: str
    latitude: Decimal | None = None
    longitude: Decimal | None = None
    destination_name: str | None = None
    destination_address: str | None = None
    destination_city: str | None = None
    destination_state: str | None = None
    destination_pincode: str | None = None
    destination_latitude: Decimal | None = None
    destination_longitude: Decimal | None = None
    organization_id: str | None = None
    location_accuracy_meters: float | None = None
    location_source: str | None = None
    location_confirmed_at: datetime | None = None
    tracking_consent: bool = True
    service_details: dict[str, Any] | None = None
    customer_notes: str | None = None
    status: str
    cancellation_reason: str | None = None
    cancelled_by: str | None = None
    customer_rating: int | None = None
    customer_feedback: str | None = None
    rated_at: datetime | None = None
    assigned_partner: AssignedPartnerSummary | None = None
    created_at: datetime
    updated_at: datetime


class BookingAdminDetailResponse(BookingResponse):
    customer: BookingCustomerSummary | None = None
    assignments: list[BookingAssignmentResponse] = []


class PaginatedBookingsResponse(BaseModel):
    items: list[BookingResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class PaginatedBookingsAdminResponse(BaseModel):
    items: list[BookingAdminDetailResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
