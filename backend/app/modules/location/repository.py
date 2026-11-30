from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, joinedload

from app.modules.bookings.models import Booking, BookingAssignment
from app.modules.employees.models import Employee
from app.modules.location.models import EmployeeLocation


class LocationRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_booking(self, booking_id: str) -> Optional[Booking]:
        return self.db.get(Booking, booking_id)

    def get_employee_by_user_id(self, user_id: str) -> Optional[Employee]:
        statement = (
            select(Employee)
            .options(joinedload(Employee.user))
            .where(Employee.user_id == user_id)
        )
        return self.db.scalar(statement)

    def get_accepted_assignment(self, booking_id: str, employee_id: str) -> Optional[BookingAssignment]:
        statement = select(BookingAssignment).where(
            BookingAssignment.booking_id == booking_id,
            BookingAssignment.employee_id == employee_id,
            BookingAssignment.employee_response_status == "accepted",
        )
        return self.db.scalar(statement)

    def get_latest_for_booking(self, booking_id: str) -> Optional[EmployeeLocation]:
        return self.db.scalar(
            select(EmployeeLocation).where(EmployeeLocation.booking_id == booking_id)
        )

    def upsert_latest_location(
        self,
        employee_id: str,
        booking_id: str,
        assignment_id: str,
        latitude: float,
        longitude: float,
        accuracy: float | None,
        recorded_at: datetime,
    ) -> EmployeeLocation:
        existing = self.get_latest_for_booking(booking_id)
        now = datetime.now(timezone.utc)
        if existing:
            existing.employee_id = employee_id
            existing.assignment_id = assignment_id
            existing.latitude = Decimal(str(round(latitude, 6)))
            existing.longitude = Decimal(str(round(longitude, 6)))
            existing.accuracy = accuracy
            existing.recorded_at = recorded_at
            existing.received_at = now
            self.db.flush()
            return existing

        loc = EmployeeLocation(
            employee_id=employee_id,
            booking_id=booking_id,
            assignment_id=assignment_id,
            latitude=Decimal(str(round(latitude, 6))),
            longitude=Decimal(str(round(longitude, 6))),
            accuracy=accuracy,
            recorded_at=recorded_at,
            received_at=now,
        )
        self.db.add(loc)
        self.db.flush()
        return loc

    def delete_for_booking(self, booking_id: str) -> None:
        self.db.execute(delete(EmployeeLocation).where(EmployeeLocation.booking_id == booking_id))

    def commit(self) -> None:
        self.db.commit()
