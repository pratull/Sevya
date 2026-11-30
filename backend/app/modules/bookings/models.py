import uuid
from datetime import date, datetime, time, timezone
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, Numeric, String, Text, Time
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.modules.auth.models import User
    from app.modules.employees.models import Employee
    from app.modules.services.models import Service


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Booking(Base):
    __tablename__ = "bookings"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )

    booking_reference: Mapped[str] = mapped_column(
        String(30),
        unique=True,
        index=True,
        nullable=False,
    )

    customer_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )

    recipient_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    service_id: Mapped[str] = mapped_column(
        ForeignKey("services.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )

    organization_id: Mapped[str | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    service_name_snapshot: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    service_price_snapshot: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    scheduled_date: Mapped[date] = mapped_column(
        Date,
        index=True,
        nullable=False,
    )

    booking_days: Mapped[int] = mapped_column(
        Integer,
        default=1,
        nullable=False,
    )

    scheduled_end_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
    )

    scheduled_start_time: Mapped[time] = mapped_column(
        Time,
        nullable=False,
    )

    scheduled_end_time: Mapped[time | None] = mapped_column(
        Time,
        nullable=True,
    )

    address_line: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    city: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    state: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    pincode: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
    )

    latitude: Mapped[Decimal | None] = mapped_column(
        Numeric(9, 6),
        nullable=True,
    )

    longitude: Mapped[Decimal | None] = mapped_column(
        Numeric(9, 6),
        nullable=True,
    )

    destination_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    destination_address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    destination_city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    destination_state: Mapped[str | None] = mapped_column(String(100), nullable=True)
    destination_pincode: Mapped[str | None] = mapped_column(String(10), nullable=True)
    destination_latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    destination_longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)

    location_accuracy_meters: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    location_source: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
    )

    location_confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    tracking_consent: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    customer_notes: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    service_details: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        default="pending",
        index=True,
        nullable=False,
    )

    cancellation_reason: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
    )

    cancelled_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    customer_rating: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    customer_feedback: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    rated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )

    customer: Mapped["User"] = relationship(foreign_keys=[customer_id])
    recipient: Mapped["User | None"] = relationship(foreign_keys=[recipient_user_id])
    service: Mapped["Service"] = relationship()
    assignments: Mapped[list["BookingAssignment"]] = relationship(
        back_populates="booking",
        cascade="all, delete-orphan",
        order_by="BookingAssignment.assigned_at.desc()",
    )

    @property
    def assigned_partner(self) -> dict | None:
        for assignment in self.assignments or []:
            if assignment.employee_response_status in {"accepted", "pending"} and assignment.employee:
                emp = assignment.employee
                return {
                    "employee_code": emp.employee_code,
                    "full_name": emp.user.full_name if emp.user else None,
                    "designation": emp.designation,
                    "verification_status": emp.verification_status,
                }
        return None


class BookingAssignment(Base):
    __tablename__ = "booking_assignments"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )

    booking_id: Mapped[str] = mapped_column(
        ForeignKey("bookings.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    employee_id: Mapped[str] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )

    assigned_by: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    employee_response_status: Mapped[str] = mapped_column(
        String(20),
        default="pending",
        index=True,
        nullable=False,
    )

    employee_response_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    assignment_notes: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
    )

    booking: Mapped["Booking"] = relationship(back_populates="assignments")
    employee: Mapped["Employee"] = relationship()
