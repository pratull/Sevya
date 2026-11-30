from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.bookings.models import Booking
from app.modules.payments.models import Payment


class PaymentRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, payment_id: str) -> Optional[Payment]:
        return self.db.get(Payment, payment_id)

    def get_by_reference(self, payment_reference: str) -> Optional[Payment]:
        return self.db.scalar(
            select(Payment).where(Payment.payment_reference == payment_reference)
        )

    def get_booking_by_id(self, booking_id: str) -> Optional[Booking]:
        return self.db.get(Booking, booking_id)

    def get_paid_payment_for_booking(self, booking_id: str) -> Optional[Payment]:
        return self.db.scalar(
            select(Payment).where(
                Payment.booking_id == booking_id,
                Payment.status == "paid",
            )
        )

    def list_for_booking(self, booking_id: str) -> list[Payment]:
        return list(
            self.db.scalars(
                select(Payment)
                .where(Payment.booking_id == booking_id)
                .order_by(Payment.created_at.desc())
            ).all()
        )

    def list_for_customer(
        self,
        customer_id: str,
        page: int,
        page_size: int,
    ) -> tuple[list[Payment], int]:
        total = (
            self.db.scalar(
                select(func.count(Payment.id)).where(Payment.customer_id == customer_id)
            )
            or 0
        )
        items = list(
            self.db.scalars(
                select(Payment)
                .where(Payment.customer_id == customer_id)
                .order_by(Payment.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
        )
        return items, total

    def list_admin(
        self,
        page: int,
        page_size: int,
        status: str | None = None,
    ) -> tuple[list[Payment], int]:
        filters = []
        if status is not None:
            filters.append(Payment.status == status)

        count_stmt = select(func.count(Payment.id))
        data_stmt = select(Payment)
        if filters:
            count_stmt = count_stmt.where(*filters)
            data_stmt = data_stmt.where(*filters)

        total = self.db.scalar(count_stmt) or 0
        items = list(
            self.db.scalars(
                data_stmt.order_by(Payment.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
        )
        return items, total

    def create(self, **fields) -> Payment:
        payment = Payment(**fields)
        self.db.add(payment)
        self.db.flush()
        return payment

    def update(self, payment: Payment, updates: dict) -> Payment:
        for field, value in updates.items():
            setattr(payment, field, value)
        payment.updated_at = datetime.now(timezone.utc)
        self.db.flush()
        return payment

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()

    def refresh(self, instance) -> None:
        self.db.refresh(instance)
