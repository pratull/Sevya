from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


PaymentMethod = Literal["upi", "card", "netbanking", "cash_on_delivery"]
PaymentStatus = Literal["created", "paid", "failed", "refunded"]


class PaymentInitiateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    booking_id: str = Field(min_length=1, max_length=36)
    payment_method: PaymentMethod


class PaymentVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gateway_payment_id: str | None = Field(default=None, max_length=100)
    simulate_failure: bool = False
    failure_reason: str | None = Field(default=None, max_length=500)


class PaymentRefundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=500)


class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    payment_reference: str
    booking_id: str
    customer_id: str
    amount: Decimal
    currency: str
    payment_method: str
    gateway_provider: str
    gateway_order_id: str | None = None
    gateway_payment_id: str | None = None
    status: str
    failure_reason: str | None = None
    paid_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class PaginatedPaymentsResponse(BaseModel):
    items: list[PaymentResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
