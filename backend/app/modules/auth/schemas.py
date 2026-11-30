from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, field_validator


def normalize_mobile_number(value: str) -> str:
    if not isinstance(value, str):
        return value
    cleaned = value.strip().replace(" ", "").replace("-", "")
    if len(cleaned) == 10 and cleaned.isdigit():
        return f"+91{cleaned}"
    return cleaned


class SendOTPRequest(BaseModel):
    mobile_number: str = Field(
        min_length=10,
        max_length=15,
        pattern=r"^\+?[1-9]\d{9,14}$",
    )

    @field_validator("mobile_number", mode="before")
    @classmethod
    def normalize_mobile(cls, value: str) -> str:
        return normalize_mobile_number(value)


class VerifyOTPRequest(BaseModel):
    mobile_number: str = Field(
        min_length=10,
        max_length=15,
        pattern=r"^\+?[1-9]\d{9,14}$",
    )
    otp: str = Field(
        min_length=6,
        max_length=6,
        pattern=r"^\d{6}$",
    )

    @field_validator("mobile_number", mode="before")
    @classmethod
    def normalize_mobile(cls, value: str) -> str:
        return normalize_mobile_number(value)


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    mobile_number: str
    full_name: str | None = None
    role: str
    is_active: bool
    is_verified: bool
    created_at: datetime
    updated_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    role: str
    user_id: str
    is_new_user: bool
    user: UserResponse


class RefreshTokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class MessageResponse(BaseModel):
    message: str
