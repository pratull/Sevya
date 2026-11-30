import math
import secrets
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.modules.auth.models import User
from app.modules.payments.models import Payment
from app.modules.payments.repository import PaymentRepository
from app.modules.payments.schemas import (
    PaymentInitiateRequest,
    PaymentRefundRequest,
    PaymentVerifyRequest,
)


class PaymentService:
    def __init__(self, db: Session):
        self.db = db
        self.repository = PaymentRepository(db)

    def _generate_reference(self) -> str:
        for _ in range(10):
            ref = f"PAY-{secrets.token_hex(4).upper()}"
            if not self.repository.get_by_reference(ref):
                return ref
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to allocate payment reference",
        )

    def initiate_payment(self, customer: User, payload: PaymentInitiateRequest) -> Payment:
        booking = self.repository.get_booking_by_id(payload.booking_id)
        if not booking:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
        if booking.customer_id != customer.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to pay for this booking",
            )
        if booking.status in {"cancelled", "completed"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot initiate payment for a {booking.status} booking",
            )
        if self.repository.get_paid_payment_for_booking(booking.id):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This booking has already been paid",
            )

        order_id = (
            None
            if payload.payment_method == "cash_on_delivery"
            else f"order_{secrets.token_hex(6)}"
        )

        payment = self.repository.create(
            payment_reference=self._generate_reference(),
            booking_id=booking.id,
            customer_id=customer.id,
            amount=booking.service_price_snapshot,
            currency="INR",
            payment_method=payload.payment_method,
            gateway_provider="sevya_mock_gateway",
            gateway_order_id=order_id,
            status="created",
        )
        self.repository.commit()
        self.repository.refresh(payment)
        return payment

    def verify_payment(
        self,
        customer: User,
        payment_id: str,
        payload: PaymentVerifyRequest,
    ) -> Payment:
        payment = self.repository.get_by_id(payment_id)
        if not payment:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found")
        if payment.customer_id != customer.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to verify this payment",
            )
        if payment.status == "paid":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Payment is already completed",
            )
        if payment.status == "refunded":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Refunded payment cannot be verified",
            )

        booking = self.repository.get_booking_by_id(payment.booking_id)
        if not booking or booking.status == "cancelled":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Associated booking is cancelled or unavailable",
            )

        if payload.simulate_failure:
            self.repository.update(
                payment,
                {
                    "status": "failed",
                    "failure_reason": payload.failure_reason or "Payment declined by gateway",
                },
            )
            self.repository.commit()
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail=payment.failure_reason or "Payment failed",
            )

        gateway_pid = payload.gateway_payment_id or f"pay_{secrets.token_hex(6)}"
        now = datetime.now(timezone.utc)
        self.repository.update(
            payment,
            {
                "status": "paid",
                "gateway_payment_id": gateway_pid,
                "failure_reason": None,
                "paid_at": now,
            },
        )

        # Auto-confirm pending booking once payment succeeds.
        if booking.status == "pending":
            booking.status = "confirmed"
            booking.updated_at = now
            from app.modules.notifications.service import NotificationService

            NotificationService(self.db).notify_eligible_agents_for_booking(booking)

        self.repository.commit()
        self.repository.refresh(payment)
        return payment

    def list_my_payments(self, customer: User, page: int, page_size: int) -> dict:
        items, total = self.repository.list_for_customer(customer.id, page, page_size)
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": math.ceil(total / page_size) if total > 0 else 0,
        }

    def list_booking_payments(self, actor: User, booking_id: str) -> list[Payment]:
        booking = self.repository.get_booking_by_id(booking_id)
        if not booking:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
        if actor.role != "admin" and booking.customer_id != actor.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to view payments for this booking",
            )
        return self.repository.list_for_booking(booking.id)

    def list_admin_payments(
        self,
        page: int,
        page_size: int,
        status_filter: str | None = None,
    ) -> dict:
        items, total = self.repository.list_admin(page, page_size, status_filter)
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": math.ceil(total / page_size) if total > 0 else 0,
        }

    def refund_payment(self, payment_id: str, payload: PaymentRefundRequest) -> Payment:
        payment = self.repository.get_by_id(payment_id)
        if not payment:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found")
        if payment.status != "paid":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only paid payments can be refunded",
            )

        updated = self.repository.update(
            payment,
            {
                "status": "refunded",
                "failure_reason": payload.reason,
            },
        )
        self.repository.commit()
        self.repository.refresh(updated)
        return updated
