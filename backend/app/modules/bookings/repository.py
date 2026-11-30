from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.modules.auth.models import User
from app.modules.bookings.models import Booking, BookingAssignment
from app.modules.employees.models import Employee
from app.modules.services.models import Service


class BookingRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_service_by_id(self, service_id: str) -> Optional[Service]:
        return self.db.get(Service, service_id)

    def get_employee_by_id(self, employee_id: str) -> Optional[Employee]:
        statement = (
            select(Employee)
            .options(joinedload(Employee.user))
            .where(Employee.id == employee_id)
        )
        return self.db.scalar(statement)

    def get_employee_by_user_id(self, user_id: str) -> Optional[Employee]:
        return self.db.scalar(select(Employee).where(Employee.user_id == user_id))

    def get_by_id(self, booking_id: str) -> Optional[Booking]:
        statement = (
            select(Booking)
            .options(
                joinedload(Booking.assignments)
                .joinedload(BookingAssignment.employee)
                .joinedload(Employee.user)
            )
            .where(Booking.id == booking_id)
        )
        return self.db.scalar(statement)

    def get_by_id_for_update(self, booking_id: str) -> Optional[Booking]:
        statement = select(Booking).where(Booking.id == booking_id).with_for_update()
        return self.db.scalar(statement)

    def list_eligible_employees(self) -> list[Employee]:
        statement = (
            select(Employee)
            .join(Employee.user)
            .options(joinedload(Employee.user))
            .where(
                User.is_active.is_(True),
                Employee.verification_status == "approved",
                Employee.is_available.is_(True),
            )
            .order_by(Employee.created_at.desc())
        )
        return list(self.db.scalars(statement).all())

    def get_by_id_with_details(self, booking_id: str) -> Optional[Booking]:
        statement = (
            select(Booking)
            .options(
                joinedload(Booking.customer),
                joinedload(Booking.assignments).joinedload(BookingAssignment.employee),
            )
            .where(Booking.id == booking_id)
        )
        return self.db.scalar(statement)

    def get_by_reference(self, booking_reference: str) -> Optional[Booking]:
        return self.db.scalar(
            select(Booking).where(Booking.booking_reference == booking_reference)
        )

    def create_booking(self, **fields) -> Booking:
        booking = Booking(**fields)
        self.db.add(booking)
        self.db.flush()
        return booking

    def update_booking(self, booking: Booking, updates: dict) -> Booking:
        for field, value in updates.items():
            setattr(booking, field, value)
        booking.updated_at = datetime.now(timezone.utc)
        self.db.flush()
        return booking

    def list_customer_bookings(
        self,
        customer_id: str,
        page: int,
        page_size: int,
        status: str | None = None,
    ) -> tuple[list[Booking], int]:
        filters = [Booking.customer_id == customer_id]
        if status is not None:
            filters.append(Booking.status == status)

        total = self.db.scalar(select(func.count(Booking.id)).where(*filters)) or 0
        items = list(
            self.db.scalars(
                select(Booking)
                .options(
                    joinedload(Booking.assignments)
                    .joinedload(BookingAssignment.employee)
                    .joinedload(Employee.user)
                )
                .where(*filters)
                .order_by(Booking.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
            .unique()
            .all()
        )
        return items, total

    def list_admin_bookings(
        self,
        page: int,
        page_size: int,
        status: str | None = None,
        scheduled_date: date | None = None,
        service_id: str | None = None,
        customer_mobile: str | None = None,
        booking_reference: str | None = None,
    ) -> tuple[list[Booking], int]:
        filters = []
        if status is not None:
            filters.append(Booking.status == status)
        if scheduled_date is not None:
            filters.append(Booking.scheduled_date == scheduled_date)
        if service_id is not None:
            filters.append(Booking.service_id == service_id)
        if booking_reference:
            filters.append(Booking.booking_reference.ilike(f"%{booking_reference.strip()}%"))
        if customer_mobile:
            filters.append(User.mobile_number.ilike(f"%{customer_mobile.strip()}%"))

        count_stmt = select(func.count(Booking.id)).join(Booking.customer)
        data_stmt = (
            select(Booking)
            .join(Booking.customer)
            .options(
                joinedload(Booking.customer),
                joinedload(Booking.assignments).joinedload(BookingAssignment.employee),
            )
        )
        if filters:
            count_stmt = count_stmt.where(*filters)
            data_stmt = data_stmt.where(*filters)

        total = self.db.scalar(count_stmt) or 0
        items = list(
            self.db.scalars(
                data_stmt.order_by(Booking.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).unique().all()
        )
        return items, total

    def get_active_assignment(self, booking_id: str) -> Optional[BookingAssignment]:
        statement = (
            select(BookingAssignment)
            .where(
                BookingAssignment.booking_id == booking_id,
                BookingAssignment.employee_response_status.in_(["pending", "accepted"]),
            )
            .order_by(BookingAssignment.assigned_at.desc())
            .limit(1)
        )
        return self.db.scalar(statement)

    def create_assignment(
        self,
        booking_id: str,
        employee_id: str,
        assigned_by: str,
        assignment_notes: str | None = None,
    ) -> BookingAssignment:
        assignment = BookingAssignment(
            booking_id=booking_id,
            employee_id=employee_id,
            assigned_by=assigned_by,
            employee_response_status="pending",
            assignment_notes=assignment_notes,
        )
        self.db.add(assignment)
        self.db.flush()
        return assignment

    def list_assignments(self, booking_id: str) -> list[BookingAssignment]:
        statement = (
            select(BookingAssignment)
            .options(joinedload(BookingAssignment.employee))
            .where(BookingAssignment.booking_id == booking_id)
            .order_by(BookingAssignment.assigned_at.desc())
        )
        return list(self.db.scalars(statement).all())

    def list_employee_bookings(
        self,
        employee_id: str,
        page: int,
        page_size: int,
        status: str | None = None,
    ) -> tuple[list[Booking], int]:
        booking_ids_subq = (
            select(BookingAssignment.booking_id)
            .where(
                BookingAssignment.employee_id == employee_id,
                BookingAssignment.employee_response_status.in_(["pending", "accepted"]),
            )
            .distinct()
        )
        filters = [Booking.id.in_(booking_ids_subq)]
        if status is not None:
            filters.append(Booking.status == status)

        total = self.db.scalar(select(func.count(Booking.id)).where(*filters)) or 0
        items = list(
            self.db.scalars(
                select(Booking)
                .where(*filters)
                .order_by(Booking.scheduled_date.asc(), Booking.scheduled_start_time.asc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
        )
        return items, total

    def list_available_jobs(self, page: int, page_size: int) -> tuple[list[Booking], int]:
        filters = [Booking.status == "confirmed"]
        total = self.db.scalar(select(func.count(Booking.id)).where(*filters)) or 0
        items = list(
            self.db.scalars(
                select(Booking)
                .where(*filters)
                .order_by(Booking.scheduled_date.asc(), Booking.scheduled_start_time.asc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
        )
        return items, total

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()

    def refresh(self, instance) -> None:
        self.db.refresh(instance)
