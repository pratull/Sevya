from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


UserRole = Literal["customer", "employee", "admin"]
GenderType = Literal["male", "female", "other", "prefer_not_to_say"]


class UserProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    mobile_number: str
    full_name: str | None = None
    email: str | None = None
    gender: str | None = None
    date_of_birth: date | None = None
    address_line: str | None = None
    city: str | None = None
    state: str | None = None
    pincode: str | None = None
    role: str
    is_active: bool
    is_verified: bool
    profile_completed: bool
    created_at: datetime
    updated_at: datetime


class UserProfileUpdateRequest(BaseModel):
    """Allowed fields for authenticated user self-profile updates."""

    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=1, max_length=150)
    email: EmailStr | None = None
    gender: GenderType | None = None
    date_of_birth: date | None = None
    address_line: str | None = Field(default=None, min_length=1, max_length=255)
    city: str | None = Field(default=None, min_length=1, max_length=100)
    state: str | None = Field(default=None, min_length=1, max_length=100)
    pincode: str | None = Field(default=None, pattern=r"^[1-9]\d{5}$")

    @field_validator("full_name", "address_line", "city", "state", mode="before")
    @classmethod
    def strip_text(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped
        return value

    @field_validator("date_of_birth")
    @classmethod
    def validate_date_of_birth(cls, value: date | None) -> date | None:
        if value is not None:
            if value >= date.today():
                raise ValueError("date_of_birth must be in the past")
            if value < date(1900, 1, 1):
                raise ValueError("date_of_birth must be on or after 1900-01-01")
        return value


class PaginatedUsersResponse(BaseModel):
    items: list[UserProfileResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class UserStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: bool
    reason: str | None = Field(default=None, max_length=255)
