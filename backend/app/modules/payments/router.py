from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_active_user, require_roles
from app.modules.auth.models import User
from app.modules.payments.schemas import (
    PaginatedPaymentsResponse,
    PaymentInitiateRequest,
    PaymentRefundRequest,
    PaymentResponse,
    PaymentStatus,
    PaymentVerifyRequest,
)
from app.modules.payments.service import PaymentService


router = APIRouter()


@router.post("/initiate", status_code=status.HTTP_201_CREATED, response_model=PaymentResponse)
def initiate_payment(
    payload: PaymentInitiateRequest,
    customer: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    return PaymentService(db).initiate_payment(customer, payload)


@router.post("/{payment_id}/verify", response_model=PaymentResponse)
def verify_payment(
    payment_id: str,
    payload: PaymentVerifyRequest,
    customer: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    return PaymentService(db).verify_payment(customer, payment_id, payload)


@router.get("/my", response_model=PaginatedPaymentsResponse)
def list_my_payments(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    customer: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    return PaymentService(db).list_my_payments(customer, page, page_size)


@router.get("/booking/{booking_id}", response_model=list[PaymentResponse])
def list_booking_payments(
    booking_id: str,
    actor: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    return PaymentService(db).list_booking_payments(actor, booking_id)


@router.get("/admin", response_model=PaginatedPaymentsResponse)
def list_admin_payments(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status_filter: PaymentStatus | None = Query(default=None, alias="status"),
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return PaymentService(db).list_admin_payments(page, page_size, status_filter)


@router.post("/{payment_id}/refund", response_model=PaymentResponse)
def refund_payment(
    payment_id: str,
    payload: PaymentRefundRequest,
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return PaymentService(db).refund_payment(payment_id, payload)
