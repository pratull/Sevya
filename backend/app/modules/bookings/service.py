import math
import secrets
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.audit.service import record_audit_log
from app.modules.auth.models import User
from app.modules.bookings.models import Booking, BookingAssignment
from app.modules.bookings.repository import BookingRepository
from app.modules.bookings.schemas import (
    BookingAssignRequest,
    BookingCancelRequest,
    BookingCreateRequest,
    BookingRateRequest,
    BookingStatusUpdateRequest,
    EmployeeAssignmentResponseRequest,
    EmployeeBookingStatusUpdateRequest,
)
from app.modules.employee_applications.models import EmployeeApplication
from app.modules.employees.models import Employee
from app.modules.notifications.service import NotificationService
from app.modules.payments.models import Payment


ALLOWED_ADMIN_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"confirmed", "cancelled"},
    "confirmed": {"assigned", "cancelled"},
    "assigned": {"accepted", "confirmed", "cancelled"},
    "accepted": {"in_progress", "cancelled"},
    "in_progress": {"completed"},
    "completed": set(),
    "cancelled": set(),
}

CUSTOMER_CANCELLABLE_STATUSES = {"pending", "confirmed", "assigned", "accepted"}


class BookingService:
    def __init__(self, db: Session):
        self.db = db
        self.repository = BookingRepository(db)

    def _generate_unique_reference(self) -> str:
        for _ in range(10):
            ref = f"SEV-{secrets.token_hex(4).upper()}"
            if not self.repository.get_by_reference(ref):
                return ref
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to allocate booking reference",
        )

    def _validate_eligible_employee(self, employee_id: str) -> Employee:
        employee = self.repository.get_employee_by_id(employee_id)
        if not employee:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Employee not found",
            )
        if not employee.user or not employee.user.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Employee account is inactive",
            )
        if employee.verification_status != "approved":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Employee verification is not approved",
            )
        if not employee.is_available:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Employee is currently unavailable",
            )
        return employee

    # -------------------------
    # CUSTOMER OPERATIONS
    # -------------------------

    def create_booking(self, customer: User, payload: BookingCreateRequest) -> Booking:
        if payload.recipient_user_id and payload.recipient_user_id != customer.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Booking for other recipients requires family management, which is not enabled yet",
            )

        service = self.repository.get_service_by_id(payload.service_id)
        if not service or not service.is_active or not service.is_bookable:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Selected service is unavailable for booking",
            )

        min_days = getattr(service, "min_booking_days", 1) or 1
        booking_days = payload.booking_days or 1
        if booking_days < min_days:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"{service.name} requires a minimum booking of {min_days} days (at least 1 week)"
                if min_days == 7
                else f"{service.name} requires a minimum booking of {min_days} days",
            )

        scheduled_end_date = (
            payload.scheduled_date + timedelta(days=booking_days - 1)
            if booking_days > 1
            else payload.scheduled_date
        )
        total_price = (
            service.base_price * booking_days
            if getattr(service, "booking_unit", "visit") == "day"
            else service.base_price
        )

        booking = self.repository.create_booking(
            booking_reference=self._generate_unique_reference(),
            customer_id=customer.id,
            recipient_user_id=payload.recipient_user_id,
            service_id=service.id,
            service_name_snapshot=service.name,
            service_price_snapshot=total_price,
            scheduled_date=payload.scheduled_date,
            booking_days=booking_days,
            scheduled_end_date=scheduled_end_date,
            scheduled_start_time=payload.scheduled_start_time,
            scheduled_end_time=payload.scheduled_end_time,
            address_line=payload.address_line,
            city=payload.city,
            state=payload.state,
            pincode=payload.pincode,
            latitude=payload.latitude,
            longitude=payload.longitude,
            destination_name=payload.destination_name,
            destination_address=payload.destination_address,
            destination_city=payload.destination_city,
            destination_state=payload.destination_state,
            destination_pincode=payload.destination_pincode,
            destination_latitude=payload.destination_latitude,
            destination_longitude=payload.destination_longitude,
            location_accuracy_meters=payload.location_accuracy_meters,
            location_source=payload.location_source,
            location_confirmed_at=payload.location_confirmed_at,
            tracking_consent=payload.tracking_consent,
            service_details=payload.service_details,
            customer_notes=payload.customer_notes,
            status="pending",
        )
        self.repository.commit()
        self.repository.refresh(booking)
        return booking

    def list_my_bookings(
        self,
        customer: User,
        page: int,
        page_size: int,
        status_filter: str | None = None,
    ) -> dict:
        items, total = self.repository.list_customer_bookings(
            customer_id=customer.id,
            page=page,
            page_size=page_size,
            status=status_filter,
        )
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": math.ceil(total / page_size) if total > 0 else 0,
        }

    def get_my_booking(self, customer: User, booking_id: str) -> Booking:
        booking = self.repository.get_by_id(booking_id)
        if not booking:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
        if booking.customer_id != customer.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to access this booking",
            )
        return booking

    def cancel_my_booking(
        self,
        customer: User,
        booking_id: str,
        payload: BookingCancelRequest,
    ) -> Booking:
        booking = self.get_my_booking(customer, booking_id)
        if booking.status not in CUSTOMER_CANCELLABLE_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Booking in '{booking.status}' status cannot be cancelled",
            )

        active_assignment = self.repository.get_active_assignment(booking.id)
        if active_assignment:
            active_assignment.employee_response_status = "cancelled"
            active_assignment.employee_response_at = datetime.now(timezone.utc)
            active_assignment.assignment_notes = "Cancelled by customer"

        updated = self.repository.update_booking(
            booking,
            {
                "status": "cancelled",
                "cancellation_reason": payload.cancellation_reason,
                "cancelled_by": customer.id,
            },
        )
        record_audit_log(
            self.db,
            actor_user_id=customer.id,
            action="booking_cancelled_by_customer",
            entity_type="booking",
            entity_id=booking.id,
            metadata={"reason": payload.cancellation_reason},
        )
        self.repository.commit()
        self.repository.refresh(updated)
        return updated

    def rate_booking(self, customer: User, booking_id: str, payload: BookingRateRequest) -> Booking:
        booking = self.get_my_booking(customer, booking_id)
        if booking.status != "completed":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only completed bookings can be rated",
            )
        self.repository.update_booking(
            booking,
            {
                "customer_rating": payload.rating,
                "customer_feedback": payload.feedback,
                "rated_at": datetime.now(timezone.utc),
            },
        )
        self.repository.commit()
        return self.get_my_booking(customer, booking.id)

    # -------------------------
    # ADMIN OPERATIONS
    # -------------------------

    def list_admin_bookings(
        self,
        page: int,
        page_size: int,
        status_filter: str | None = None,
        scheduled_date: date | None = None,
        service_id: str | None = None,
        customer_mobile: str | None = None,
        booking_reference: str | None = None,
    ) -> dict:
        items, total = self.repository.list_admin_bookings(
            page=page,
            page_size=page_size,
            status=status_filter,
            scheduled_date=scheduled_date,
            service_id=service_id,
            customer_mobile=customer_mobile,
            booking_reference=booking_reference,
        )
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": math.ceil(total / page_size) if total > 0 else 0,
        }

    def get_admin_booking(self, booking_id: str) -> Booking:
        booking = self.repository.get_by_id_with_details(booking_id)
        if not booking:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
        return booking

    def admin_update_status(
        self,
        admin_user: User,
        booking_id: str,
        payload: BookingStatusUpdateRequest,
    ) -> Booking:
        booking = self.get_admin_booking(booking_id)
        allowed = ALLOWED_ADMIN_TRANSITIONS.get(booking.status, set())
        if payload.status not in allowed:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid status transition from '{booking.status}' to '{payload.status}'",
            )

        updates: dict = {"status": payload.status}
        if payload.status == "cancelled":
            reason = (payload.cancellation_reason or "").strip()
            if not reason:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="cancellation_reason is required when cancelling a booking",
                )
            updates["cancellation_reason"] = reason
            updates["cancelled_by"] = admin_user.id

            active_assignment = self.repository.get_active_assignment(booking.id)
            if active_assignment:
                active_assignment.employee_response_status = "cancelled"
                active_assignment.employee_response_at = datetime.now(timezone.utc)
                active_assignment.assignment_notes = "Cancelled by admin"

        self.repository.update_booking(booking, updates)
        if payload.status == "confirmed":
            NotificationService(self.db).notify_eligible_agents_for_booking(booking)
        record_audit_log(
            self.db,
            actor_user_id=admin_user.id,
            action="booking_status_updated_by_admin",
            entity_type="booking",
            entity_id=booking.id,
            metadata={"new_status": payload.status},
        )
        self.repository.commit()
        return self.get_admin_booking(booking.id)

    def get_eligible_employees(self, booking_id: str) -> list[Employee]:
        self.get_admin_booking(booking_id)
        return self.repository.list_eligible_employees()

    def assign_employee(
        self,
        admin_user: User,
        booking_id: str,
        payload: BookingAssignRequest,
    ) -> Booking:
        booking = self.repository.get_by_id_for_update(booking_id)
        if not booking:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
        if booking.status != "confirmed":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Booking must be 'confirmed' before initial assignment (current: '{booking.status}')",
            )
        if self.repository.get_active_assignment(booking.id):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Booking already has an active assignment; use reassign instead",
            )

        employee = self._validate_eligible_employee(payload.employee_id)
        assignment = self.repository.create_assignment(
            booking_id=booking.id,
            employee_id=employee.id,
            assigned_by=admin_user.id,
            assignment_notes=payload.assignment_notes,
        )
        self.repository.update_booking(booking, {"status": "assigned"})
        record_audit_log(
            self.db,
            actor_user_id=admin_user.id,
            action="booking_assigned",
            entity_type="booking",
            entity_id=booking.id,
            metadata={"assignment_id": assignment.id, "employee_id": employee.id},
        )
        self.repository.commit()
        return self.get_admin_booking(booking.id)

    def reassign_employee(
        self,
        admin_user: User,
        booking_id: str,
        payload: BookingAssignRequest,
    ) -> Booking:
        booking = self.repository.get_by_id_for_update(booking_id)
        if not booking:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
        if booking.status not in {"confirmed", "assigned", "accepted"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Booking in '{booking.status}' status cannot be reassigned",
            )

        employee = self._validate_eligible_employee(payload.employee_id)
        previous = self.repository.get_active_assignment(booking.id)
        if previous:
            previous.employee_response_status = "superseded"
            previous.employee_response_at = datetime.now(timezone.utc)
            if not previous.assignment_notes:
                previous.assignment_notes = "Superseded by admin reassignment"

        assignment = self.repository.create_assignment(
            booking_id=booking.id,
            employee_id=employee.id,
            assigned_by=admin_user.id,
            assignment_notes=payload.assignment_notes,
        )
        self.repository.update_booking(booking, {"status": "assigned"})
        record_audit_log(
            self.db,
            actor_user_id=admin_user.id,
            action="booking_reassigned",
            entity_type="booking",
            entity_id=booking.id,
            metadata={"assignment_id": assignment.id, "employee_id": employee.id},
        )
        self.repository.commit()
        return self.get_admin_booking(booking.id)

    def list_assignments(self, booking_id: str) -> list[BookingAssignment]:
        self.get_admin_booking(booking_id)
        return self.repository.list_assignments(booking_id)

    def get_admin_analytics(self) -> dict:
        status_rows = self.db.execute(
            select(Booking.status, func.count(Booking.id)).group_by(Booking.status)
        ).all()
        bookings_by_status = {row[0]: int(row[1]) for row in status_rows}

        service_rows = self.db.execute(
            select(
                Booking.service_name_snapshot,
                func.count(Booking.id),
                func.coalesce(func.sum(Booking.service_price_snapshot), 0),
            )
            .group_by(Booking.service_name_snapshot)
            .order_by(func.count(Booking.id).desc())
        ).all()
        bookings_by_service = [
            {
                "service_name": row[0],
                "count": int(row[1]),
                "revenue": float(row[2] or 0),
            }
            for row in service_rows
        ]

        pay_rows = self.db.execute(
            select(
                Payment.status,
                func.count(Payment.id),
                func.coalesce(func.sum(Payment.amount), 0),
            ).group_by(Payment.status)
        ).all()
        payments_summary = {
            row[0]: {"count": int(row[1]), "amount": float(row[2] or 0)}
            for row in pay_rows
        }

        hiring_rows = self.db.execute(
            select(EmployeeApplication.status, func.count(EmployeeApplication.id)).group_by(
                EmployeeApplication.status
            )
        ).all()
        hiring_pipeline = {row[0]: int(row[1]) for row in hiring_rows}

        return {
            "bookings_by_status": bookings_by_status,
            "bookings_by_service": bookings_by_service,
            "payments_summary": payments_summary,
            "hiring_pipeline": hiring_pipeline,
        }

    # -------------------------
    # EMPLOYEE OPERATIONS
    # -------------------------

    def _get_employee_profile(self, employee_user: User) -> Employee:
        employee = self.repository.get_employee_by_user_id(employee_user.id)
        if not employee:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Employee profile not found",
            )
        return employee

    def list_available_jobs(
        self,
        employee_user: User,
        page: int,
        page_size: int,
    ) -> dict:
        employee = self._get_employee_profile(employee_user)
        if employee.verification_status != "approved":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your employee profile must be verification-approved before viewing open jobs",
            )
        items, total = self.repository.list_available_jobs(page=page, page_size=page_size)
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": math.ceil(total / page_size) if total > 0 else 0,
        }

    def claim_booking(self, employee_user: User, booking_id: str) -> Booking:
        employee = self._get_employee_profile(employee_user)
        self._validate_eligible_employee(employee.id)

        booking = self.repository.get_by_id_for_update(booking_id)
        if not booking:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
        if booking.status != "confirmed":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Job is not open for claiming (current status: '{booking.status}')",
            )

        assignment = self.repository.create_assignment(
            booking_id=booking.id,
            employee_id=employee.id,
            assigned_by=employee_user.id,
            assignment_notes="Self-claimed by employee",
        )
        assignment.employee_response_status = "accepted"
        assignment.employee_response_at = datetime.now(timezone.utc)

        self.repository.update_booking(
            booking,
            {"status": "accepted", "organization_id": employee.organization_id or booking.organization_id},
        )
        record_audit_log(
            self.db,
            actor_user_id=employee_user.id,
            action="booking_claimed_by_employee",
            entity_type="booking",
            entity_id=booking.id,
            metadata={"assignment_id": assignment.id, "employee_id": employee.id},
        )
        NotificationService(self.db).create_notification(
            user_id=booking.customer_id,
            booking_id=booking.id,
            notification_type="partner_assigned",
            title="Care Partner Assigned",
            message=f"A SEVYA Care Partner has accepted your booking ({booking.booking_reference}).",
        )
        if employee.organization_id:
            from app.modules.organizations.repository import OrganizationRepository

            org = OrganizationRepository(self.db).get_by_id(employee.organization_id)
            if org:
                agent_label = employee.user.full_name if employee.user and employee.user.full_name else employee.employee_code
                NotificationService(self.db).create_notification(
                    user_id=org.owner_user_id,
                    booking_id=booking.id,
                    notification_type="org_agent_claimed_job",
                    title="Agent Claimed Job",
                    message=(
                        f"Your agent {agent_label} ({employee.employee_code}) claimed booking "
                        f"{booking.booking_reference} ({booking.service_name_snapshot})."
                    ),
                )
        self.repository.commit()
        self.repository.refresh(booking)
        return booking

    def list_employee_bookings(
        self,
        employee_user: User,
        page: int,
        page_size: int,
        status_filter: str | None = None,
    ) -> dict:
        employee = self._get_employee_profile(employee_user)
        items, total = self.repository.list_employee_bookings(
            employee_id=employee.id,
            page=page,
            page_size=page_size,
            status=status_filter,
        )
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": math.ceil(total / page_size) if total > 0 else 0,
        }

    def get_employee_booking(self, employee_user: User, booking_id: str) -> Booking:
        employee = self._get_employee_profile(employee_user)
        booking = self.repository.get_by_id(booking_id)
        if not booking:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")

        active_assignment = self.repository.get_active_assignment(booking.id)
        if not active_assignment or active_assignment.employee_id != employee.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This booking is not currently assigned to you",
            )
        return booking

    def respond_to_assignment(
        self,
        employee_user: User,
        booking_id: str,
        payload: EmployeeAssignmentResponseRequest,
    ) -> Booking:
        employee = self._get_employee_profile(employee_user)
        booking = self.get_employee_booking(employee_user, booking_id)

        active_assignment = self.repository.get_active_assignment(booking.id)
        if not active_assignment or active_assignment.employee_id != employee.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This booking is not currently assigned to you",
            )
        if active_assignment.employee_response_status != "pending":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Assignment has already been responded to",
            )
        if booking.status != "assigned":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Booking in '{booking.status}' status cannot accept assignment response",
            )

        active_assignment.employee_response_status = payload.employee_response_status
        active_assignment.employee_response_at = datetime.now(timezone.utc)
        if payload.assignment_notes:
            active_assignment.assignment_notes = payload.assignment_notes

        next_booking_status = "accepted" if payload.employee_response_status == "accepted" else "confirmed"
        self.repository.update_booking(booking, {"status": next_booking_status})
        if payload.employee_response_status == "accepted":
            NotificationService(self.db).create_notification(
                user_id=booking.customer_id,
                booking_id=booking.id,
                notification_type="partner_assigned",
                title="Care Partner Accepted",
                message=f"Your SEVYA Care Partner accepted booking {booking.booking_reference}.",
            )
        self.repository.commit()
        self.repository.refresh(booking)
        return booking

    def employee_update_status(
        self,
        employee_user: User,
        booking_id: str,
        payload: EmployeeBookingStatusUpdateRequest,
    ) -> Booking:
        employee = self._get_employee_profile(employee_user)
        booking = self.get_employee_booking(employee_user, booking_id)

        active_assignment = self.repository.get_active_assignment(booking.id)
        if (
            not active_assignment
            or active_assignment.employee_id != employee.id
            or active_assignment.employee_response_status != "accepted"
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Booking assignment must be accepted before updating progress",
            )

        valid_next = {
            "accepted": "in_progress",
            "in_progress": "completed",
        }.get(booking.status)

        if valid_next != payload.status:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid status transition from '{booking.status}' to '{payload.status}'",
            )

        self.repository.update_booking(booking, {"status": payload.status})
        if payload.status == "completed" and booking.organization_id:
            from app.modules.organizations.service import OrganizationService

            OrganizationService(self.db).record_booking_completion_ledger(booking, employee)

        NotificationService(self.db).create_notification(
            user_id=booking.customer_id,
            booking_id=booking.id,
            notification_type=f"service_{payload.status}",
            title="Service Started" if payload.status == "in_progress" else "Service Completed",
            message=(
                f"Your SEVYA Care Partner has started service for {booking.booking_reference}."
                if payload.status == "in_progress"
                else f"Service for {booking.booking_reference} has been marked completed."
            ),
        )
        self.repository.commit()
        self.repository.refresh(booking)
        return booking
