from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


ServiceCategory = Literal[
    "Hospital Assistance",
    "Appointment Assistance",
    "Diagnostic Support",
    "Home Nurse Service",
    "Travel Assistance",
    "Daily Assistance",
    "Other",
]

BookingUnit = Literal["visit", "day"]


class ServiceCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=150)
    slug: str = Field(min_length=1, max_length=160, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    short_description: str = Field(min_length=1, max_length=300)
    description: str = Field(min_length=1)
    category: ServiceCategory
    base_price: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    estimated_duration_minutes: int = Field(gt=0, le=1440)
    includes_driver: bool = False
    requires_live_tracking: bool = False
    min_booking_days: int = Field(default=1, ge=1, le=365)
    booking_unit: BookingUnit = "visit"
    is_active: bool = True
    is_bookable: bool = True
    terms_and_conditions: str | None = None

    @field_validator("name", "short_description", "description", "terms_and_conditions", mode="before")
    @classmethod
    def strip_text(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            return value.strip()
        return value


class ServiceUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=150)
    slug: str | None = Field(default=None, min_length=1, max_length=160, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    short_description: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, min_length=1)
    category: ServiceCategory | None = None
    base_price: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    estimated_duration_minutes: int | None = Field(default=None, gt=0, le=1440)
    includes_driver: bool | None = None
    requires_live_tracking: bool | None = None
    min_booking_days: int | None = Field(default=None, ge=1, le=365)
    booking_unit: BookingUnit | None = None
    terms_and_conditions: str | None = None

    @field_validator("name", "short_description", "description", "terms_and_conditions", mode="before")
    @classmethod
    def strip_text(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            return value.strip()
        return value


class ServiceStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_active: bool


class ServiceBookabilityUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_bookable: bool


class ServiceAdminResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    slug: str
    short_description: str
    description: str
    category: str
    base_price: Decimal
    estimated_duration_minutes: int
    includes_driver: bool = False
    requires_live_tracking: bool = False
    min_booking_days: int = 1
    booking_unit: str = "visit"
    is_active: bool
    is_bookable: bool
    terms_and_conditions: str | None = None
    created_at: datetime
    updated_at: datetime


class ServicePublicResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    slug: str
    short_description: str
    description: str
    category: str
    base_price: Decimal
    estimated_duration_minutes: int
    includes_driver: bool = False
    requires_live_tracking: bool = False
    min_booking_days: int = 1
    booking_unit: str = "visit"
    is_bookable: bool
    terms_and_conditions: str | None = None


class PaginatedServicesAdminResponse(BaseModel):
    items: list[ServiceAdminResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class PaginatedServicesPublicResponse(BaseModel):
    items: list[ServicePublicResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
